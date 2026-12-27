"""Calendar worker against a real schema: notice in, stored calendar out, every process follows."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from src.adapters import bist_calendar as source
from src.adapters import kap
from src.core import market_calendar as mc
from src.db.models import DataQualityCheck
from src.services import calendar_verifier as verifier
from src.services import market_calendar_service as service
from src.services import quality_service
from src.workers import calendar_worker as worker
from tests.unit.test_market_calendar import PAGE, announcement, body_of, notices, official, text_body, tr


@pytest.fixture
def world(pg_factory, monkeypatch):
    """The worker on a fresh database; ``kap_rows`` is what KAP lists."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def free_lock(name: str):
        yield True

    rows: list[dict[str, Any]] = []

    async def listing(start: date, end: date) -> list[dict[str, Any]]:
        return rows

    monkeypatch.setattr(worker, "source_lock", free_lock)
    monkeypatch.setattr(worker, "async_session_factory", pg_factory)
    monkeypatch.setattr(service, "async_session_factory", pg_factory)
    monkeypatch.setattr(worker, "_recorded", {})
    monkeypatch.setattr(worker, "_recorded_at", None)
    monkeypatch.setattr(kap, "fetch_recent_disclosures", listing)
    monkeypatch.setattr(service, "_read_body", body_of)
    monkeypatch.setattr(service.apply_notices, "__defaults__", (body_of,))
    official(monkeypatch, PAGE)
    yield rows
    service.activate(None)
    monkeypatch.undo()


async def test_a_breaker_reaches_other_processes_through_the_database(world):
    now = tr("2026-09-16T16:05")
    await worker.run_once(now)
    assert mc.current().phase(now) == "open"
    world.extend(notices(1664072))
    result = await worker.run_once(now + timedelta(seconds=20))
    assert result["phase"] == "halted"

    service.activate(None)  # another process: only the database is shared
    assert await service.reload()
    payload = service.session_payload(now + timedelta(seconds=40))
    assert payload["phase"] == "halted" and payload["seen_notices"] == ["1664072"]
    assert payload["next_open_at"] == "2026-09-16T16:24:32+03:00"
    assert service.session_payload(tr("2026-09-16T16:25"))["phase"] == "open"


async def test_outage_keeps_the_calendar_and_the_audit_reports_it(world, monkeypatch, pg_factory):
    now = tr("2026-12-16T11:00")
    await worker.run_once(now)

    async def down(*args: Any) -> Any:
        raise source.CalendarSourceError("yanıt yok")

    monkeypatch.setattr(kap, "fetch_recent_disclosures", down)
    monkeypatch.setattr(source, "fetch_holiday_page", down)
    later = now + timedelta(hours=28)
    result = await worker.run_once(later)
    assert result["checks"]["calendar.notices"] == result["checks"]["calendar.official_table"] == "fail"
    assert not mc.current().is_trading_day(date(2027, 1, 1))
    async with pg_factory() as session:
        rows = (await session.execute(select(DataQualityCheck).where(DataQualityCheck.status == "fail"))).scalars().all()
        assert {"calendar.notices", "calendar.official_table"} <= {r.check_name for r in rows}


async def test_audit_history_holds_changes_not_every_round(world, pg_factory):
    now = tr("2026-12-16T11:00")
    for seconds in range(0, 100, 20):
        await worker.run_once(now + timedelta(seconds=seconds))
    async with pg_factory() as session:
        assert len((await session.execute(select(DataQualityCheck))).scalars().all()) == 7


async def test_the_daily_quality_run_includes_the_calendar(world, pg_factory, monkeypatch):
    async with pg_factory() as session:
        assert (await quality_service._check_calendar(session))[0]["status"] == "fail"  # never ran
    now = datetime.now(mc.ISTANBUL_TZ)
    await worker.run_once(now)
    async with pg_factory() as session:
        results = await quality_service.run_quality_checks(session, names=["calendar"])
    assert results[0]["status"] == "pass" and len(results) == 8


async def test_changes_by_hand(world):
    now = tr("2026-12-16T11:00")
    await worker.run_once(now)
    world.append(announcement(1800002, "16.12.2026 11:05:00", "Piyasalar Hakkında Duyuru"))
    await worker._change(["2026-12-18=closed"], ["1800002"])
    state = await service.load_state()
    assert state is not None and not state.calendar().is_trading_day(date(2026, 12, 18))
    assert "1800002" in state.seen
    await worker._change(["2026-12-18=clear"], [])
    state = await service.load_state()
    assert state is not None and state.calendar().is_trading_day(date(2026, 12, 18))
    with pytest.raises(ValueError):
        await worker._change(["2026-12-18=tatil"], [])


async def test_pulse_is_stored_when_volumes_grow(world, monkeypatch):
    monkeypatch.setattr(service, "_volumes", {})
    monkeypatch.setattr(service, "_volumes_at", None)
    now = tr("2026-12-16T11:00")
    volumes: dict[str, float | None] = {f"S{i}": 100.0 for i in range(100)}
    assert not await service.note_quotes(volumes, now)
    assert await service.note_quotes({s: 105.0 for s in volumes}, now + timedelta(minutes=1))
    assert not await service.note_quotes({s: 105.0 for s in volumes}, now + timedelta(minutes=2))
    pulse = await service.load_pulse()
    assert pulse.last_trade_at == now + timedelta(minutes=1) and pulse.checked_at == now + timedelta(minutes=2)


# ---------------------------------------------------------------------------
# The second reader: found → confirmed → recorded
# ---------------------------------------------------------------------------

CLOSED_FRIDAY = {date(2026, 12, 18): "closed"}


