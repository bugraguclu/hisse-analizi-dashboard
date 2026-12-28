"""Calendar worker — keeps holidays, half days, closures and halts in step with the exchange.

Every ``MARKET_CALENDAR_POLL_SECONDS``: exchange notices from the KAP list (the poller's own
short-lived cache, so usually no extra request), the official tables when due, then the audit.
A changed day waits as a proposal until :func:`confirm_waiting` has had it confirmed.
Results go to ``data_snapshots``; audit rows are added to ``data_quality_checks`` when a
status changes and once an hour, where the data page and the watchdog find them.

By hand (also while the worker runs; it reads the stored state on every round):

    python -m src.workers.calendar_worker --show
    python -m src.workers.calendar_worker --day 2027-03-12=closed   # a decision nobody could read
    python -m src.workers.calendar_worker --day 2027-03-12=clear    # back to the official sources
    python -m src.workers.calendar_worker --ack 1720000             # an unread notice, dealt with
    python -m src.workers.calendar_worker --year 2027               # the record, day by day
    python -m src.workers.calendar_worker --approve table:2027      # a change Nemotron read otherwise
    python -m src.workers.calendar_worker --reject notice:1720000
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Any

import structlog

from src.adapters import kap
from src.core import market_calendar as mc
from src.core.config import settings
from src.core.time import utcnow
from src.db.repositories.platform import QualityCheckRepository
from src.db.session import async_session_factory
from src.services import calendar_verifier as verifier
from src.services import market_calendar_service as service
from src.services.ingestion import source_lock
from src.workers.polling_worker import sleep_or_stop

logger = structlog.get_logger(__name__)

LOCK = "market.calendar"
RECORD_EVERY = timedelta(hours=1)
CONFIRM_EVERY_SECONDS = 3

_recorded: dict[str, str] = {}
_recorded_at: datetime | None = None


async def _record(results: Sequence[dict[str, Any]], now: datetime) -> None:
    """Audit history: every change of a status, and all of them once an hour."""
    global _recorded, _recorded_at
    statuses = {r["check_name"]: r["status"] for r in results}
    hourly = _recorded_at is None or now - _recorded_at >= RECORD_EVERY
    due = [r for r in results if hourly or _recorded.get(r["check_name"]) != r["status"]]
    if not due:
        return
    async with async_session_factory() as session:
        repo = QualityCheckRepository(session)
        for result in due:
            repo.record(result)
        await session.commit()
    for result in due:
        if result["status"] == "fail" and _recorded.get(result["check_name"]) != "fail":
            logger.error("market_calendar_audit_failed", check=result["check_name"], note=result["details"]["note"])
    _recorded = statuses
    if hourly:
        _recorded_at = now


async def run_once(now: datetime | None = None, *, force_official: bool = False) -> dict[str, Any]:
    """One round; see the module docstring."""
    async with source_lock(LOCK) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        current = now or utcnow()
        state = await service.load_state() or service.CalendarState()
        today = kap.istanbul_today(current)
        reached = kap.istanbul_today(state.notices_ok_at) if state.notices_ok_at else today - timedelta(days=30)
        start = max(min(reached, today - timedelta(days=1)), today - timedelta(days=kap.CATCH_UP_MAX_DAYS))
        try:
            items = await kap.fetch_recent_disclosures(start, today)
        except Exception as e:
            state.notices_error = f"{type(e).__name__}: {e}"[:200]
        else:
            await service.apply_notices(state, items, current)

        pulse = await service.load_pulse()
        service.end_open_halts(state, pulse)
        results = service.audit(state, pulse, current)
        if any(r["check_name"] == "calendar.trading" and r["status"] == "fail" for r in results):
            state.table_wanted = True  # shares contradict the calendar: ask the exchange again
        await service.save(state, results, current)
        service.activate(state)  # a halt must not wait for the (slower) official page
        if force_official or service.official_due(state, current):
            await service.refresh_official(state, current)
            results = service.audit(state, pulse, current)
            await service.save(state, results, current)
            service.activate(state)
        await _record(results, current)
        return {"phase": mc.current().phase(current), "checks": {r["check_name"]: r["status"] for r in results}}


@asynccontextmanager
async def _writing() -> AsyncIterator[service.CalendarState]:
    """The stored state, to be changed: waits for a running round, saves and installs the result."""
    for _ in range(60):
        async with source_lock(LOCK) as acquired:
            if acquired:
                state = await service.load_state() or service.CalendarState()
                yield state
                now = utcnow()
                await service.save(state, service.audit(state, await service.load_pulse(), now), now)
                service.activate(state)
                return
        await asyncio.sleep(1)
    raise RuntimeError("takvim kilidi alınamadı; biraz sonra yeniden deneyin")


async def confirm_waiting(now: datetime | None = None) -> int:
    """Ask Nemotron about every change that waits; returns how many were settled.

    The model is asked without the lock: a slow answer must not delay a circuit breaker.
    """
    state = service.active_state()
    due = [p for p in state.proposals if service.proposal_due(p, now or utcnow())] if state else []
    settled = 0
    for asked in due:
        reading: verifier.Reading | None = None
        note = None
        if verifier.enabled():
            try:
                reading = await verifier.read_days(asked.text, year=asked.year, published_at=asked.published_at)
            except verifier.VerifierUnavailable as e:
                note = str(e)
        async with _writing() as fresh:
            proposal = next((p for p in fresh.proposals if p.key == asked.key), None)
            if proposal is None:  # the source changed again, or a person decided meanwhile
                continue
            moment = now or utcnow()
            if not verifier.enabled():
                service.settle(fresh, proposal, "doğrulama kapalı", moment)
                settled += 1
            elif reading is None:
                proposal.tried_at, proposal.note = moment, note
            else:
                settled += service.judge(
                    fresh, proposal, reading.days, reading.model, moment, stand_in=reading.stand_in
                )
    return settled


async def _confirm_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await confirm_waiting()
        except Exception as e:  # the change keeps waiting; the audit reports it
            logger.error("market_calendar_confirm_failed", error=f"{type(e).__name__}: {e}"[:300])
        await sleep_or_stop(stop, CONFIRM_EVERY_SECONDS)


async def _look_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await run_once()
        except Exception as e:  # the last good calendar stays in force
            logger.error("market_calendar_round_failed", error=f"{type(e).__name__}: {e}"[:300])
        await sleep_or_stop(stop, settings.market_calendar_poll_seconds)


async def calendar_loop(stop: asyncio.Event) -> None:
    if not settings.market_calendar_enabled:
        logger.info("market_calendar_disabled")
        await stop.wait()
        return
    await asyncio.gather(_look_loop(stop), _confirm_loop(stop))


# ---------------------------------------------------------------------------
# By hand
# ---------------------------------------------------------------------------


BY_HAND = "elle"


def set_day(state: service.CalendarState, day: date, status: str) -> None:
    if status == "clear":
        state.notice_days.pop(day, None)
        state.verified.pop(day.isoformat(), None)
    elif status in ("open", "half", "closed"):
        state.notice_days[day] = mc.CalendarDay(status, "exchange_decision", "notice")  # type: ignore[arg-type]
        state.verified[day.isoformat()] = {"by": BY_HAND, "at": utcnow().isoformat(), "url": None}
    else:
        raise ValueError("closed, half, open ya da clear bekleniyordu")


async def _change(
    days: Sequence[str] = (), ack: Sequence[str] = (), approve: Sequence[str] = (), reject: Sequence[str] = ()
) -> None:
    async with _writing() as state:
        for item in days:
            day, _, status = item.partition("=")
            set_day(state, date.fromisoformat(day), status)
        state.unread = [n for n in state.unread if n.id not in ack]
        state.seen.extend(ack)  # also for one whose text never opened
        for wanted in (*approve, *reject):
            proposal = next((p for p in state.proposals if p.id == wanted), None)
            if proposal is None:
                raise ValueError(f"bekleyen değişiklik yok: {wanted}")
            if wanted in approve:
                service.settle(state, proposal, BY_HAND, utcnow())
            else:
                state.rejected.append(proposal.key)
                state.proposals.remove(proposal)


def _print_year(year: int) -> int:
    record = service.record_payload(year)
    if record is None:
        print(f"{year} yılı kayıtta yok")
        return 1
    words = {"full": "çalışma günü", "half": "yarım gün", "closed": "KAPALI", "weekend": "hafta sonu"}
    for row in record["days"]:
        extra = " · ".join(str(v) for v in (row["name"], row["confirmed_by"]) if v and row["kind"] in ("half", "closed"))
        print(f"{row['date']}  {words[row['kind']]:<13} {extra}".rstrip())
    confirmed = record["confirmed"]
    print(f"\n{year}: {record['trading_days']} çalışma günü ({record['counts']['half']} yarım), "
          f"{record['counts']['closed']} tatil, doğrulayan: {confirmed['by'] if confirmed else 'henüz yok'}")
    for p in record["waiting"]:
        print(f"BEKLİYOR {p['id']}: {p['changes']} {p['note'] or ''}")
    return 0


async def _main(argv: Sequence[str] | None = None) -> int:
    import argparse
    import json

    from src.adapters.utils import close_http_client
    from src.db.session import dispose_engine

    parser = argparse.ArgumentParser(description="Borsa takvimini göster, bir tur çalıştır ya da elle düzelt.")
    parser.add_argument("--show", action="store_true", help="kayıtlı takvimi yaz, hiçbir şey değiştirme")
    parser.add_argument("--day", action="append", default=[], metavar="YYYY-AA-GG=closed|half|open|clear")
    parser.add_argument("--ack", action="append", default=[], metavar="BİLDİRİM_NO", help="okunamayan bildirimi kapat")
    parser.add_argument("--approve", action="append", default=[], metavar="KİMLİK", help="bekleyen değişikliği kayda al")
    parser.add_argument("--reject", action="append", default=[], metavar="KİMLİK", help="bekleyen değişikliği at")
    parser.add_argument("--year", type=int, metavar="YIL", help="ana kaydı gün gün yaz, hiçbir şey değiştirme")
    args = parser.parse_args(argv)
    try:
        if args.day or args.ack or args.approve or args.reject:
            await _change(args.day, args.ack, args.approve, args.reject)
        elif not args.show and args.year is None:
            print(json.dumps(await run_once(force_official=True), ensure_ascii=False))
            await confirm_waiting()
        await service.reload()
        if args.year is not None:
            return _print_year(args.year)
        print(json.dumps(service.session_payload(), ensure_ascii=False, indent=1))
        return 0
    finally:
        await close_http_client()
        await dispose_engine()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
