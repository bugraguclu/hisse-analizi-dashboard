"""Quality worker — daily cross-source/freshness checks + housekeeping.

Schedule (Europe/Istanbul): ``quality.daily`` runs once at
``settings.quality_daily_run_time`` (default 19:30 — after the market's daily bars
job (18:40; ``MARKET_DAILY_BARS_AFTER``), the fundamentals ratio job (from
``FUNDAMENTALS_RATIOS_HOUR``, default 19:00) and the FX bulletin (15:35;
``macro_worker._FX_TIME``) have all had a chance to land) and, on worker start,
immediately if the last successful ``quality.daily`` run is older than
``QUALITY_STALE_RUN_HOURS`` (default 24h) or than the last scheduled time — covers a
worker that was down across its scheduled time. When only the archive step is missing
(the worker was stopped in between), only that step runs. Weekdays on which the archive
did not run at all are marked as not collected.

``run_quality_once`` is the manual/admin entry point (also used for the "run it for
real" verification run): it takes ``polling_worker.source_lock`` so a manual trigger
and the scheduled loop never race, wraps the checks in ``run_job("quality.daily")``
and then runs housekeeping (best-effort, does not fail the run): purge expired
``data_snapshots``, old ``data_quality_checks`` (``QUALITY_RETENTION_DAYS``, default
90) and old ``ingestion_runs`` (``QUALITY_INGESTION_RETENTION_DAYS``, default 30).
Last, the day's copy of the overwritten datasets goes to ``daily_archive``
(``src/services/archive.py``; ``ARCHIVE_DAILY_ENABLED``), also best-effort. It has its
own run record (``archive.daily``), and the loop retries the datasets that failed a few
times before midnight: these values cannot be collected later.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import market_calendar
from src.core.config import settings
from src.core.time import to_utc, utcnow
from src.db.models import IngestionRun
from src.db.repositories.idempotency import IdempotencyRepository
from src.db.repositories.platform import QualityCheckRepository, SnapshotRepository
from src.db.repositories.retention import RetentionRepository
from src.db.session import async_session_factory
from src.services import archive, quality_service
from src.services.ingestion import latest_runs, run_job, source_lock
from src.workers.polling_worker import sleep_or_stop

logger = structlog.get_logger(__name__)

ISTANBUL_TZ = ZoneInfo("Europe/Istanbul")
JOB_NAME = "quality.daily"
ARCHIVE_JOB_NAME = "archive.daily"
ARCHIVE_RETRY_MINUTES = (10, 30, 60, 120)


def _parse_hhmm(value: str, default: dtime) -> dtime:
    try:
        hours, minutes = str(value).strip().split(":", 1)
        return dtime(int(hours), int(minutes))
    except (ValueError, TypeError):
        return default


def next_run_time(now: datetime, at: dtime) -> datetime:
    """Next Istanbul-local ``datetime`` at time-of-day ``at``, strictly after ``now``."""
    moment = now.astimezone(ISTANBUL_TZ) if now.tzinfo is not None else now.replace(tzinfo=ISTANBUL_TZ)
    candidate = moment.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    if candidate > moment:
        return candidate
    return candidate + timedelta(days=1)


async def _run_checks(names: list[str] | None) -> dict[str, Any]:
    async with async_session_factory() as session:
        results = await quality_service.run_quality_checks(session, names=names)
    summary = quality_service.summarize_results(results)
    return {"results": results, "summary": summary}


async def _purge_old_ingestion_runs(before: datetime, batch_size: int = 1000) -> int:
    async with async_session_factory() as session:
        deleted = await RetentionRepository(session).purge_ingestion_runs(before=before, batch_size=batch_size)
        await session.commit()
        return deleted


async def _run_bounded_purge(
    purge_fn: Callable[[AsyncSession, int], Awaitable[int]],
    *,
    batch_size: int,
    max_batches: int,
) -> int:
    total = 0
    limit = max(1, batch_size)
    batches = max(1, max_batches)
    for _ in range(batches):
        async with async_session_factory() as session:
            deleted = await purge_fn(session, limit)
            await session.commit()
        total += deleted
        if deleted < limit:
            break
    return total


async def _housekeeping() -> dict[str, Any]:
    now = utcnow()
    batch_size = max(1, settings.quality_housekeeping_batch_size)
    max_batches = max(1, settings.quality_housekeeping_max_batches)

    tasks: tuple[tuple[str, Callable[[AsyncSession, int], Awaitable[int]]], ...] = (
        (
            "snapshots",
            lambda s, b: SnapshotRepository(s).purge_expired(
                now=now, grace_days=settings.quality_snapshot_purge_grace_days, batch_size=b
            ),
        ),
        (
            "quality_checks",
            lambda s, b: QualityCheckRepository(s).purge_older_than(
                before=now - timedelta(days=settings.quality_retention_days), batch_size=b
            ),
        ),
        (
            "ingestion_runs",
            lambda s, b: RetentionRepository(s).purge_ingestion_runs(
                before=now - timedelta(days=settings.quality_ingestion_retention_days), batch_size=b
            ),
        ),
        (
            "idempotency_receipts",
            lambda s, b: IdempotencyRepository(s).purge_expired(
                before=now - timedelta(days=settings.quality_idempotency_grace_days), batch_size=b
            ),
        ),
        (
            "audit_log",
            lambda s, b: RetentionRepository(s).purge_audit_logs(
                before=now - timedelta(days=settings.quality_audit_retention_days), batch_size=b
            ),
        ),
        (
            "client_errors",
            lambda s, b: RetentionRepository(s).purge_client_errors(
                before=now - timedelta(days=settings.client_error_retention_days), batch_size=b
            ),
        ),
    )
    if settings.quality_news_retention_days > 0:
        # Opt-in only: the news store is compact and kept for later analysis (docs/data-platform.md §7.6).
        news_cutoff = now - timedelta(days=settings.quality_news_retention_days)
        tasks = (
            *tasks,
            (
                "news_items",
                lambda s, b: RetentionRepository(s).purge_news_items(before=news_cutoff, batch_size=b),
            ),
        )
    if settings.quality_events_retention_days > 0:
        # Opt-in only: deleted KAP disclosures cannot be fetched back (catch-up is bounded).
        events_cutoff = now - timedelta(days=settings.quality_events_retention_days)
        tasks = (
            *tasks,
            (
                "normalized_events",
                lambda s, b: RetentionRepository(s).purge_normalized_events(before=events_cutoff, batch_size=b),
            ),
            (
                "raw_events",
                lambda s, b: RetentionRepository(s).purge_raw_events(before=events_cutoff, batch_size=b),
            ),
        )
    else:
        logger.debug("quality_housekeeping_events_kept", reason="QUALITY_EVENTS_RETENTION_DAYS=0")

    results: dict[str, Any] = {}
    for table, fn in tasks:
        try:
            results[table] = await _run_bounded_purge(fn, batch_size=batch_size, max_batches=max_batches)
        except Exception as e:
            logger.warning("quality_housekeeping_table_failed", table=table, error=f"{type(e).__name__}: {e}")
            results[table] = {"error": f"{type(e).__name__}: {e}"}
    return results


async def _mark_skipped_days(session: AsyncSession, day: date) -> None:
    """Mark the trading days between the last archive run and ``day``: nothing was collected on them."""
    last_run = await session.scalar(
        select(func.max(IngestionRun.started_at)).where(
            IngestionRun.job == ARCHIVE_JOB_NAME,
            IngestionRun.status.in_(("ok", "partial")),
            IngestionRun.started_at < datetime.combine(day, dtime(0, 0), tzinfo=ISTANBUL_TZ),
        )
    )
    if last_run is None:
        return
    skipped = to_utc(last_run).astimezone(ISTANBUL_TZ).date() + timedelta(days=1)
    while skipped < day:
        if market_calendar.current().is_trading_day(skipped):
            for dataset in archive.DATASETS:
                await archive.mark_missing(session, dataset, skipped)
        skipped += timedelta(days=1)
    await session.commit()


async def _archive(names: list[str] | None = None) -> dict[str, str]:
    day = datetime.now(ISTANBUL_TZ).date()
    async with run_job(ARCHIVE_JOB_NAME, scope="selected" if names else "all") as run:
        async with async_session_factory() as session:
            await _mark_skipped_days(session, day)
            outcome = await archive.run_daily(session, day, names)
        run.items_total = len(outcome)
        run.items_failed = len(archive.failed_datasets(outcome))
        run.items_ok = run.items_total - run.items_failed
        run.details = {"day": day.isoformat(), "datasets": outcome}
    return outcome


async def _retry_archive(stop: asyncio.Event, outcome: dict[str, Any], run_at: dtime) -> None:
    """Retry the datasets ``run_quality_once`` could not archive, until midnight or the next daily run."""
    archived = outcome.get("archive")
    if not archived:
        return
    failed = list(archive.DATASETS) if "error" in archived else archive.failed_datasets(archived)
    now = datetime.now(ISTANBUL_TZ)
    deadline = min(next_run_time(now, dtime(0, 0)), next_run_time(now, run_at))
    for minutes in ARCHIVE_RETRY_MINUTES:
        if not failed or datetime.now(ISTANBUL_TZ) + timedelta(minutes=minutes) >= deadline:
            return
        await sleep_or_stop(stop, minutes * 60)
        if stop.is_set():
            return
        try:
            failed = archive.failed_datasets(await _archive(failed))
        except Exception as e:
            logger.warning("archive_retry_failed", error=f"{type(e).__name__}: {e}")


async def run_quality_once(names: list[str] | None = None) -> dict[str, Any]:
    """Run the quality checks now, then best-effort housekeeping (manual/admin trigger)."""
    async with source_lock(JOB_NAME) as acquired:
        if not acquired:
            logger.info("quality_job_skipped_locked", job=JOB_NAME)
            return {"skipped": "locked"}
        async with run_job(JOB_NAME, scope="selected" if names else "all") as run:
            outcome = await _run_checks(names)
            summary = outcome["summary"]
            run.items_total = summary["total"]
            run.items_failed = summary["fail"]
            run.items_ok = summary["total"] - summary["fail"]
            run.details = {"summary": summary}
        try:
            outcome["housekeeping"] = await _housekeeping()
        except Exception as e:
            logger.warning("quality_housekeeping_failed", error=f"{type(e).__name__}: {e}")
            outcome["housekeeping"] = {"error": str(e)}
        if settings.archive_daily_enabled:
            try:
                outcome["archive"] = await _archive()
            except Exception as e:
                logger.warning("archive_daily_failed", error=f"{type(e).__name__}: {e}")
                outcome["archive"] = {"error": str(e)}
        return outcome


async def _last_successful_run_at(job: str = JOB_NAME) -> datetime | None:
    async with async_session_factory() as session:
        runs = await latest_runs(session, jobs=[job], per_job=5)
    for run in runs:
        if run.status in ("ok", "partial") and run.finished_at is not None:
            return to_utc(run.finished_at)
    return None


async def quality_loop(stop: asyncio.Event) -> None:
    """Run ``quality.daily`` on its schedule until ``stop`` is set (wired by
    ``run_workers.DATA_PLATFORM_LOOPS``)."""
    if not settings.quality_worker_enabled:
        logger.info("quality_worker_disabled")
        return
    logger.info("quality_loop_started", run_time=settings.quality_daily_run_time)
    run_at = _parse_hhmm(settings.quality_daily_run_time, dtime(19, 30))

    try:
        now = datetime.now(ISTANBUL_TZ)
        due = next_run_time(now, run_at) - timedelta(days=1)  # the last scheduled time
        last_ok = await _last_successful_run_at()
        if last_ok is None or last_ok < max(due, now - timedelta(hours=settings.quality_stale_run_hours)):
            await _retry_archive(stop, await run_quality_once(), run_at)
        elif settings.archive_daily_enabled:
            archived = await _last_successful_run_at(ARCHIVE_JOB_NAME)
            if archived is None or archived < due:
                await _retry_archive(stop, {"archive": await _archive()}, run_at)
    except Exception as e:  # DB unreachable at start-up: try again at the scheduled time
        logger.error("quality_startup_check_failed", error=f"{type(e).__name__}: {e}")

    while not stop.is_set():
        now = datetime.now(ISTANBUL_TZ)
        target = next_run_time(now, run_at)
        await sleep_or_stop(stop, (target - now).total_seconds())
        if stop.is_set():
            break
        try:
            outcome = await run_quality_once()
        except Exception as e:  # keep the loop alive across a bad cycle
            logger.error("quality_cycle_error", error=f"{type(e).__name__}: {e}")
            # The run stopped before the archive step (e.g. a short database outage).
            outcome = {"archive": {"error": str(e)}} if settings.archive_daily_enabled else {}
        await _retry_archive(stop, outcome, run_at)
    logger.info("quality_loop_stopped")
