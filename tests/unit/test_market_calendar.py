"""Exchange calendar: official tables, exchange notices, session rules, audit and control test.

The fixtures are real: the holiday page and the equity-market PDFs of borsaistanbul.com, and
191 KAP notices of Borsa İstanbul from days with (and without) a halt or a closure.
"""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from src.adapters import bist_calendar as source
from src.core import market_calendar as mc
from src.services import market_calendar_service as service

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "market_calendar"
PAGE = (FIXTURES / "resmi-tatil-gunleri.html").read_text(encoding="utf-8")
PDF_TEXT: dict[str, str] = json.loads((FIXTURES / "pay-piyasasi-tablolari.json").read_text(encoding="utf-8"))
NOTICES: list[dict[str, Any]] = json.loads((FIXTURES / "kap-borsa-bildirimleri.json").read_text(encoding="utf-8"))

_spec = importlib.util.spec_from_file_location(
    "check_market_calendar", Path(__file__).resolve().parents[2] / "scripts" / "check_market_calendar.py"
)
assert _spec is not None and _spec.loader is not None
control = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(control)


def tr(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=mc.ISTANBUL_TZ)


def notices(*ids: int) -> list[dict[str, Any]]:
    found = [n for n in NOTICES if int(n["disclosureIndex"]) in ids]
    assert len(found) == len(ids)
    return found


async def body_of(index: str) -> list[dict[str, Any]]:
    return next(n for n in NOTICES if str(n["disclosureIndex"]) == index).get("blocks") or []


def announcement(index: int, when: str, summary: str) -> dict[str, Any]:
    return {"disclosureIndex": index, "publishDate": when, "kapTitle": "BORSA İSTANBUL A.Ş.",
            "subject": "Borsa İstanbul A.Ş. Duyurusu", "summary": summary, "relatedStocks": None}


def text_body(text: str) -> Any:
    async def read(index: str) -> list[dict[str, Any]]:
        return [{"text": text}]

    return read


def confirm(state: service.CalendarState, now: datetime) -> list[tuple[str, str, str]]:
    """The second reader agrees with everything that waits."""
    changes = [c for p in list(state.proposals) for c in service.settle(state, p, "nemotron", now)]
    return [(c["date"], c["from"], c["to"]) for c in changes]


def weekdays(days: Any) -> dict[date, str]:
    return {day: entry.status for day, entry in days.items() if day.weekday() < 5}


# ---------------------------------------------------------------------------
# Official tables
# ---------------------------------------------------------------------------


def test_page_and_pdfs_agree_with_each_other_and_with_the_bundled_copy():
    page = source.parse_holiday_page(PAGE)
    assert page.errors == {} and set(range(2016, 2027)) <= set(page.tables)
    assert 2027 not in page.tables and 2027 in page.pdf_links
    for text_year, text in PDF_TEXT.items():
        year = int(text_year)
        table = source.parse_equity_table(text, year)
        assert year == 2027 or weekdays(table) == weekdays(page.tables[year])
        bundled = {d: e for d, e in mc.seed().days.items() if d.year == year and e.source == "table"}
        assert weekdays(table) == weekdays(bundled)


def test_a_damaged_table_is_refused_instead_of_read_halfway():
    with pytest.raises(source.CalendarFormatError):
        source.parse_equity_table(PDF_TEXT["2027"].replace("29 Ekim 2027", "29 Eki 2027"), 2027)
    page = source.parse_holiday_page(PAGE.replace("Kapalı", "Kapal", 1))
    assert 2026 not in page.tables and 2026 in page.errors
    with pytest.raises(source.CalendarFormatError):
        source.parse_holiday_page("<html><body>Bakım çalışması</body></html>")


# ---------------------------------------------------------------------------
# Session rules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("moment, phase", [
    ("2026-10-27T12:00", "open"), ("2026-10-28T09:30", "preOpen"), ("2026-10-28T12:29", "open"),
    ("2026-10-28T12:30", "afterClose"), ("2026-10-29T12:00", "holiday"), ("2026-10-31T12:00", "weekend"),
    ("2023-02-09T12:00", "closure"), ("2027-01-01T12:00", "holiday"), ("2027-01-04T18:00", "afterClose"),
])
def test_phase_of_a_moment(moment, phase):
    assert mc.seed().phase(tr(moment)) == phase


