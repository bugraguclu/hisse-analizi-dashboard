"""Polling worker: locks, backoff, cursor safety and per-company isolation (no DB)."""

import asyncio
import random
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from sqlalchemy import select

from src.adapters.base import RawEventData
from src.adapters.kap import KapUnavailableError, event_from_item
from src.db.models import AlertRule, Device, EventOutbox, NormalizedEvent
from src.workers import polling_worker as pw
from tests.unit.kap_event_fixtures import add_company, kap_source, kap_url

NOW = datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc)


def test_lock_key_is_stable_int4_and_distinct():
    keys = {code: pw.source_lock_key(code) for code in pw.POLL_SOURCES}
    assert keys["kap"] == pw.source_lock_key("kap") == 388027913  # crc32("kap") & 0x7FFFFFFF
    assert len(set(keys.values())) == len(keys)
    assert all(0 <= k < 2**31 for k in keys.values())


@pytest.mark.parametrize(("failures", "window"), [(0, 0), (1, 60), (2, 120), (4, 480), (5, 900), (10**6, 900)])
def test_backoff_window(failures, window):
    assert pw.backoff_window(failures) == window


def test_backoff_has_bounded_jitter():
    rng = random.Random(42)
    samples = [pw.compute_backoff(3, rng) for _ in range(200)]
    assert all(120 <= s <= 240 for s in samples)
    assert len({round(s, 3) for s in samples}) > 100
    assert pw.compute_backoff(0) == 0


def test_in_backoff_uses_lower_jitter_bound():
    state = SimpleNamespace(consecutive_failures=2, last_attempt_at=NOW - timedelta(seconds=30))
    assert pw.in_backoff(state, NOW) is True  # window 120 s -> earliest retry after 60 s
    state.last_attempt_at = NOW - timedelta(seconds=61)
    assert pw.in_backoff(state, NOW) is False
    assert pw.in_backoff(SimpleNamespace(consecutive_failures=0, last_attempt_at=NOW), NOW) is False
    assert pw.in_backoff(None, NOW) is False


def test_kap_cursor_only_advances_to_disclosures_older_than_the_cycle():
    events = [
        RawEventData(external_id="1500", published_at=NOW - timedelta(hours=1)),
        RawEventData(external_id="1510", published_at=NOW - timedelta(minutes=10)),
        RawEventData(external_id="1520", published_at=NOW - timedelta(minutes=1)),  # inside safety margin
        RawEventData(external_id="abc", published_at=NOW - timedelta(hours=2)),
        RawEventData(external_id="1600", published_at=None),
    ]
    assert pw.kap_cursor_candidate(events, NOW) == 1510
    assert pw.kap_cursor_candidate([], NOW) is None


@pytest.mark.asyncio
async def test_poll_company_isolates_adapter_errors(monkeypatch):
    class BrokenAdapter:
        def __init__(self, ticker):
            pass

        async def fetch(self, state):
            raise ConnectionError("kap.org.tr unreachable")

    monkeypatch.setattr(pw, "KAPAdapter", BrokenAdapter)
    source = SimpleNamespace(code="kap")
    company = SimpleNamespace(ticker="THYAO")
    result = await pw._poll_company(source, company, None, None, NOW)  # type: ignore[arg-type]
    assert result["ok"] is False
    assert "ConnectionError" in result["error"]


class _FakeStateRepo:
    calls: list[tuple] = []

    def __init__(self, session):
        pass

    async def update_success(self, source_id, last_seen_external_id=None, last_seen_published_at=None, warning=None):
        _FakeStateRepo.calls.append(("success", last_seen_external_id, warning))

    async def update_failure(self, source_id, error):
        _FakeStateRepo.calls.append(("failure", error))


class _FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        pass


def _setup_cycle(monkeypatch, outcomes, *, failures=0, cursor=None, lock=True):
    source = SimpleNamespace(id=uuid.uuid4(), code="kap", enabled=True, poll_interval_seconds=30)
    state = SimpleNamespace(consecutive_failures=failures, last_attempt_at=None, last_seen_external_id=cursor, last_error=None)
    companies = [SimpleNamespace(ticker=t) for t in outcomes]

    async def fake_context(code):
        return source, state, companies

    @asynccontextmanager
    async def fake_lock(code):
        yield lock

    async def fake_poll(src, company, st, days, started):
        ok, cursor_value = outcomes[company.ticker]
        result = {"ticker": company.ticker, "ok": ok, "cursor": cursor_value}
        if not ok:
            result["error"] = f"{company.ticker} failed"
        return result

    _FakeStateRepo.calls = []
    monkeypatch.setattr(pw, "_load_cycle_context", fake_context)
    monkeypatch.setattr(pw, "source_lock", fake_lock)
    monkeypatch.setattr(pw, "_poll_company", fake_poll)
    monkeypatch.setattr(pw, "PollingStateRepository", _FakeStateRepo)
    monkeypatch.setattr(pw, "async_session_factory", _FakeSession)
    monkeypatch.setattr(pw, "_INTER_COMPANY_DELAY_SECONDS", 0)


