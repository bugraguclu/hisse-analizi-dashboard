"""Polling worker — fetches data from external sources for all active companies.

Concurrency / resilience model:
- Every source runs in its own loop. Since the data platform (market_worker /
  fundamentals_worker) took over prices and financial statements, only KAP is
  polled here; the price/financials branches stay for the admin "run once" /
  backfill endpoints and write through the same store-aware upserts.
- A source cycle holds a PostgreSQL session-level advisory lock on a dedicated
  connection: the same source is never polled twice at the same time, whether the
  second attempt comes from another worker replica or from the API's admin
  "run once" / backfill endpoints (which run in the API process).
- Companies are polled with bounded concurrency and are isolated from each other;
  no DB connection is held while waiting on the network.
- polling_state is updated once per cycle. When every company fails the source's
  consecutive_failures grows and the next cycle waits an exponential backoff with
  jitter (a failing source is retried later, never disabled for good).
- Shutdown is cooperative: the stop event is checked between companies and cycles.

KAP disclosures are kept for core companies and for any other company somebody has an
enabled KAP alert on (the shared list covers every company, so the request count stays the
same); disclosures published before such an alert was saved are stored without a push.
"""

import asyncio
import random
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.base import RawEventData
from src.adapters.financial_adapter import FinancialAdapter
from src.adapters.kap import KAPAdapter, KapUnavailableError
from src.adapters.price import PriceAdapter
from src.core.config import settings
from src.core.time import utcnow
from src.db.models import AlertRule, Company, PollingState, Source
from src.db.repository import CompanyRepository, PollingStateRepository, SourceRepository
from src.db.session import async_session_factory
from src.services.event_service import EventService, FinancialService, PriceService
from src.services.ingestion import _ADVISORY_LOCK_NAMESPACE, source_lock, source_lock_key

logger = structlog.get_logger(__name__)

# "price" -> market_worker (market.bars.daily updates polling_state "price"),
# "financials" -> fundamentals_worker (fundamentals.statements -> "financials").
POLL_SOURCES: tuple[str, ...] = ("kap",)
MANUAL_SOURCES: tuple[str, ...] = ("price", "financials")  # admin run-once / backfill only
# KAP needs ONE list request per cycle (shared by every company, see adapters.kap), so it
# can be polled every minute; per-company requests used to get throttled at 30 s.
DEFAULT_INTERVALS: dict[str, int] = {"kap": 60, "price": 300, "financials": 3600}
# Sources whose adapters hit the network once per cycle, not once per company.
_SHARED_FETCH_SOURCES = frozenset({"kap"})
MIN_INTERVAL_SECONDS = 10

_INTER_COMPANY_DELAY_SECONDS = 0.5
# KAP disclosure indexes are global and monotonic. The cursor only advances to
# disclosures published before the cycle started (minus clock-skew margin): later ones
# may have been missed by companies polled early in the cycle.
_CURSOR_SAFETY_MARGIN = timedelta(minutes=5)
# A disclosure published this shortly before an alert was saved still triggers it.
_ALERT_GRACE = timedelta(minutes=5)

__all__ = ["_ADVISORY_LOCK_NAMESPACE", "source_lock", "source_lock_key"]


def _lock_id(source_code: str) -> int:
    """Backward-compatible alias."""
    return source_lock_key(source_code)


def backoff_window(consecutive_failures: int) -> float:
    """Upper bound of the backoff after ``consecutive_failures`` failed cycles."""
    if consecutive_failures <= 0:
        return 0.0
    exponent = min(consecutive_failures - 1, 20)
    return float(min(settings.backoff_base_seconds * settings.backoff_factor**exponent, settings.backoff_max_seconds))


def compute_backoff(consecutive_failures: int, rng: random.Random | None = None) -> float:
    """Exponential backoff with "equal jitter": uniform in [window/2, window]."""
    window = backoff_window(consecutive_failures)
    if window <= 0:
        return 0.0
    return window / 2 + (rng or random).uniform(0, window / 2)


def _compute_backoff(consecutive_failures: int) -> float:
    """Backward-compatible alias (jittered)."""
    return compute_backoff(consecutive_failures)


def in_backoff(state: PollingState | None, now: datetime) -> bool:
    """True while a failing source must not be polled yet (lower jitter bound)."""
    if state is None or state.consecutive_failures <= 0 or state.last_attempt_at is None:
        return False
    return now < state.last_attempt_at + timedelta(seconds=backoff_window(state.consecutive_failures) / 2)


def kap_cursor_candidate(events: Sequence[RawEventData], cycle_started_at: datetime) -> int | None:
    """Highest numeric disclosure index that is safe to use as the next cursor."""
    cutoff = cycle_started_at - _CURSOR_SAFETY_MARGIN
    indexes = [
        int(e.external_id)
        for e in events
        if e.external_id and e.external_id.isdigit() and e.published_at is not None and e.published_at < cutoff
    ]
    return max(indexes) if indexes else None