def test_neighbouring_sessions_skip_long_holidays():
    calendar = mc.seed()
    assert calendar.next_trading_day(date(2027, 3, 8)) == date(2027, 3, 12)
    assert calendar.previous_trading_day(date(2027, 3, 12)) == date(2027, 3, 8)
    assert calendar.next_open(tr("2027-05-14T19:00")) == tr("2027-05-20T10:00")
    assert calendar.next_open(tr("2026-12-31T19:00")) == tr("2027-01-04T10:00")


def test_the_rest_of_the_back_end_follows_the_calendar():
    from src.adapters import price
    from src.services import alert_service, quality_service
    from src.services import market_service as ms
    from src.workers import market_worker as mw

    half, closed = tr("2026-10-28T13:05"), tr("2026-10-29T12:00")
    assert price.is_session_final(half.date(), half) and not price.is_session_final(half.date(), tr("2026-10-28T12:59"))
    assert datetime.fromtimestamp(price.session_close_epoch(half.date()), mc.ISTANBUL_TZ) == tr("2026-10-28T12:40")
    assert ms.in_quote_window(tr("2026-10-28T12:50")) and not ms.in_quote_window(half)
    assert not ms.in_quote_window(closed) and ms.expected_session_date(closed) == half.date()
    assert ms.last_final_moment(closed) == tr("2026-10-28T13:00")
    assert alert_service.evaluation_window(closed) is None
    assert quality_service._expected_trading_day(tr("2026-10-30T09:00")) == half.date()
    # A daily job done after Wednesday's half session is not due again on the holiday.
    assert not mw.daily_job_due(tr("2026-10-29T21:00"), tr("2026-10-28T18:45"), "18:40", "18:40")
    assert mw.next_quote_run(closed, half.date()) == (tr("2026-10-30T09:55") - closed).total_seconds()
    # Bulletins of the TCMB: a closure decided by the exchange alone is a working day for banks.
    mc.install(mc.seed().with_days({date(2026, 12, 16): mc.CalendarDay("closed", "exchange_decision", "notice")}))
    assert quality_service._last_tcmb_working_day(tr("2026-12-16T17:00")) == date(2026, 12, 16)
    assert not ms.is_trading_day(date(2026, 12, 16))


def test_closed_weekdays_are_probed_for_trades():
    from src.workers import market_worker as mw

    assert mw.probe_due_in(tr("2026-10-29T12:00"), None) == 0
    assert mw.probe_due_in(tr("2026-10-29T12:00"), tr("2026-10-29T11:55")) == 300
    assert mw.probe_due_in(tr("2026-10-28T14:00"), None) == 0  # afternoon of a half day
    for quiet in ("2026-10-28T11:00", "2026-10-27T12:00", "2026-10-27T18:29", "2026-10-31T12:00", "2026-10-29T20:00"):
        assert mw.probe_due_in(tr(quiet), None) is None, quiet


# ---------------------------------------------------------------------------
# Exchange notices: the real days
# ---------------------------------------------------------------------------


async def test_circuit_breaker_shows_from_its_notice_until_the_published_end():
    state = service.CalendarState()
    await service.apply_notices(state, notices(1664072), tr("2026-09-16T16:06"), body_of)
    calendar = state.calendar()
    halt = state.halts[0]
    assert (halt.kind, halt.starts_at, halt.ends_at) == (
        "circuit_breaker", tr("2026-09-16T16:04:33"), tr("2026-09-16T16:24:32"))
    assert calendar.phase(tr("2026-09-16T16:10")) == "halted"
    assert calendar.next_open(tr("2026-09-16T16:10")) == halt.ends_at
    assert calendar.phase(tr("2026-09-16T16:25")) == "open"


