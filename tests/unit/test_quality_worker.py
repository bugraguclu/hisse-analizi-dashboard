"""Tests for ``src.workers.quality_worker``: scheduling, run_quality_once, bounded housekeeping."""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from datetime import datetime, timedelta, timezone
from datetime import time as dtime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.enums import EventType, NotificationProvider, SourceKind
from src.core.time import utcnow
from src.db.models import (
    AuditLog,
    Company,
    DataQualityCheck,
    DataSnapshot,
    EventOutbox,
    IdempotencyReceipt,
    IngestionRun,
    NewsArticle,
    NormalizedEvent,
    Notification,
    NotificationRule,
    RawEvent,
    Source,
)
from src.services.ingestion import JobRun
from src.workers import quality_worker as qw
from src.services.news_service import url_hash

IST = ZoneInfo("Europe/Istanbul")


def test_parse_hhmm_valid_and_fallback():
    assert qw._parse_hhmm("19:30", dtime(18, 0)) == dtime(19, 30)
    assert qw._parse_hhmm(" 07:05 ", dtime(18, 0)) == dtime(7, 5)
    assert qw._parse_hhmm("bad-time", dtime(18, 0)) == dtime(18, 0)
    assert qw._parse_hhmm("25:99", dtime(18, 0)) == dtime(18, 0)


def test_next_run_time_picks_today_or_tomorrow():
    before = datetime(2026, 9, 23, 18, 0, tzinfo=IST)
    after = datetime(2026, 9, 23, 20, 0, tzinfo=IST)
    assert qw.next_run_time(before, dtime(19, 30)) == datetime(2026, 9, 23, 19, 30, tzinfo=IST)
    assert qw.next_run_time(after, dtime(19, 30)) == datetime(2026, 9, 24, 19, 30, tzinfo=IST)


async def test_run_quality_once_skips_when_locked(monkeypatch):
    @contextlib.asynccontextmanager
    async def locked_out(_name):
        yield False

    monkeypatch.setattr(qw, "source_lock", locked_out)
    assert await qw.run_quality_once() == {"skipped": "locked"}


async def test_run_quality_once_isolates_housekeeping_errors(monkeypatch):
    @contextlib.asynccontextmanager
    async def acquired_lock(_name):
        yield True

    @contextlib.asynccontextmanager
    async def fake_run_job(_job, scope=None):
        yield type("Run", (), {"items_total": 0, "items_ok": 0, "items_failed": 0, "details": {}})()

    async def fake_checks(_names):
        return {"results": [], "summary": {"total": 1, "pass": 1, "warn": 0, "fail": 0}}

    async def failing_housekeeping():
        raise RuntimeError("cleanup boom")

    monkeypatch.setattr(qw, "source_lock", acquired_lock)
    monkeypatch.setattr(qw, "run_job", fake_run_job)
    monkeypatch.setattr(qw, "_run_checks", fake_checks)
    monkeypatch.setattr(qw, "_housekeeping", failing_housekeeping)
    monkeypatch.setattr(qw.settings, "archive_daily_enabled", False)

    outcome = await qw.run_quality_once()
    assert outcome["summary"]["pass"] == 1
    assert outcome["housekeeping"] == {"error": "cleanup boom"}


async def test_archive_result_gets_its_own_run_record(monkeypatch):
    runs = []

    @contextlib.asynccontextmanager
    async def fake_run_job(job, scope=None):
        run = JobRun(job=job, scope=scope)
        runs.append(run)
        yield run

    @contextlib.asynccontextmanager
    async def fake_session():
        yield None

    async def fake_run_daily(_session, _day, names=None):
        return {"screener": "error: RuntimeError", "shareholders": "unchanged"}

    monkeypatch.setattr(qw, "run_job", fake_run_job)
    monkeypatch.setattr(qw, "async_session_factory", fake_session)
    monkeypatch.setattr(qw.archive, "run_daily", fake_run_daily)
    monkeypatch.setattr(qw, "_mark_skipped_days", AsyncMock())

    await qw._archive()
    [run] = runs
    assert (run.job, run.scope, run.status) == ("archive.daily", "all", "partial")
    assert (run.items_total, run.items_ok, run.items_failed) == (2, 1, 1)
    assert run.details["datasets"]["screener"] == "error: RuntimeError"