async def _kap_alert_companies(session: AsyncSession) -> list[Company]:
    """Active companies outside the core tier with at least one enabled KAP alert."""
    watched = select(AlertRule.company_id).where(AlertRule.kind == "kap", AlertRule.enabled.is_(True))
    query = (
        select(Company)
        .where(Company.is_active.is_(True), Company.tracking_tier != "core", Company.id.in_(watched))
        .order_by(Company.ticker)
    )
    return list((await session.execute(query)).scalars())


async def _kap_alerts_since(session: AsyncSession, company: Company) -> datetime | None:
    """Oldest publication time that may alert for a company kept only because of its alerts.

    Its first poll brings the disclosures of the last two days, which nobody asked to be
    told about. None (no limit) for core companies.
    """
    if company.tracking_tier == "core":
        return None
    query = select(func.min(AlertRule.updated_at)).where(
        AlertRule.company_id == company.id, AlertRule.kind == "kap", AlertRule.enabled.is_(True)
    )
    saved_at = (await session.execute(query)).scalar_one_or_none()
    return saved_at - _ALERT_GRACE if saved_at is not None else None


async def _poll_company(
    source: Source,
    company: Company,
    state: PollingState | None,
    days: int | None,
    cycle_started_at: datetime,
) -> dict[str, Any]:
    """Fetch + store one company for one source. Never raises (except cancellation)."""
    ticker = company.ticker
    stats: dict[str, Any] = {"source": source.code, "ticker": ticker}
    try:
        if source.code == "kap":
            events = await KAPAdapter(ticker=ticker).fetch(state)
            async with async_session_factory() as session:
                alerts_since = await _kap_alerts_since(session, company) if events else None
                stats.update(
                    await EventService(session).process_raw_events(events, source, company, alerts_since=alerts_since)
                )
            stats["cursor"] = kap_cursor_candidate(events, cycle_started_at)
        elif source.code == "price":
            records = await PriceAdapter(ticker=ticker).fetch_prices(state, days=days)
            async with async_session_factory() as session:
                stats.update(await PriceService(session).process_prices(records, company))
        elif source.code == "financials":
            raw_data = await FinancialAdapter().fetch(ticker, state)
            async with async_session_factory() as session:
                stats.update(await FinancialService(session).process_financials(raw_data, company))
                await session.commit()
        else:
            raise ValueError(f"unknown source: {source.code}")
        stats["ok"] = True
    except Exception as e:
        # A shared KAP download failing fails every company alike: logged once per cycle.
        log = logger.debug if isinstance(e, KapUnavailableError) else logger.warning
        log("poll_company_error", source=source.code, ticker=ticker, error=str(e))
        stats["ok"] = False
        stats["error"] = f"{type(e).__name__}: {e}"[:500]
        if isinstance(e, KapUnavailableError):
            stats["source_unavailable"] = True
    return stats


async def _load_cycle_context(
    source_code: str,
) -> tuple[Source | None, PollingState | None, list[Company]]:
    async with async_session_factory() as session:
        source = await SourceRepository(session).get_by_code(source_code)
        if source is None or not source.enabled:
            return source, None, []
        state = await PollingStateRepository(session).upsert(source.id)
        companies = list(await CompanyRepository(session).get_all())
        if source_code == "kap":
            companies += await _kap_alert_companies(session)
        await session.commit()
        return source, state, companies