async def test_follow_up_notice_brings_the_end_of_an_older_style_breaker():
    state = service.CalendarState()
    await service.apply_notices(state, notices(984274), tr("2021-12-17T15:00"), body_of)
    assert len(state.halts) == 1 and state.halts[0].ends_at is None
    await service.apply_notices(state, notices(984274, 984278), tr("2021-12-17T15:10"), body_of)
    assert len(state.halts) == 1 and state.halts[0].ends_at is not None


async def test_earthquake_closure_of_february_2023():
    state = service.CalendarState()
    day = [n for n in NOTICES if str(n["publishDate"]).startswith("08.02.2023")]
    await service.apply_notices(state, day, tr("2023-02-08T19:00"), body_of)
    closed = [date(2023, 2, d) for d in (8, 9, 10, 13, 14)]
    assert all(state.calendar().day(d).status == "closed" for d in closed)
    assert state.calendar().next_trading_day(date(2023, 2, 8)) == date(2023, 2, 15)
    assert state.unread == []
    assert state.proposals == []  # the bundled copy already holds that closure


async def test_ordinary_days_change_nothing():
    quiet = [n for n in NOTICES if str(n["publishDate"])[:10] in ("16.09.2026", "22.12.2026", "21.05.2026")
             and int(n["disclosureIndex"]) not in (1610000, 1664072)]
    state = service.CalendarState(table_wanted=False)
    await service.apply_notices(state, quiet, tr("2026-12-22T20:00"), body_of)
    assert state.proposals == []
    assert state.halts == [] and state.notice_days == {} and state.unread == []


async def test_a_holiday_declared_late_waits_for_the_second_reader_then_closes_the_day():
    state = service.CalendarState(table_wanted=False)
    item = announcement(1800001, "10.03.2027 18:30:00", "Resmi Tatil Hakkında")
    await service.apply_notices(
        state, [item], tr("2027-03-10T18:31"),
        text_body("12 Mart 2027 Cuma günü idari izin nedeniyle Borsamız Pay Piyasasında seans yapılmayacaktır."),
    )
    # Found, but the record is untouched and the site does not call the notice processed.
    assert state.calendar().is_trading_day(date(2027, 3, 12))
    assert site(state, tr("2027-03-10T18:31"))["seen_notices"] == []
    assert confirm(state, tr("2027-03-10T18:32")) == [("2027-03-12", "open", "closed")]
    assert state.verified["2027-03-12"]["by"] == "nemotron" == state.changes[-1]["confirmed_by"]
    assert site(state, tr("2027-03-10T18:32"))["seen_notices"] == ["1800001"]
    assert state.calendar().next_trading_day(date(2027, 3, 8)) == date(2027, 3, 15)
    assert state.table_wanted  # the official table is read again at once
    # The same notice in the next round is not a second change.
    await service.apply_notices(state, [item], tr("2027-03-10T18:32"), body_of)
    assert state.proposals == []


async def test_unreadable_text_does_not_delay_a_breaker_and_is_tried_again():
    async def broken(index: str) -> Any:
        raise TimeoutError

    state = service.CalendarState()
    old = tr("2026-09-16T15:00")
    state.notices_ok_at = old
    await service.apply_notices(state, notices(1664072), tr("2026-09-16T16:06"), broken)
    assert state.calendar().phase(tr("2026-09-16T16:06")) == "halted"
    assert state.seen == [] and state.notices_error and state.notices_ok_at == old
    await service.apply_notices(state, notices(1664072), tr("2026-09-16T16:07"), body_of)
    assert len(state.halts) == 1 and state.halts[0].ends_at == tr("2026-09-16T16:24:32")
    assert state.seen == ["1664072"] and state.notices_error is None


def test_open_ended_halt_ends_when_shares_trade_again():
    state = service.CalendarState(halts=[mc.Halt("1", "suspension", tr("2026-12-16T11:00"))])
    service.end_open_halts(state, service.Pulse(tr("2026-12-16T11:12"), tr("2026-12-16T11:12")))
    assert state.halts[0].ends_at is None  # delayed feed: those trades are from before the halt
    service.end_open_halts(state, service.Pulse(tr("2026-12-16T12:20"), tr("2026-12-16T12:20")))
    assert state.halts[0].ends_at == tr("2026-12-16T12:05")