def _fake_clock(monkeypatch, start):
    clock = {"now": start}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"]

    async def fake_sleep(_stop, seconds):
        clock["now"] += timedelta(seconds=seconds)

    monkeypatch.setattr(qw, "datetime", Clock)
    monkeypatch.setattr(qw, "sleep_or_stop", fake_sleep)
    return clock


async def test_failed_archive_datasets_are_retried_the_same_evening(monkeypatch):
    clock = _fake_clock(monkeypatch, datetime(2026, 9, 23, 19, 35, tzinfo=IST))
    results = iter([{"screener": "error: A", "macro_markets": "stored"}, {"screener": "stored"}])
    calls = []

    async def fake_archive(names=None):
        calls.append((clock["now"].strftime("%H:%M"), names))
        return next(results)

    monkeypatch.setattr(qw, "_archive", fake_archive)
    first = {"screener": "error: A", "macro_markets": "error: B", "shareholders": "unchanged"}
    await qw._retry_archive(asyncio.Event(), {"archive": first}, dtime(19, 30))
    assert calls == [("19:45", ["screener", "macro_markets"]), ("20:15", ["screener"])]

    calls.clear()
    await qw._retry_archive(asyncio.Event(), {"skipped": "locked"}, dtime(19, 30))
    assert calls == []


async def test_the_day_is_archived_later_when_the_scheduled_run_crashes(monkeypatch):
    clock = _fake_clock(monkeypatch, datetime(2026, 9, 23, 19, 0, tzinfo=IST))
    stop = asyncio.Event()
    calls = []

    async def recent_run(_job=None):
        return qw.utcnow()

    async def crashing_run():
        raise RuntimeError("database down")

    async def fake_archive(names=None):
        calls.append((clock["now"].strftime("%H:%M"), names))
        stop.set()
        return {name: "stored" for name in names}

    monkeypatch.setattr(qw, "_last_successful_run_at", recent_run)
    monkeypatch.setattr(qw, "run_quality_once", crashing_run)
    monkeypatch.setattr(qw, "_archive", fake_archive)
    monkeypatch.setattr(qw.settings, "quality_worker_enabled", True)
    monkeypatch.setattr(qw.settings, "quality_daily_run_time", "19:30")
    monkeypatch.setattr(qw.settings, "archive_daily_enabled", True)

    await asyncio.wait_for(qw.quality_loop(stop), timeout=5)
    assert calls == [("19:40", list(qw.archive.DATASETS))]


async def _startup_calls(monkeypatch, now, *, last_quality, last_archive):
    """What the loop runs at start-up, given when the two jobs last succeeded."""
    _fake_clock(monkeypatch, now)
    stop = asyncio.Event()
    calls = []
    last = {"quality.daily": last_quality, "archive.daily": last_archive}

    async def last_run(job="quality.daily"):
        return last[job]

    async def full_run():
        calls.append("quality")
        stop.set()
        return {"archive": {}}

    async def fake_archive(names=None):
        calls.append("archive")
        stop.set()
        return {}

    async def no_wait(_stop, _seconds):
        stop.set()

    monkeypatch.setattr(qw, "sleep_or_stop", no_wait)
    monkeypatch.setattr(qw, "_last_successful_run_at", last_run)
    monkeypatch.setattr(qw, "run_quality_once", full_run)
    monkeypatch.setattr(qw, "_archive", fake_archive)
    monkeypatch.setattr(qw.settings, "quality_worker_enabled", True)
    monkeypatch.setattr(qw.settings, "quality_daily_run_time", "19:30")
    monkeypatch.setattr(qw.settings, "archive_daily_enabled", True)
    await asyncio.wait_for(qw.quality_loop(stop), timeout=5)
    return calls


async def test_startup_runs_what_the_worker_missed_at_the_scheduled_time(monkeypatch):
    def at(day, hour, minute):
        return datetime(2026, 9, day, hour, minute, tzinfo=IST)

    # Restarted over 19:30: the last run is less than 24 hours old, but today's was missed.
    missed = await _startup_calls(monkeypatch, at(23, 20, 0), last_quality=at(22, 23, 0), last_archive=at(22, 23, 1))
    assert missed == ["quality"]
    # Stopped between the checks and the archive.
    half = await _startup_calls(monkeypatch, at(23, 19, 40), last_quality=at(23, 19, 31), last_archive=at(22, 19, 32))
    assert half == ["archive"]
    done = await _startup_calls(monkeypatch, at(24, 10, 0), last_quality=at(23, 19, 31), last_archive=at(23, 19, 32))
    assert done == []