async def run_source_cycle(
    source_code: str,
    *,
    days: int | None = None,
    stop: asyncio.Event | None = None,
    respect_backoff: bool = True,
) -> dict[str, Any]:
    """Poll one source for every tracked company (one cycle)."""
    started_at = utcnow()
    summary: dict[str, Any] = {
        "source": source_code,
        "started_at": started_at.isoformat(),
        "companies": 0,
        "succeeded": 0,
        "failed": 0,
        "skipped": None,
        "interval_seconds": DEFAULT_INTERVALS.get(source_code, settings.default_poll_interval_seconds),
        "consecutive_failures": 0,
        "results": [],
    }

    source, state, companies = await _load_cycle_context(source_code)
    if source is None or not source.enabled or state is None:
        summary["skipped"] = "disabled" if source is not None else "unknown_source"
        return summary
    summary["interval_seconds"] = max(source.poll_interval_seconds or 0, MIN_INTERVAL_SECONDS)
    summary["consecutive_failures"] = state.consecutive_failures
    if state.consecutive_failures >= settings.max_consecutive_failures:
        logger.warning("source_degraded", source=source_code, failures=state.consecutive_failures, error=state.last_error)
    if respect_backoff and in_backoff(state, started_at):
        summary["skipped"] = "backoff"
        return summary

    async with source_lock(source_code) as acquired:
        if not acquired:
            logger.info("poll_source_skipped_locked", source=source_code)
            summary["skipped"] = "locked"
            return summary

        semaphore = asyncio.Semaphore(max(1, settings.worker_max_concurrency))
        unavailable: list[str] = []  # the shared KAP list failed: asking again per company is no use

        async def poll_one(company: Company) -> dict[str, Any]:
            if stop is not None and stop.is_set():
                return {"ticker": company.ticker, "skipped": "shutdown"}
            async with semaphore:
                if stop is not None and stop.is_set():
                    return {"ticker": company.ticker, "skipped": "shutdown"}
                if unavailable:
                    return {"source": source.code, "ticker": company.ticker, "ok": False, "error": unavailable[0]}
                result = await _poll_company(source, company, state, days, started_at)
                if result.pop("source_unavailable", False):
                    unavailable.append(result["error"])
                if source.code not in _SHARED_FETCH_SOURCES:
                    await asyncio.sleep(_INTER_COMPANY_DELAY_SECONDS)  # be gentle with upstream
                return result

        results = await asyncio.gather(*(poll_one(c) for c in companies))
        attempted = [r for r in results if "ok" in r]
        failed = [r for r in attempted if not r["ok"]]
        summary.update(companies=len(attempted), succeeded=len(attempted) - len(failed), failed=len(failed))
        summary["results"] = results

        if attempted:
            note = f"{len(failed)}/{len(attempted)} şirket başarısız; ilk hata: {failed[0]['error']}" if failed else None
            async with async_session_factory() as session:
                repo = PollingStateRepository(session)
                if len(failed) == len(attempted):
                    await repo.update_failure(source.id, note or "all companies failed")
                    summary["consecutive_failures"] = state.consecutive_failures + 1
                else:
                    cursors = [r["cursor"] for r in attempted if r.get("cursor") is not None]
                    current = state.last_seen_external_id
                    new_cursor = max(cursors) if cursors else None
                    if new_cursor is not None and current and current.isdigit() and int(current) >= new_cursor:
                        new_cursor = None
                    await repo.update_success(
                        source.id,
                        last_seen_external_id=str(new_cursor) if new_cursor is not None else None,
                        warning=note,
                    )
                    summary["consecutive_failures"] = 0
                await session.commit()

    ended_at = utcnow()
    first_error = next((r["error"] for r in summary["results"] if r.get("ok") is False), None)
    logger.info(
        "poll_cycle_complete",
        source=source_code,
        companies=summary["companies"],
        succeeded=summary["succeeded"],
        failed=summary["failed"],
        duration_seconds=round((ended_at - started_at).total_seconds(), 1),
        **({"first_error": first_error} if first_error else {}),
    )
    return summary


async def poll_source_for_company(source_code: str, ticker: str, days: int | None = None) -> dict[str, Any]:
    """Poll one source for a single company (manual runs / debugging).

    Does not take the source lock and does not touch polling_state.
    """
    started_at = utcnow()
    async with async_session_factory() as session:
        source = await SourceRepository(session).get_by_code(source_code)
        company = await CompanyRepository(session).get_by_ticker(ticker.strip().upper())
        state = await PollingStateRepository(session).get_by_source_id(source.id) if source else None
    if source is None or not source.enabled:
        return {"source": source_code, "ticker": ticker, "skipped": True}
    if company is None:
        return {"source": source_code, "ticker": ticker, "ok": False, "error": f"{ticker} company not found"}
    return await _poll_company(source, company, state, days, started_at)


async def poll_source(source_code: str, days: int | None = None) -> dict[str, Any]:
    """Run one cycle of a source now (admin trigger; ignores backoff, honours the lock)."""
    return await run_source_cycle(source_code, days=days, respect_backoff=False)


async def run_all_sources_once() -> list[dict[str, Any]]:
    """Tum kaynaklari tum sirketler icin bir kez poll et."""
    return [await poll_source(code) for code in POLL_SOURCES]


async def run_backfill(days: int | None = None, source_code: str | None = None) -> list[dict[str, Any]]:
    """Backfill: istenen kaynak(lar)i istenen gun araligiyla poll et.

    days yalnizca price kaynaginda gecmis aralik olarak kullanilir;
    kap/financials kaynaklari artimli calisir.
    """
    sources = [source_code] if source_code else list(POLL_SOURCES)
    return [await poll_source(code, days=days) for code in sources]


async def sleep_or_stop(stop: asyncio.Event, seconds: float) -> None:
    """Sleep that ends early when ``stop`` is set."""
    try:
        await asyncio.wait_for(stop.wait(), timeout=max(0.0, seconds))
    except TimeoutError:
        pass


async def _source_loop(source_code: str, stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        cycle_started = loop.time()
        interval: float = DEFAULT_INTERVALS.get(source_code, settings.default_poll_interval_seconds)
        failures = 0
        try:
            summary = await run_source_cycle(source_code, stop=stop)
            interval = summary["interval_seconds"]
            failures = summary["consecutive_failures"]
        except Exception as e:  # DB unreachable etc. — keep the loop alive
            logger.error("polling_cycle_error", source=source_code, error=str(e))
            failures = 1
        delay = interval * random.uniform(0.9, 1.1) - (loop.time() - cycle_started)
        if failures:
            delay = max(delay, compute_backoff(failures))
        await sleep_or_stop(stop, max(delay, 1.0))


async def polling_loop(stop: asyncio.Event | None = None) -> None:
    """Run every source in its own loop until ``stop`` is set."""
    stop = stop or asyncio.Event()
    logger.info("polling_loop_started", sources=list(POLL_SOURCES))
    tasks = [asyncio.create_task(_source_loop(code, stop), name=f"poll:{code}") for code in POLL_SOURCES]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("polling_loop_stopped")