# ---------------------------------------------------------------------------
# Official page, refreshed
# ---------------------------------------------------------------------------


def official(monkeypatch: pytest.MonkeyPatch, html: str, pdf_text: dict[int, str] | None = None) -> None:
    texts = {int(y): t for y, t in PDF_TEXT.items()} | (pdf_text or {})

    async def page() -> source.HolidayPage:
        return source.parse_holiday_page(html)

    async def pdf(url: str, year: int) -> source.EquityTable:
        return source.EquityTable(source.parse_equity_table(texts[year], year, url), texts[year], url)

    monkeypatch.setattr(source, "fetch_holiday_page", page)
    monkeypatch.setattr(source, "fetch_equity_table", pdf)


async def test_official_refresh_covers_both_years_and_a_change_wins_over_the_stale_document(monkeypatch):
    now = tr("2026-10-20T12:00")
    state = service.CalendarState()
    official(monkeypatch, PAGE)
    await service.refresh_official(state, now)
    # Nothing differs from the bundled copy, but nobody has confirmed the coming tables yet.
    assert [p.id for p in state.proposals] == ["table:2026", "table:2027"] and confirm(state, now) == []
    assert set(state.tables) >= {2026, 2027} and state.conflicts == [] and not state.table_wanted

    # The page now closes 28 October all day; the PDF still says half day.
    row = PAGE.index("28 Ekim 2026")
    cell = PAGE.index("Saat 13:00", row)
    end = PAGE.index("<", cell)
    official(monkeypatch, PAGE[:cell] + "Kapalı" + PAGE[end:])
    await service.refresh_official(state, now + timedelta(hours=1))
    assert state.calendar().is_half_day(date(2026, 10, 28))  # not before it is confirmed
    assert confirm(state, now + timedelta(hours=1)) == [("2026-10-28", "half", "closed")]
    assert not state.calendar().is_trading_day(date(2026, 10, 28))
    assert "2026-10-28" in state.conflicts[0]
    # The document that stayed behind does not win the day back on the next looks.
    for hours in (2, 3):
        await service.refresh_official(state, now + timedelta(hours=hours))
        assert state.proposals == [] and not state.calendar().is_trading_day(date(2026, 10, 28))
    # The exchange takes it back: that is a change like any other.
    official(monkeypatch, PAGE)
    await service.refresh_official(state, now + timedelta(hours=4))
    assert confirm(state, now + timedelta(hours=4)) == [("2026-10-28", "closed", "half")]


async def test_failed_refresh_keeps_the_last_calendar(monkeypatch):
    now = tr("2026-10-20T12:00")
    state = service.CalendarState()
    official(monkeypatch, PAGE)
    await service.refresh_official(state, now)
    before = state.calendar()

    async def down() -> source.HolidayPage:
        raise source.CalendarSourceError("kapalı")

    monkeypatch.setattr(source, "fetch_holiday_page", down)
    await service.refresh_official(state, now + timedelta(hours=1))
    assert state.calendar() == before and state.official_error == "kapalı" and state.official_ok_at == now
    assert not service.official_due(state, now + timedelta(minutes=65))
    assert service.official_due(state, now + timedelta(minutes=71))


def test_state_survives_storage():
    state = service.CalendarState(
        tables={2026: {date(2026, 10, 29): mc.CalendarDay("closed", "republic")}},
        notice_days={date(2026, 12, 16): mc.CalendarDay("closed", "exchange_decision", "notice", "https://x")},
        halts=[mc.Halt("1", "suspension", tr("2026-12-16T11:00"), None, "https://x")],
        seen=["1"], unread=[service.UnreadNotice("2", "https://y", "özet", tr("2026-12-16T11:00"))],
        conflicts=["c"], rejected=["k"], verified={"2026": {"by": "m"}}, readings={"2026": {"chosen": "pdf"}},
        proposals=[service.Proposal("notice:3", {date(2026, 12, 17): mc.CalendarDay("half", "exchange_decision", "notice")},
                                    "metin", "https://z", tr("2026-12-16T11:00"), tr("2026-12-16T10:59"), None, True, "n")],
        official_ok_at=tr("2026-12-16T11:00"),
    )
    raw = json.loads(json.dumps(state.to_json()))
    assert service.CalendarState.from_json(raw) == state