async def test_days_without_an_archive_run_are_marked_as_not_collected(pg_factory, monkeypatch):
    friday, monday, tuesday = (datetime(2026, 9, day, 19, 32, tzinfo=IST) for day in (18, 21, 22))
    wednesday = datetime(2026, 9, 23, 19, 32, tzinfo=IST)
    async with pg_factory() as session:
        session.add(IngestionRun(job="archive.daily", status="ok", started_at=friday, finished_at=friday))
        # Stopped halfway through: the datasets it did not reach are unknown.
        session.add(IngestionRun(job="archive.daily", status="running", started_at=tuesday))
        await qw.archive.store(session, "shareholders", friday.date(), [{"ticker": "THYAO", "share_pct": 49}])
        await session.commit()

    async def collect(_session):
        return [{"ticker": "THYAO", "share_pct": 49}]

    @contextlib.asynccontextmanager
    async def fake_run_job(job, scope=None):
        yield JobRun(job=job, scope=scope)

    monkeypatch.setattr(qw, "run_job", fake_run_job)
    monkeypatch.setattr(qw, "async_session_factory", pg_factory)
    monkeypatch.setattr(qw.archive, "DATASETS", {"shareholders": collect})
    _fake_clock(monkeypatch, wednesday)
    await qw._archive()

    async with pg_factory() as session:
        days = await qw.archive.load(session, "shareholders")
    assert [(day, len(rows)) for day, rows in days] == [
        (friday.date(), 1), (monday.date(), 0), (tuesday.date(), 0), (wednesday.date(), 1),
    ]


async def test_archive_retries_stop_before_midnight_and_before_the_next_run(monkeypatch):
    calls = []

    async def always_failing(names=None):
        calls.append(names)
        raise RuntimeError("database down")

    monkeypatch.setattr(qw, "_archive", always_failing)
    _fake_clock(monkeypatch, datetime(2026, 9, 23, 23, 30, tzinfo=IST))
    await qw._retry_archive(asyncio.Event(), {"archive": {"error": "database down"}}, dtime(19, 30))
    assert calls == [list(qw.archive.DATASETS)]  # 23:40, the next one would be after midnight

    calls.clear()
    _fake_clock(monkeypatch, datetime(2026, 9, 23, 19, 25, tzinfo=IST))
    await qw._retry_archive(asyncio.Event(), {"archive": {"error": "database down"}}, dtime(19, 30))
    assert calls == []


async def test_last_successful_run_at_normalizes_naive_datetimes(monkeypatch):
    naive_finished = datetime(2026, 9, 23, 16, 30)  # naive UTC

    @contextlib.asynccontextmanager
    async def fake_session_ctx():
        yield None

    async def fake_latest_runs(_session, *, jobs, per_job):
        return [
            IngestionRun(
                id=uuid.uuid4(),
                job=jobs[0],
                status="ok",
                started_at=naive_finished,
                finished_at=naive_finished,
            )
        ]

    monkeypatch.setattr(qw, "async_session_factory", fake_session_ctx)
    monkeypatch.setattr(qw, "latest_runs", fake_latest_runs)

    last_ok = await qw._last_successful_run_at()
    assert last_ok is not None
    assert last_ok.tzinfo == timezone.utc
    # Subtracting from utcnow() must not raise TypeError
    _ = utcnow() - last_ok