@pytest.mark.asyncio
async def test_partial_failure_is_a_success_with_warning_and_cursor(monkeypatch):
    _setup_cycle(monkeypatch, {"THYAO": (True, 1500), "GARAN": (False, None), "AKBNK": (True, 1510)}, cursor="1400")
    summary = await pw.run_source_cycle("kap")
    assert (summary["companies"], summary["succeeded"], summary["failed"]) == (3, 2, 1)
    assert summary["consecutive_failures"] == 0
    kind, cursor, warning = _FakeStateRepo.calls[0]
    assert kind == "success" and cursor == "1510"
    assert "1/3" in warning and "GARAN failed" in warning


@pytest.mark.asyncio
async def test_cursor_never_moves_backwards(monkeypatch):
    _setup_cycle(monkeypatch, {"THYAO": (True, 1500)}, cursor="1600")
    await pw.run_source_cycle("kap")
    assert _FakeStateRepo.calls == [("success", None, None)]


@pytest.mark.asyncio
async def test_all_companies_failing_counts_as_source_failure(monkeypatch):
    _setup_cycle(monkeypatch, {"THYAO": (False, None), "GARAN": (False, None)}, failures=2)
    summary = await pw.run_source_cycle("kap")
    assert _FakeStateRepo.calls[0][0] == "failure"
    assert summary["consecutive_failures"] == 3


@pytest.mark.asyncio
async def test_a_failing_shared_list_is_not_asked_for_again_by_every_company(monkeypatch):
    poll = pw._poll_company
    _setup_cycle(monkeypatch, {f"T{i:03d}": (True, None) for i in range(60)})
    monkeypatch.setattr(pw, "_poll_company", poll)
    asked: list[str] = []

    class Adapter:
        def __init__(self, ticker):
            self.ticker = ticker

        async def fetch(self, state):
            asked.append(self.ticker)
            await asyncio.sleep(0)
            raise KapUnavailableError("HTTPStatusError: 500")

    monkeypatch.setattr(pw, "KAPAdapter", Adapter)
    summary = await pw.run_source_cycle("kap")
    assert len(asked) <= pw.settings.worker_max_concurrency  # the first ones share one request
    assert (summary["failed"], summary["succeeded"]) == (60, 0)
    assert _FakeStateRepo.calls[0][0] == "failure" and "HTTPStatusError: 500" in _FakeStateRepo.calls[0][1]


@pytest.mark.asyncio
async def test_locked_source_is_skipped(monkeypatch):
    _setup_cycle(monkeypatch, {"THYAO": (True, None)}, lock=False)
    summary = await pw.run_source_cycle("kap")
    assert summary["skipped"] == "locked"
    assert _FakeStateRepo.calls == []


@pytest.mark.asyncio
async def test_backoff_skips_cycle_unless_forced(monkeypatch):
    _setup_cycle(monkeypatch, {"THYAO": (True, None)}, failures=3)

    async def recent_failure_context(code):
        source = SimpleNamespace(id=uuid.uuid4(), code="kap", enabled=True, poll_interval_seconds=30)
        state = SimpleNamespace(consecutive_failures=3, last_attempt_at=datetime.now(timezone.utc),
                                last_seen_external_id=None, last_error="boom")
        return source, state, [SimpleNamespace(ticker="THYAO")]

    monkeypatch.setattr(pw, "_load_cycle_context", recent_failure_context)
    assert (await pw.run_source_cycle("kap"))["skipped"] == "backoff"
    forced = await pw.run_source_cycle("kap", respect_backoff=False)  # admin trigger
    assert forced["skipped"] is None and forced["succeeded"] == 1


@pytest.mark.asyncio
async def test_stop_event_prevents_new_company_polls(monkeypatch):
    _setup_cycle(monkeypatch, {"THYAO": (True, None), "GARAN": (True, None)})
    stop = asyncio.Event()
    stop.set()
    summary = await pw.run_source_cycle("kap", stop=stop)
    assert summary["companies"] == 0
    assert _FakeStateRepo.calls == []  # nothing attempted -> state untouched


