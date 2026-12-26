"""KAP content worker: background prefetch of disclosure texts (PostgreSQL-backed)."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import undefer

from src.adapters import kap
from src.adapters.kap import DisclosureContent, KapUnavailableError
from src.core.config import settings
from src.core.time import utcnow
from src.db.models import Company, NormalizedEvent, Source
from src.services import kap_search
from src.workers import content_worker
from tests.unit.kap_event_fixtures import add_company, add_event, kap_source, kap_url


@pytest.fixture(autouse=True)
def _kap_state():
    kap.reset_state()
    yield
    kap.reset_state()


def _content(index: str, *, attachments: list[dict] | None = None) -> DisclosureContent:
    return DisclosureContent(
        index=index,
        blocks=[{"type": "text", "text": f"Bildirim {index}: pay geri alım programı"}],
        attachments=attachments or [],
        summary="Geri alım",
    )


class Fetcher:
    def __init__(self, outcomes: dict[str, object]) -> None:
        self.outcomes = outcomes
        self.calls: list[str] = []

    async def __call__(self, index: str) -> DisclosureContent:
        self.calls.append(index)
        outcome = self.outcomes.get(index, _content(index))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome  # type: ignore[return-value]


class Pauses:
    def __init__(self) -> None:
        self.seconds: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


async def _seed(factory, *indexes: int, extra_company_for: int | None = None, cached: int | None = None):
    now = utcnow()
    async with factory() as session:
        source = await kap_source(session)
        thyao = await add_company(session, "THYAO")
        pgsus = await add_company(session, "PGSUS")
        for offset, index in enumerate(indexes):
            content_json = {"v": kap.CONTENT_FORMAT_VERSION, "blocks": []} if index == cached else None
            body = "önbellekteki metin" if index == cached else None
            # Newest first: lower offsets are more recent.
            await add_event(session, source, thyao, url=kap_url(index), published_at=now - timedelta(hours=offset + 1),
                            content_json=content_json, body_text=body)
            if index == extra_company_for:
                await add_event(session, source, pgsus, url=kap_url(index), published_at=now - timedelta(hours=offset + 1))
        # Too old for the lookback window: never fetched.
        await add_event(session, source, thyao, url=kap_url(999),
                        published_at=now - timedelta(days=settings.kap_content_lookback_days + 5))
        await session.commit()


async def _rows(factory, index: int) -> list[NormalizedEvent]:
    async with factory() as session:
        query = select(NormalizedEvent).options(undefer(NormalizedEvent.content_json)).where(NormalizedEvent.event_url == kap_url(index))
        return list((await session.execute(query)).scalars())


async def test_stores_newest_first_paced_per_kap_request_and_becomes_searchable(pg_factory):
    await _seed(pg_factory, 11, 12)
    pdf = {"name": "ek.pdf", "id": "x", "type": "pdf", "status": "text", "text": "İHALE sonucu ekte"}
    fetch = Fetcher({"11": _content("11", attachments=[pdf, {"name": "a.xls", "type": "xls", "status": "unsupported"}])})
    pauses = Pauses()

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=pauses, session_factory=pg_factory)

    assert fetch.calls == ["11", "12"]  # 999 is outside the lookback window
    assert (stats.stored, stats.failed, stats.blocked) == (2, 0, False)
    interval = settings.kap_content_request_interval_seconds
    assert pauses.seconds == [interval * 2, interval]  # page + one PDF, then page only
    row = (await _rows(pg_factory, 11))[0]
    assert row.content_json["v"] == kap.CONTENT_FORMAT_VERSION and "[ek.pdf]" in row.body_text

    async with pg_factory() as session:
        hits = await kap_search.search_disclosures(
            session, kap_search.build_terms("ihale"), since=utcnow() - timedelta(days=2), until=utcnow()
        )
    assert [hit.event.event_url for hit in hits.hits] == [kap_url(11)]

    again = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=pauses, session_factory=pg_factory)
    assert again.queued == 0


async def test_a_disclosure_published_during_a_backlog_goes_next(pg_factory):
    await _seed(pg_factory, 13, 14, 15)
    fetch = Fetcher({})
    pauses = Pauses()

    async def pause_while_a_new_one_arrives(seconds: float) -> None:
        if not pauses.seconds:
            async with pg_factory() as session:
                source = (await session.execute(select(Source).where(Source.code == "kap"))).scalar_one()
                thyao = (await session.execute(select(Company).where(Company.ticker == "THYAO"))).scalar_one()
                await add_event(session, source, thyao, url=kap_url(16), published_at=utcnow())
                await session.commit()
        await pauses(seconds)

    stats = await content_worker.run_content_cycle(
        asyncio.Event(), fetch=fetch, pause=pause_while_a_new_one_arrives, session_factory=pg_factory
    )
    assert fetch.calls == ["13", "16", "14", "15"] and stats.queued == stats.stored == 4


async def test_kap_outage_stops_the_cycle_without_counting_an_attempt(pg_factory, monkeypatch):
    await _seed(pg_factory, 21, 22)
    fetch = Fetcher({"21": KapUnavailableError("WAF")})
    monkeypatch.setattr(kap, "cooling_down", lambda: bool(fetch.calls))

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)

    assert fetch.calls == ["21"] and stats.blocked
    assert all(row.content_attempts == 0 and row.content_json is None for row in await _rows(pg_factory, 21))


async def test_one_unanswered_disclosure_does_not_hold_up_older_ones(pg_factory):
    await _seed(pg_factory, 21, 22)
    fetch = Fetcher({"21": KapUnavailableError("HTTP 500")})

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)

    assert sorted(fetch.calls) == ["21", "22"] and (stats.stored, stats.failed, stats.blocked) == (1, 1, False)
    failed = (await _rows(pg_factory, 21))[0]
    assert failed.content_attempts == 0 and failed.content_attempted_at is not None  # retried later, never given up


async def test_several_unanswered_disclosures_in_a_row_stop_the_cycle(pg_factory):
    indexes = range(21, 26)
    await _seed(pg_factory, *indexes)
    fetch = Fetcher({str(index): KapUnavailableError("HTTP 502") for index in indexes})

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)

    assert len(fetch.calls) == content_worker.MAX_UNAVAILABLE_IN_A_ROW and stats.blocked


async def test_a_cooling_down_kap_is_not_touched(pg_factory, monkeypatch):
    await _seed(pg_factory, 31)
    monkeypatch.setattr(kap, "cooling_down", lambda: True)
    fetch = Fetcher({})

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)

    assert fetch.calls == [] and stats.blocked


async def test_a_broken_disclosure_is_retried_a_few_times_then_left_alone(pg_factory, monkeypatch):
    await _seed(pg_factory, 41, 42)
    fetch = Fetcher({"41": ValueError("unparseable page")})

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)
    assert fetch.calls == ["41", "42"] and (stats.failed, stats.stored) == (1, 1)
    assert (await _rows(pg_factory, 41))[0].content_attempts == 1

    # Within the retry gap it is not picked again; past it, it is — until the cap.
    assert (await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)).queued == 0
    monkeypatch.setattr(settings, "kap_content_retry_hours", -1.0)
    for _ in range(settings.kap_content_max_attempts + 2):
        await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)
    assert (await _rows(pg_factory, 41))[0].content_attempts == settings.kap_content_max_attempts
    assert fetch.calls.count("41") == settings.kap_content_max_attempts


async def test_unsettled_attachments_keep_the_text_searchable_and_back_off(pg_factory):
    await _seed(pg_factory, 51, 52)
    failed_pdf = {"name": "ek.pdf", "id": "x", "type": "pdf", "status": "failed"}
    fetch = Fetcher({"51": _content("51", attachments=[failed_pdf])})

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)

    assert fetch.calls == ["51"] and stats.partial == 1 and stats.blocked
    row = (await _rows(pg_factory, 51))[0]
    assert row.content_json is None  # a later cycle (or a view) fetches it again
    assert row.body_text == "Bildirim 51: pay geri alım programı" and row.content_attempts == 1


async def test_a_download_kap_refused_delays_the_retry_without_counting(pg_factory, monkeypatch):
    await _seed(pg_factory, 55)
    failed_pdf = {"name": "ek.pdf", "id": "x", "type": "pdf", "status": "failed"}
    fetch = Fetcher({"55": _content("55", attachments=[failed_pdf])})
    monkeypatch.setattr(kap, "cooling_down", lambda: False)

    async def fetch_then_cool_down(index: str) -> DisclosureContent:
        content = await fetch(index)
        monkeypatch.setattr(kap, "cooling_down", lambda: True)  # the PDF download hit the WAF
        return content

    stats = await content_worker.run_content_cycle(
        asyncio.Event(), fetch=fetch_then_cool_down, pause=Pauses(), session_factory=pg_factory
    )
    assert stats.partial == 1 and stats.blocked
    row = (await _rows(pg_factory, 55))[0]
    assert row.content_attempts == 0 and row.content_attempted_at is not None


async def test_a_new_company_row_copies_cached_content_instead_of_asking_kap(pg_factory):
    await _seed(pg_factory, 61, extra_company_for=61, cached=61)
    fetch = Fetcher({})

    stats = await content_worker.run_content_cycle(asyncio.Event(), fetch=fetch, pause=Pauses(), session_factory=pg_factory)

    assert fetch.calls == [] and stats.copied == 1
    rows = await _rows(pg_factory, 61)
    assert len(rows) == 2 and all(row.content_json is not None and row.body_text == "önbellekteki metin" for row in rows)


async def test_stop_ends_the_cycle_before_the_next_disclosure(pg_factory):
    await _seed(pg_factory, 71, 72)
    stop = asyncio.Event()
    fetch = Fetcher({})

    async def pause_and_stop(seconds: float) -> None:
        stop.set()

    await content_worker.run_content_cycle(stop, fetch=fetch, pause=pause_and_stop, session_factory=pg_factory)
    assert fetch.calls == ["71"]


async def test_disabled_loop_returns_at_once(monkeypatch):
    monkeypatch.setattr(settings, "kap_content_worker_enabled", False)
    await asyncio.wait_for(content_worker.content_loop(asyncio.Event()), timeout=1)


def test_a_long_disclosure_keeps_its_attachment_text_in_the_body():
    from src.services.disclosure_content import MAX_BODY_TEXT, blocks_to_text

    blocks = [{"type": "text", "text": "a" * (MAX_BODY_TEXT * 2)}]
    attachments = [{"name": "ek.pdf", "text": "İHALE sonucu"}]
    body = blocks_to_text(blocks, attachments)
    assert len(body) <= MAX_BODY_TEXT and body.endswith("[ek.pdf]\nİHALE sonucu")
    # Huge attachments still leave the disclosure's own text half of the budget.
    body = blocks_to_text(blocks, [{"name": "ek.pdf", "text": "b" * MAX_BODY_TEXT * 2}])
    assert body.startswith("a" * (MAX_BODY_TEXT // 2)) and len(body) == MAX_BODY_TEXT
    assert blocks_to_text([{"type": "text", "text": "kısa"}]) == "kısa"


@pytest.mark.parametrize("broken", ["store", "ocr"])
async def test_content_that_cannot_be_stored_does_not_hold_up_older_ones(pg_factory, broken):
    await _seed(pg_factory, 71, 72)
    bad = _content("71")
    if broken == "store":
        bad.blocks = [{"type": "text", "text": "NUL \x00 karakteri"}]  # PostgreSQL refuses it
    fetch = Fetcher({"71": bad})

    async def ocr(index, content):
        if broken == "ocr" and index == "71":
            raise ValueError("unexpected answer")
        return content, 0

    stats = await content_worker.run_content_cycle(
        asyncio.Event(), fetch=fetch, ocr=ocr, pause=Pauses(), session_factory=pg_factory
    )

    assert fetch.calls == ["71", "72"] and (stats.stored, stats.failed) == (1, 1)
    assert (await _rows(pg_factory, 71))[0].content_attempts == 1