async def test_housekeeping_bounded_fk_safe_and_preserves_manifests(pg_session, pg_url, monkeypatch):
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    test_engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(qw, "async_session_factory", factory)
    monkeypatch.setattr(qw.settings, "quality_housekeeping_batch_size", 2)
    monkeypatch.setattr(qw.settings, "quality_housekeeping_max_batches", 2)
    monkeypatch.setattr(qw.settings, "quality_news_retention_days", 90)
    monkeypatch.setattr(qw.settings, "quality_events_retention_days", 365)
    monkeypatch.setattr(qw.settings, "quality_audit_retention_days", 180)
    monkeypatch.setattr(qw.settings, "quality_idempotency_grace_days", 0)

    now = utcnow()
    old_500 = now - timedelta(days=500)
    old_200 = now - timedelta(days=200)
    old_100 = now - timedelta(days=100)
    fresh = now - timedelta(days=1)

    company = Company(ticker="THYAO", legal_name="THY", display_name="THY", tracking_tier="core")
    source = Source(code="kap", name="KAP", kind=SourceKind.KAP)
    pg_session.add_all([company, source])
    await pg_session.flush()

    # 1. Snapshots: manifest with expired expires_at MUST survive; transient expired purged
    pg_session.add_all(
        [
            DataSnapshot(
                key="fundamentals.statements:THYAO",
                kind="fundamentals.refresh",
                payload={"ok": True},
                source="kap",
                fetched_at=old_200,
                expires_at=old_200,
            ),
            DataSnapshot(
                key="test:transient-expired",
                kind="test",
                payload={"ok": True},
                source="test",
                fetched_at=old_200,
                expires_at=old_200,
            ),
        ]
    )

    # 2. Quality checks & ingestion runs
    pg_session.add(DataQualityCheck(check_name="freshness.quotes", status="pass", checked_at=old_200))
    pg_session.add(IngestionRun(job="quality.daily", status="ok", started_at=old_200, finished_at=old_200))

    # 3. 5 expired news_items (batch_size=2, max_batches=2 -> max 4 deleted, 1 remains) + 1 fresh
    for i in range(5):
        pg_session.add(
            NewsArticle(
                title=f"Old {i}",
                url=f"https://example.com/old/{i}",
                url_hash=url_hash(f"https://example.com/old/{i}"),
                published_at=old_100,
                created_at=old_100,
            )
        )
    pg_session.add(
        NewsArticle(
            title="Fresh",
            url="https://example.com/fresh",
            url_hash=url_hash("https://example.com/fresh"),
            published_at=fresh,
            created_at=fresh,
        )
    )

    # 4. Idempotency receipts (1 expired, 1 future)
    pg_session.add_all(
        [
            IdempotencyReceipt(scope="alerts", request_id="old-1", payload_hash="a", expires_at=old_100),
            IdempotencyReceipt(
                scope="alerts", request_id="live-1", payload_hash="b", expires_at=now + timedelta(hours=12)
            ),
        ]
    )

    # 5. Raw/Normalized events: one protected by outbox, one protected by notification, one unreferenced
    raw_outbox = RawEvent(
        source_id=source.id,
        company_id=company.id,
        content_hash="h-outbox",
        fetched_at=old_500,
        created_at=old_500,
    )
    raw_notif = RawEvent(
        source_id=source.id,
        company_id=company.id,
        content_hash="h-notif",
        fetched_at=old_500,
        created_at=old_500,
    )
    raw_free = RawEvent(
        source_id=source.id,
        company_id=company.id,
        content_hash="h-free",
        fetched_at=old_500,
        created_at=old_500,
    )
    raw_orphan = RawEvent(
        source_id=source.id,
        company_id=company.id,
        content_hash="h-orphan",
        fetched_at=old_500,
        created_at=old_500,
    )
    pg_session.add_all([raw_outbox, raw_notif, raw_free, raw_orphan])
    await pg_session.flush()

    norm_outbox = NormalizedEvent(
        raw_event_id=raw_outbox.id,
        company_id=company.id,
        event_type=EventType.KAP_DISCLOSURE,
        published_at=old_500,
        source_code="kap",
        dedup_key="d-outbox",
        created_at=old_500,
    )
    norm_notif = NormalizedEvent(
        raw_event_id=raw_notif.id,
        company_id=company.id,
        event_type=EventType.KAP_DISCLOSURE,
        published_at=old_500,
        source_code="kap",
        dedup_key="d-notif",
        created_at=old_500,
    )
    norm_free = NormalizedEvent(
        raw_event_id=raw_free.id,
        company_id=company.id,
        event_type=EventType.KAP_DISCLOSURE,
        published_at=old_500,
        source_code="kap",
        dedup_key="d-free",
        created_at=old_500,
    )
    pg_session.add_all([norm_outbox, norm_notif, norm_free])
    await pg_session.flush()

    outbox_entry = EventOutbox(normalized_event_id=norm_outbox.id, created_at=old_500)
    outbox_for_notif = EventOutbox(normalized_event_id=norm_notif.id, created_at=old_500)
    rule = NotificationRule(company_id=company.id, email="user@example.com")
    pg_session.add_all([outbox_entry, outbox_for_notif, rule])
    await pg_session.flush()

    pg_session.add(
        Notification(
            rule_id=rule.id,
            outbox_id=outbox_for_notif.id,
            normalized_event_id=norm_notif.id,
            email="user@example.com",
            provider=NotificationProvider.DRY_RUN,
            created_at=old_500,
        )
    )

    # 6. Audit logs (1 old, 1 fresh)
    pg_session.add_all(
        [
            AuditLog(action="old_action", created_at=old_200),
            AuditLog(action="fresh_action", created_at=fresh),
        ]
    )
    await pg_session.commit()

    norm_outbox_id = norm_outbox.id
    norm_notif_id = norm_notif.id
    norm_free_id = norm_free.id
    raw_outbox_id = raw_outbox.id
    raw_notif_id = raw_notif.id
    raw_free_id = raw_free.id
    raw_orphan_id = raw_orphan.id

    try:
        summary = await qw._housekeeping()
        assert summary["snapshots"] == 1
        assert summary["quality_checks"] == 1
        assert summary["ingestion_runs"] == 1
        assert summary["news_items"] == 4  # bounded by batch_size=2 * max_batches=2
        assert summary["idempotency_receipts"] == 1
        assert summary["normalized_events"] == 1  # only norm_free deleted
        assert summary["raw_events"] == 2  # raw_free (just unlinked) + raw_orphan
        assert summary["audit_log"] == 1

        pg_session.expire_all()
        assert await pg_session.get(DataSnapshot, "fundamentals.statements:THYAO") is not None
        assert await pg_session.get(DataSnapshot, "test:transient-expired") is None
        assert len((await pg_session.execute(select(NewsArticle))).scalars().all()) == 2  # 1 old leftover + 1 fresh
        assert await pg_session.get(NormalizedEvent, norm_outbox_id) is not None
        assert await pg_session.get(NormalizedEvent, norm_notif_id) is not None
        assert await pg_session.get(NormalizedEvent, norm_free_id) is None
        assert await pg_session.get(RawEvent, raw_outbox_id) is not None
        assert await pg_session.get(RawEvent, raw_notif_id) is not None
        assert await pg_session.get(RawEvent, raw_free_id) is None
        assert await pg_session.get(RawEvent, raw_orphan_id) is None
    finally:
        await test_engine.dispose()