@pytest.fixture
def reader(world, monkeypatch):
    """Stands in for Nemotron: ``answer`` is what it reads, an exception that it is silent."""

    class Reader:
        answer: Any = CLOSED_FRIDAY
        stand_in = False
        asked: list[str] = []

        async def __call__(self, text: str, *, year: int | None = None, published_at: Any = None) -> verifier.Reading:
            self.asked = [*self.asked, text]
            if year is not None:  # the yearly tables are read correctly throughout
                state = service.active_state()
                proposal = next(p for p in state.proposals if p.year == year)
                return verifier.Reading({d: e.status for d, e in proposal.days.items()}, "nemotron")
            if isinstance(self.answer, Exception):
                raise self.answer
            return verifier.Reading(self.answer, "nemotron", self.stand_in)

    fake = Reader()
    monkeypatch.setattr(verifier, "read_days", fake)
    monkeypatch.setattr(service.apply_notices, "__defaults__", (
        text_body("18 Aralık 2026 Cuma günü Borsamız Pay Piyasasında seans yapılmayacaktır."),))
    return fake


NOW = tr("2026-12-16T18:30")
FRIDAY = date(2026, 12, 18)


async def found(world) -> None:
    await worker.run_once(NOW)
    await worker.confirm_waiting(NOW)  # the tables of this and the next year
    world.append(announcement(1800003, "16.12.2026 18:30:30", "Pay Piyasası Hakkında"))
    await worker.run_once(NOW + timedelta(minutes=1))
    assert mc.current().is_trading_day(FRIDAY)


def confirmation(minutes: int) -> dict[str, Any]:
    state = service.active_state()
    results = service.audit(state, service.Pulse(), NOW + timedelta(minutes=minutes))
    return next(r for r in results if r["check_name"] == "calendar.confirmation")


async def test_a_confirmed_change_enters_the_record_with_its_history(world, reader):
    await found(world)
    assert await worker.confirm_waiting(NOW + timedelta(minutes=1)) == 1
    assert "18 aralık 2026" in reader.asked[-1]
    service.activate(None)
    assert await service.reload()  # what every other process sees
    record = service.record_payload(2026)
    assert record is not None and record["waiting"] == []
    friday = next(d for d in record["days"] if d["date"] == "2026-12-18")
    assert (friday["kind"], friday["trading"], friday["confirmed_by"]) == ("closed", False, "nemotron")
    assert [(c["date"], c["from"], c["to"], c["confirmed_by"]) for c in record["changes"]] == [
        ("2026-12-18", "open", "closed", "nemotron")]
    assert await worker.confirm_waiting(NOW + timedelta(minutes=2)) == 0 and len(reader.asked) == 3


async def test_a_change_the_model_reads_otherwise_stays_out_and_is_reported(world, reader):
    reader.answer = {date(2026, 12, 25): "closed"}
    await found(world)
    assert await worker.confirm_waiting(NOW + timedelta(minutes=1)) == 0
    assert mc.current().is_trading_day(FRIDAY) and mc.current().is_trading_day(date(2026, 12, 25))
    result = confirmation(2)
    assert result["status"] == "fail" and "notice:1800003" in result["details"]["note"]
    assert "18.12.2026: okunan kapalı, Nemotron açık" in result["details"]["note"]
    # Asked again an hour later, not every few seconds.
    asked = len(reader.asked)
    await worker.confirm_waiting(NOW + timedelta(minutes=30))
    assert len(reader.asked) == asked
    # A person decides.
    await worker._change(approve=["notice:1800003"])
    assert not mc.current().is_trading_day(FRIDAY) and confirmation(3)["status"] == "pass"


async def test_a_silent_model_keeps_the_change_waiting_and_it_is_asked_again(world, reader):
    reader.answer = verifier.VerifierUnavailable("yanıt yok")
    await found(world)
    assert await worker.confirm_waiting(NOW + timedelta(minutes=1)) == 0
    assert confirmation(5)["status"] == "pass"
    assert confirmation(15)["status"] == "fail" and mc.current().is_trading_day(FRIDAY)
    # The smaller stand-in model may confirm; when it differs, nothing is concluded.
    reader.answer, reader.stand_in = {}, True
    assert await worker.confirm_waiting(NOW + timedelta(minutes=3)) == 0
    assert not service.active_state().proposals[0].disputed
    reader.answer, reader.stand_in = CLOSED_FRIDAY, False
    assert await worker.confirm_waiting(NOW + timedelta(minutes=5)) == 1
    assert not mc.current().is_trading_day(FRIDAY)


async def test_a_rejected_change_does_not_come_back(world, reader, monkeypatch):
    await worker.run_once(NOW)
    await worker.confirm_waiting(NOW)
    cell = PAGE.index("Saat 13:00", PAGE.index("28 Ekim 2026"))
    official(monkeypatch, PAGE[:cell] + "Kapalı" + PAGE[PAGE.index("<", cell):])
    await worker.run_once(NOW, force_official=True)
    assert [p.id for p in service.active_state().proposals] == ["table:2026"]
    await worker._change(reject=["table:2026"])
    await worker.run_once(NOW + timedelta(hours=2), force_official=True)
    assert service.active_state().proposals == [] and mc.current().is_half_day(date(2026, 10, 28))
    with pytest.raises(ValueError):
        await worker._change(approve=["table:2026"])


async def test_without_a_second_reader_changes_are_recorded_directly(world, reader, monkeypatch):
    monkeypatch.setattr(verifier.settings, "market_calendar_verify_model", "")
    await found(world)
    assert await worker.confirm_waiting(NOW + timedelta(minutes=1)) == 1
    assert not mc.current().is_trading_day(FRIDAY) and reader.asked == []