@pytest.mark.asyncio
async def test_sleep_or_stop_wakes_up_on_stop():
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    started = loop.time()
    loop.call_later(0.05, stop.set)
    await pw.sleep_or_stop(stop, 5)
    assert loop.time() - started < 1


def test_polling_worker_source_lock_delegates_to_ingestion():
    from src.services import ingestion

    assert pw.source_lock is ingestion.source_lock
    assert pw.source_lock_key is ingestion.source_lock_key


async def _add_rule(session, company, *, saved_at, kind="kap", enabled=True):
    device = Device(key_hash=uuid.uuid4().hex)
    session.add(device)
    await session.flush()
    session.add(AlertRule(device_id=device.id, company_id=company.id, kind=kind, enabled=enabled, updated_at=saved_at))


async def test_kap_also_covers_other_companies_with_an_enabled_kap_alert(pg_factory, monkeypatch):
    monkeypatch.setattr(pw, "async_session_factory", pg_factory)
    async with pg_factory() as session:
        await kap_source(session)
        companies = {}
        for ticker in ("CORE", "WATCHED", "PRICED", "PAUSED", "PLAIN", "GONE"):
            companies[ticker] = await add_company(session, ticker)
            companies[ticker].tracking_tier = "core" if ticker == "CORE" else "universe"
        companies["GONE"].is_active = False
        for ticker in ("CORE", "WATCHED", "WATCHED", "GONE"):
            await _add_rule(session, companies[ticker], saved_at=NOW)
        await _add_rule(session, companies["PRICED"], saved_at=NOW, kind="price_above")
        await _add_rule(session, companies["PAUSED"], saved_at=NOW, enabled=False)
        await session.commit()

    _, _, polled = await pw._load_cycle_context("kap")
    assert [c.ticker for c in polled] == ["CORE", "WATCHED"]


@pytest.mark.parametrize(("tier", "alerting"), [("universe", ["2"]), ("core", ["1", "2"])])
async def test_a_new_alert_is_not_flooded_with_earlier_disclosures(pg_factory, monkeypatch, tier, alerting):
    monkeypatch.setattr(pw, "async_session_factory", pg_factory)
    events = [
        RawEventData(external_id=str(i), canonical_url=kap_url(i), title="Özel Durum Açıklaması (Genel)",
                     published_at=published, content_hash=f"h{i}")
        for i, published in ((1, NOW - timedelta(hours=3)), (2, NOW + timedelta(minutes=1)))
    ]

    class Adapter:
        def __init__(self, ticker):
            pass

        async def fetch(self, state):
            return events

    monkeypatch.setattr(pw, "KAPAdapter", Adapter)
    async with pg_factory() as session:
        source = await kap_source(session)
        company = await add_company(session, "WATCHED")
        company.tracking_tier = tier
        await _add_rule(session, company, saved_at=NOW)
        await session.commit()

    result = await pw._poll_company(source, company, None, None, NOW)
    assert result["ok"] and result["new_normalized"] == 2
    async with pg_factory() as session:
        query = select(NormalizedEvent.event_url).join(EventOutbox, EventOutbox.normalized_event_id == NormalizedEvent.id)
        urls = set((await session.execute(query)).scalars())
    assert urls == {kap_url(int(i)) for i in alerting}


async def test_a_renamed_or_redated_disclosure_is_not_a_second_one(pg_factory):
    item = {"disclosureIndex": 1708751, "stockCodes": "THYAO", "publishDate": "08.12.2026 17:08:17",
            "summary": "Kasım 2026 Trafik Sonuçları"}
    async with pg_factory() as session:
        source = await kap_source(session)
        company = await add_company(session, "THYAO")
        other = await add_company(session, "PGSUS")
        await session.commit()
        service = pw.EventService(session)

        async def store(company, **changes):
            event = event_from_item({**item, "subject": "Özel Durum Açıklaması (Genel)", **changes})
            return (await service.process_raw_events([event], source, company))["outbox_created"]

        assert await store(company) == 1
        assert await store(company, subject="Özel Durum Açıklaması") == 0  # KAP renamed the form
        assert await store(company, publishDate="08.12.2026 17:08:20") == 0
        assert await store(other) == 1  # one row per concerned company stays
        assert await store(company, disclosureIndex=1708752) == 1  # same title, another disclosure