async def test_housekeeping_isolates_per_table_errors(pg_session, pg_url, monkeypatch):
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    test_engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(qw, "async_session_factory", factory)

    async def boom(*args, **kwargs):
        raise RuntimeError("news failure")

    monkeypatch.setattr(qw.RetentionRepository, "purge_news_items", boom)
    monkeypatch.setattr(qw.settings, "quality_news_retention_days", 90)
    pg_session.add(AuditLog(action="old", created_at=utcnow() - timedelta(days=200)))
    await pg_session.commit()

    try:
        summary = await qw._housekeeping()
        assert isinstance(summary["news_items"], dict) and "news failure" in summary["news_items"]["error"]
        assert summary["audit_log"] == 1
    finally:
        await test_engine.dispose()


async def test_housekeeping_keeps_kap_event_archive_by_default(monkeypatch):
    """QUALITY_EVENTS_RETENTION_DAYS=0 (default) never purges normalized_events/raw_events."""

    async def fake_purge(fn, *, batch_size, max_batches):
        return 0

    monkeypatch.setattr(qw, "_run_bounded_purge", fake_purge)
    monkeypatch.setattr(qw.settings, "quality_events_retention_days", 0)
    monkeypatch.setattr(qw.settings, "quality_news_retention_days", 0)
    results = await qw._housekeeping()
    called = sorted(results)
    assert "normalized_events" not in called and "raw_events" not in called
    assert "news_items" not in called  # QUALITY_NEWS_RETENTION_DAYS=0 (default) keeps news
    assert {"audit_log", "snapshots"} <= set(called)

    monkeypatch.setattr(qw.settings, "quality_news_retention_days", 90)
    assert "news_items" in await qw._housekeeping()

    monkeypatch.setattr(qw.settings, "quality_events_retention_days", 365)
    results = await qw._housekeeping()
    assert {"normalized_events", "raw_events"} <= set(results)


def test_events_retention_defaults_to_keeping_everything():
    from src.core.config import Settings

    assert Settings.model_fields["quality_events_retention_days"].default == 0
