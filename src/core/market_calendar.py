"""Borsa İstanbul equity-market calendar: holidays, half days, sudden closures and halts.

Pure data and rules, no I/O. Every session question of the back end ("is today a trading
day?", "when does today's bar become final?", "which day should the latest bar carry?")
goes through the installed :class:`MarketCalendar`, so one changed day reaches all of them.

* ``src/adapters/bist_calendar.py`` reads the official sources,
* ``src/services/market_calendar_service.py`` keeps the calendar current and audits it,
* :func:`install` makes a calendar the active one of this process,
* until then (and without a database) the bundled copy of the official tables applies
  (``market_calendar_seed.json``).

Session hours (borsaistanbul.com, "Pay Piyasası İşlem Saatleri"): full day 10:00-18:00 with
the closing auction until 18:10; half day 10:00-12:30 and 12:40. ``final`` adds the ~15-minute
delay of the price feed: from then on the day's bar no longer changes.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

ISTANBUL_TZ = ZoneInfo("Europe/Istanbul")

DayStatus = Literal["open", "half", "closed"]
#: ``table`` = the yearly official holiday table; ``notice`` = an exchange notice on KAP.
DaySource = Literal["table", "notice"]
HaltKind = Literal["circuit_breaker", "suspension"]
Phase = Literal["weekend", "holiday", "closure", "preOpen", "open", "halted", "afterClose"]

#: Names of the closed days, as keys: the web app translates them.
HOLIDAY_NAMES: dict[str, str] = {
    "new_year": "Yeni Yıl Tatili",
    "sovereignty": "Ulusal Egemenlik ve Çocuk Bayramı",
    "labour": "Emek ve Dayanışma Günü",
    "youth": "Atatürk'ü Anma, Gençlik ve Spor Bayramı",
    "democracy": "Demokrasi ve Milli Birlik Günü",
    "victory": "Zafer Bayramı",
    "republic": "Cumhuriyet Bayramı",
    "ramadan": "Ramazan Bayramı",
    "sacrifice": "Kurban Bayramı",
    "exchange_decision": "Borsa İstanbul kararı",
    "official": "Resmî tatil",
}


@dataclass(frozen=True, slots=True)
class SessionHours:
    open: time
    close: time  # end of continuous trading
    end: time  # end of the closing auction and the trades at the closing price
    final: time  # the delayed feed has delivered the closing price


FULL_DAY = SessionHours(time(10, 0), time(18, 0), time(18, 10), time(18, 30))
HALF_DAY = SessionHours(time(10, 0), time(12, 30), time(12, 40), time(13, 0))

#: A circuit breaker whose end has not been published yet (rules since 2020: 20 or 30 minutes).
UNKNOWN_BREAKER_LIMIT = timedelta(minutes=45)


@dataclass(frozen=True, slots=True)
class CalendarDay:
    status: DayStatus
    name: str = "official"
    source: DaySource = "table"
    url: str | None = None

    def to_json(self, day: date) -> dict[str, Any]:
        return {"date": day.isoformat(), "status": self.status, "name": self.name, "source": self.source, "url": self.url}


@dataclass(frozen=True, slots=True)
class Halt:
    """Trading in all shares is stopped from ``starts_at`` until ``ends_at`` (``None``: not announced)."""

    id: str
    kind: HaltKind
    starts_at: datetime
    ends_at: datetime | None = None
    url: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "starts_at": self.starts_at.isoformat(),
            "ends_at": self.ends_at.isoformat() if self.ends_at else None,
            "url": self.url,
        }

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> Halt:
        ends = raw.get("ends_at")
        return cls(
            id=str(raw["id"]),
            kind="circuit_breaker" if raw.get("kind") == "circuit_breaker" else "suspension",
            starts_at=datetime.fromisoformat(str(raw["starts_at"])),
            ends_at=datetime.fromisoformat(str(ends)) if ends else None,
            url=raw.get("url"),
        )


@dataclass(frozen=True)
class MarketCalendar:
    """Only days that differ from an ordinary weekday are listed in ``days``."""

    days: Mapping[date, CalendarDay] = field(default_factory=dict)
    halts: tuple[Halt, ...] = ()
    #: Years whose official table has been read; other years know only weekends.
    years: frozenset[int] = frozenset()

    # -- days ---------------------------------------------------------------

    def day(self, day: date) -> CalendarDay | None:
        return self.days.get(day)

    def is_trading_day(self, day: date) -> bool:
        entry = self.days.get(day)
        return day.weekday() < 5 and (entry is None or entry.status != "closed")

    def is_half_day(self, day: date) -> bool:
        entry = self.days.get(day)
        return day.weekday() < 5 and entry is not None and entry.status == "half"

    def hours(self, day: date) -> SessionHours:
        return HALF_DAY if self.is_half_day(day) else FULL_DAY

    def previous_trading_day(self, day: date) -> date:
        """Last trading day strictly before ``day``."""
        for _ in range(60):
            day -= timedelta(days=1)
            if self.is_trading_day(day):
                return day
        raise ValueError(f"no trading day in the 60 days before {day + timedelta(days=60)}")

    def next_trading_day(self, day: date) -> date:
        """First trading day strictly after ``day``."""
        for _ in range(60):
            day += timedelta(days=1)
            if self.is_trading_day(day):
                return day
        raise ValueError(f"no trading day in the 60 days after {day - timedelta(days=60)}")

    # -- moments ------------------------------------------------------------

    def halt_end(self, halt: Halt) -> datetime:
        """When ``halt`` stops counting: its published end, else a cautious limit within the day."""
        if halt.ends_at is not None:
            return halt.ends_at
        local = halt.starts_at.astimezone(ISTANBUL_TZ)
        day_end = datetime.combine(local.date(), self.hours(local.date()).end, tzinfo=ISTANBUL_TZ)
        if halt.kind == "circuit_breaker":
            return min(day_end, halt.starts_at + UNKNOWN_BREAKER_LIMIT)
        return day_end

    def active_halt(self, now: datetime) -> Halt | None:
        """The halt in force at ``now``; the latest one when several overlap."""
        running = [h for h in self.halts if h.starts_at <= now < self.halt_end(h)]
        return max(running, key=lambda h: h.starts_at) if running else None

    def phase(self, now: datetime) -> Phase:
        local = now.astimezone(ISTANBUL_TZ)
        day = local.date()
        if day.weekday() >= 5:
            return "weekend"
        entry = self.days.get(day)
        if entry is not None and entry.status == "closed":
            return "closure" if entry.source == "notice" else "holiday"
        hours = self.hours(day)
        if local.time() >= hours.close:
            return "afterClose"
        if self.active_halt(now) is not None:
            return "halted"
        return "preOpen" if local.time() < hours.open else "open"

    def next_open(self, now: datetime) -> datetime:
        """Start of the next session (or of the resumed one while trading is halted)."""
        local = now.astimezone(ISTANBUL_TZ)
        day = local.date()
        halt = self.active_halt(now)
        if halt is not None and halt.ends_at is not None and halt.ends_at.astimezone(ISTANBUL_TZ).date() == day:
            resumes = halt.ends_at.astimezone(ISTANBUL_TZ)
            if resumes.time() < self.hours(day).close:
                return resumes
        if self.is_trading_day(day) and local.time() < FULL_DAY.open:
            return datetime.combine(day, FULL_DAY.open, tzinfo=ISTANBUL_TZ)
        return datetime.combine(self.next_trading_day(day), FULL_DAY.open, tzinfo=ISTANBUL_TZ)

    def with_days(self, extra: Mapping[date, CalendarDay]) -> MarketCalendar:
        return replace(self, days={**self.days, **extra})


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------


def days_to_json(days: Mapping[date, CalendarDay]) -> list[dict[str, Any]]:
    return [entry.to_json(day) for day, entry in sorted(days.items())]


def days_from_json(rows: Iterable[Mapping[str, Any]]) -> dict[date, CalendarDay]:
    days: dict[date, CalendarDay] = {}
    for row in rows:
        status = row.get("status")
        if status not in ("open", "half", "closed"):
            raise ValueError(f"unknown calendar day status: {status!r}")
        days[date.fromisoformat(str(row["date"]))] = CalendarDay(
            status=status,
            name=str(row.get("name") or "official"),
            source="notice" if row.get("source") == "notice" else "table",
            url=row.get("url"),
        )
    return days


SEED_PATH = Path(__file__).with_name("market_calendar_seed.json")


@lru_cache(maxsize=1)
def seed() -> MarketCalendar:
    """Bundled copy of the official tables (written by ``scripts/update_market_calendar_seed.py``)."""
    raw = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    return MarketCalendar(days=days_from_json(raw["days"]), years=frozenset(int(y) for y in raw["years"]))


# ---------------------------------------------------------------------------
# The active calendar of this process
# ---------------------------------------------------------------------------

_active: MarketCalendar | None = None


def current() -> MarketCalendar:
    return _active if _active is not None else seed()


def install(calendar: MarketCalendar | None) -> None:
    """Make ``calendar`` the active one; ``None`` goes back to the bundled copy (tests)."""
    global _active
    _active = calendar