# ---------------------------------------------------------------------------
# The control test
# ---------------------------------------------------------------------------

NOW = tr("2026-12-16T14:00")  # an ordinary Wednesday


def healthy(now: datetime = NOW) -> service.CalendarState:
    return service.CalendarState(table_wanted=False, official_ok_at=now, notices_ok_at=now)


def failing(state: service.CalendarState, now: datetime = NOW, traded: datetime | None = None) -> dict[str, str]:
    pulse = service.Pulse(now, traded or now)
    return {r["check_name"]: r["status"] for r in service.audit(state, pulse, now) if r["status"] != "pass"}


def test_audit_passes_on_an_ordinary_day():
    assert failing(healthy()) == {}


def test_audit_sees_an_unannounced_closure():
    assert failing(healthy(), traded=NOW - timedelta(minutes=10)) == {}
    assert failing(healthy(), traded=NOW - timedelta(minutes=25)) == {"calendar.trading": "fail"}
    # Not in the first minutes: the feed is 15 minutes late.
    early = tr("2026-12-16T10:25")
    assert failing(healthy(early), early, traded=early - timedelta(hours=16)) == {}


def test_audit_sees_trades_on_a_day_the_site_calls_closed():
    state = healthy()
    state.notice_days[NOW.date()] = mc.CalendarDay("closed", "exchange_decision", "notice")
    assert failing(state) == {"calendar.trading": "fail"}
    assert failing(state, traded=NOW - timedelta(days=1)) == {}
    # Closed at 13:50 (as on 8 February 2023): the morning's trades are no contradiction.
    state.changes = [{"at": (NOW - timedelta(minutes=10)).isoformat(), "date": "2026-12-16", "to": "closed"}]
    assert failing(state) == {}


def test_audit_sees_silent_sources_and_open_questions():
    state = healthy()
    state.notices_ok_at = NOW - timedelta(hours=1)
    state.official_ok_at = NOW - timedelta(hours=30)
    state.unread = [service.UnreadNotice("9", "https://x", "Piyasalar", NOW)]
    state.conflicts = ["2026: sayfa ile PDF farklı"]
    assert failing(state) == {
        "calendar.official_table": "fail", "calendar.notices": "fail",
        "calendar.unread_notice": "fail", "calendar.sources": "warn",
    }


def test_audit_asks_for_the_next_year_before_it_starts(monkeypatch):
    monkeypatch.setattr(mc, "seed", lambda: replace(mc.MarketCalendar(), years=frozenset({2026})))
    for day, status in (("2026-12-10", None), ("2026-12-21", "warn"), ("2026-12-29", "fail")):
        now = tr(f"{day}T14:00")
        assert failing(healthy(now), now).get("calendar.coverage") == status


def site(state: service.CalendarState, now: datetime) -> dict[str, Any]:
    """What ``/api/market/session`` would answer."""
    service.activate(state)
    try:
        return json.loads(json.dumps(service.session_payload(now)))
    finally:
        service.activate(None)


async def test_control_test_catches_an_official_change_that_did_not_reach_the_site(monkeypatch):
    now = tr("2026-10-20T12:00")
    state = service.CalendarState()
    official(monkeypatch, PAGE)
    await service.refresh_official(state, now)
    assert control.compare_days(control.official_days(PAGE), site(state, now), now.date()) == []

    # The exchange now also closes 28 October all day, and nobody told the site.
    cell = PAGE.index("Saat 13:00", PAGE.index("28 Ekim 2026"))
    changed = PAGE[:cell] + "Kapalı" + PAGE[PAGE.index("<", cell):]
    assert control.compare_days(control.official_days(changed), site(state, now), now.date()) == [
        "28.10.2026: Borsa İstanbul'da kapalı, sitede yarım gün"
    ]
    # ... and the other way round: the site shows a holiday the exchange does not have.
    state.tables[2026][date(2026, 11, 3)] = mc.CalendarDay("closed")
    assert control.compare_days(control.official_days(PAGE), site(state, now), now.date()) == [
        "03.11.2026: Borsa İstanbul'da açık, sitede kapalı"
    ]
    # 2027 is only a PDF so far: the days fixed by law are checked all the same.
    del state.tables[2026][date(2026, 11, 3)], state.tables[2027][date(2027, 4, 23)]
    assert control.compare_days(control.official_days(PAGE), site(state, now), now.date()) == [
        "23.04.2027: her yıl resmî tatil, sitede açık"
    ]


async def test_control_test_catches_a_notice_the_site_has_not_processed():
    now = tr("2026-09-16T16:15")
    state = service.CalendarState()
    rows = notices(1664072)
    missing = control.compare_notices(rows, site(state, now), now)
    assert len(missing) == 1 and "1664072" in missing[0]
    # Right after publication the application still has time.
    assert control.compare_notices(rows, site(state, now), tr("2026-09-16T16:06")) == []
    await service.apply_notices(state, rows, now, body_of)
    assert control.compare_notices(rows, site(state, now), now) == []
    # Processed, yet the halt itself is not shown.
    state.halts = []
    assert "görünmüyor" in control.compare_notices(rows, site(state, now), now)[0]


async def test_control_test_raises_no_false_alarm_on_any_real_notice():
    state = service.CalendarState()
    for day in sorted({str(n["publishDate"])[:10] for n in NOTICES}, key=lambda d: d[6:] + d[3:5] + d[:2]):
        rows = [n for n in NOTICES if str(n["publishDate"]).startswith(day)]
        now = datetime.strptime(day + " 23:30", "%d.%m.%Y %H:%M").replace(tzinfo=mc.ISTANBUL_TZ)
        await service.apply_notices(state, rows, now, body_of)
        assert control.compare_notices(rows, site(state, now), now) == [], day


# ---------------------------------------------------------------------------
# Trading pulse, endpoint
# ---------------------------------------------------------------------------


def test_trading_share_needs_enough_symbols():
    before = {f"S{i}": 100.0 for i in range(100)}
    assert service.trading_share(before, {**before, **{f"S{i}": 101.0 for i in range(30)}}) == 0.3
    assert service.trading_share(before, dict(before)) == 0
    assert service.trading_share({"A": 1.0}, {"A": 2.0}) == 0


async def test_session_endpoint_describes_a_halt(monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from src.api.app import app

    state = service.CalendarState(halts=[
        mc.Halt("7", "circuit_breaker", tr("2026-12-16T13:50"), tr("2026-12-16T14:10"), "https://kap/7")])
    monkeypatch.setattr(service, "utcnow", lambda: NOW)
    service.activate(state)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            body = (await client.get("/market/session")).json()
    finally:
        service.activate(None)
    assert (body["phase"], body["is_open"], body["halt"]["id"]) == ("halted", False, "7")
    assert body["next_open_at"] == "2026-12-16T14:10:00+03:00"
    assert any(day["date"] == "2027-01-01" and day["name"] == "new_year" for day in body["days"])


def test_session_says_when_nobody_trades(monkeypatch):
    service.activate(healthy())
    monkeypatch.setattr(service, "_pulse", service.Pulse(NOW, NOW - timedelta(minutes=30)))
    payload = service.session_payload(NOW)
    service.activate(None)
    assert payload["phase"] == "open" and payload["no_trades"] and not payload["is_open"]


def test_assistant_knows_the_session():
    from src.services.assistant.engine import _session_note

    assert "resmî tatil, kapalı (Yeni Yıl Tatili)" in _session_note(tr("2027-01-01T12:00"))
    assert "2027-01-04 10:00" in _session_note(tr("2027-01-01T12:00"))
    assert _session_note(NOW) == "Borsa İstanbul: seans açık."
