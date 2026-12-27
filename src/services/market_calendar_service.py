"""The record of the exchange's working days and holidays, and the check that it is right.

One record holds every day (``CalendarState``: the yearly official tables, the days decided
by a notice, who confirmed them and when). Nothing enters it unseen:

1. **look** — :func:`refresh_official` re-reads the official tables every hour (at once when a
   notice mentions holidays), :func:`apply_notices` the exchange's KAP notices every 20 s;
2. **compare** — a weekday that differs from the record becomes a :class:`Proposal`;
3. **confirm** — NVIDIA Nemotron reads the same official text without being told what our
   parser found (``calendar_verifier``);
4. **update** — both found the same days: :func:`settle` writes them into the record.
   They differ, or the model is silent: the record stays as it is and :func:`audit` reports it.

Circuit breakers and halts do not wait for step 3. They change no working day, last 20-30
minutes and come from a fixed form.

The worker (``src/workers/calendar_worker.py``) is the only writer. State lives in
``data_snapshots`` (key ``market.calendar``, no expiry); every process installs the calendar
with :func:`reload`. A failed read never removes anything.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Any

import structlog

from src.adapters import bist_calendar as source
from src.core import market_calendar as mc
from src.core.config import settings
from src.core.time import to_utc, utcnow
from src.db.repositories.platform import SnapshotRepository
from src.db.session import async_session_factory

logger = structlog.get_logger(__name__)

STATE_KEY = "market.calendar"
AUDIT_KEY = "market.calendar.audit"
PULSE_KEY = "market.pulse"

OFFICIAL_TIMEOUT_SECONDS = 45.0

#: A model that did not answer is asked again soon; one that read other days, once an hour.
RETRY_SILENT = timedelta(minutes=1)
RETRY_DISPUTED = timedelta(hours=1)
#: A found change may wait this long for its confirmation before somebody is told.
CONFIRM_WITHIN = timedelta(minutes=10)

_WORDS = {"open": "açık", "half": "yarım gün", "closed": "kapalı"}

#: The quote feed runs this far behind the exchange.
FEED_DELAY = timedelta(minutes=15)
#: Shares trade every minute; this much silence during a session means there is no session.
SILENCE_LIMIT = timedelta(minutes=20)
#: Share of the symbols whose volume must have grown for "the market is trading".
TRADING_SHARE = 0.2
#: Halts are kept this long (for the site's "today" and for looking back).
KEEP_HALTS = timedelta(days=30)
KEEP_CHANGES = 50
KEEP_SEEN = 200


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _moment(value: Any) -> datetime | None:
    return to_utc(datetime.fromisoformat(str(value))) if value else None


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


@dataclass
class UnreadNotice:
    id: str
    url: str
    summary: str
    published_at: datetime

    def to_json(self) -> dict[str, Any]:
        return {"id": self.id, "url": self.url, "summary": self.summary, "published_at": _iso(self.published_at)}


def _weekday_statuses(days: Mapping[date, mc.CalendarDay]) -> dict[date, str]:
    return {day: entry.status for day, entry in days.items() if day.weekday() < 5}


def _fingerprint(days: Mapping[date, mc.CalendarDay]) -> str:
    statuses = sorted((day.isoformat(), status) for day, status in _weekday_statuses(days).items())
    return hashlib.sha256(json.dumps(statuses).encode()).hexdigest()[:16]


@dataclass
class Proposal:
    """Days read from an official text that the record does not hold (or not confirmed) yet."""

    id: str  # "table:2026" or "notice:1720000"
    days: dict[date, mc.CalendarDay]
    text: str
    url: str
    found_at: datetime
    published_at: datetime | None = None
    tried_at: datetime | None = None
    #: The model read other days than the parser did.
    disputed: bool = False
    note: str | None = None

    @property
    def year(self) -> int | None:
        return int(self.id[6:]) if self.id.startswith("table:") else None

    @property
    def key(self) -> str:
        return f"{self.id}:{_fingerprint(self.days)}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id, "days": mc.days_to_json(self.days), "text": self.text, "url": self.url,
            "found_at": _iso(self.found_at), "published_at": _iso(self.published_at),
            "tried_at": _iso(self.tried_at), "disputed": self.disputed, "note": self.note,
        }

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> Proposal:
        return cls(
            id=str(raw["id"]), days=mc.days_from_json(raw["days"]), text=str(raw["text"]), url=str(raw["url"]),
            found_at=_moment(raw["found_at"]) or utcnow(), published_at=_moment(raw.get("published_at")),
            tried_at=_moment(raw.get("tried_at")), disputed=bool(raw.get("disputed")), note=raw.get("note"),
        )


@dataclass
class CalendarState:
    """The record, by origin, so that each source can be re-read alone."""

    tables: dict[int, dict[date, mc.CalendarDay]] = field(default_factory=dict)
    notice_days: dict[date, mc.CalendarDay] = field(default_factory=dict)
    halts: list[mc.Halt] = field(default_factory=list)
    seen: list[str] = field(default_factory=list)
    unread: list[UnreadNotice] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    #: Found, not confirmed: not part of the calendar.
    proposals: list[Proposal] = field(default_factory=list)
    #: ``"2026"`` (a yearly table) or ``"2026-12-16"`` (a day from a notice) → who confirmed it.
    verified: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Keys of proposals a person turned down.
    rejected: list[str] = field(default_factory=list)
    #: Per year, what the page and the PDF said last and which of them counted.
    readings: dict[str, dict[str, str]] = field(default_factory=dict)
    table_wanted: bool = True
    official_ok_at: datetime | None = None
    official_tried_at: datetime | None = None
    official_error: str | None = None
    notices_ok_at: datetime | None = None
    notices_error: str | None = None

    def table(self, year: int) -> dict[date, mc.CalendarDay]:
        """The recorded official table of one year (the bundled copy until it was read)."""
        known = self.tables.get(year)
        if known is not None:
            return known
        return {d: e for d, e in mc.seed().days.items() if d.year == year and e.source == "table"}

    def calendar(self) -> mc.MarketCalendar:
        base = mc.seed()
        # A year read from the source replaces the bundled copy as a whole: a day the
        # exchange took out of the table must not survive in the bundled one.
        days = {day: entry for day, entry in base.days.items() if day.year not in self.tables}
        for table in self.tables.values():
            days.update(table)
        days.update(self.notice_days)
        return mc.MarketCalendar(days, tuple(self.halts), base.years | frozenset(self.tables))

    def to_json(self) -> dict[str, Any]:
        return {
            "version": 1,
            "tables": {str(year): mc.days_to_json(days) for year, days in sorted(self.tables.items())},
            "notice_days": mc.days_to_json(self.notice_days),
            "halts": [halt.to_json() for halt in self.halts],
            "seen": self.seen[-KEEP_SEEN:],
            "unread": [notice.to_json() for notice in self.unread],
            "changes": self.changes[-KEEP_CHANGES:],
            "conflicts": self.conflicts,
            "proposals": [p.to_json() for p in self.proposals],
            "verified": self.verified,
            "rejected": self.rejected[-KEEP_CHANGES:],
            "readings": self.readings,
            "table_wanted": self.table_wanted,
            "official_ok_at": _iso(self.official_ok_at),
            "official_tried_at": _iso(self.official_tried_at),
            "official_error": self.official_error,
            "notices_ok_at": _iso(self.notices_ok_at),
            "notices_error": self.notices_error,
        }

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> CalendarState:
        return cls(
            tables={int(year): mc.days_from_json(rows) for year, rows in (raw.get("tables") or {}).items()},
            notice_days=mc.days_from_json(raw.get("notice_days") or []),
            halts=[mc.Halt.from_json(row) for row in raw.get("halts") or []],
            seen=[str(i) for i in raw.get("seen") or []],
            unread=[
                UnreadNotice(str(r["id"]), str(r["url"]), str(r["summary"]), _moment(r["published_at"]) or utcnow())
                for r in raw.get("unread") or []
            ],
            changes=list(raw.get("changes") or []),
            conflicts=[str(c) for c in raw.get("conflicts") or []],
            proposals=[Proposal.from_json(p) for p in raw.get("proposals") or []],
            verified=dict(raw.get("verified") or {}),
            rejected=[str(k) for k in raw.get("rejected") or []],
            readings=dict(raw.get("readings") or {}),
            table_wanted=bool(raw.get("table_wanted", True)),
            official_ok_at=_moment(raw.get("official_ok_at")),
            official_tried_at=_moment(raw.get("official_tried_at")),
            official_error=raw.get("official_error"),
            notices_ok_at=_moment(raw.get("notices_ok_at")),
            notices_error=raw.get("notices_error"),
        )


def _describe(entry: mc.CalendarDay | None) -> str:
    return entry.status if entry else "open"


def _record_changes(
    state: CalendarState, before: mc.MarketCalendar, after: mc.MarketCalendar, now: datetime, confirmed_by: str
) -> list[dict[str, Any]]:
    """Log every weekday whose status changed (the history of the record)."""
    today = now.astimezone(mc.ISTANBUL_TZ).date()
    changes = []
    for day in sorted(set(before.days) | set(after.days)):
        old, new = before.day(day), after.day(day)
        if day.weekday() >= 5 or day < today - timedelta(days=7) or _describe(old) == _describe(new):
            continue
        if day.year not in before.years:  # a new year's first table is not a change
            continue
        entry = new or old
        changes.append({
            "at": _iso(now), "date": day.isoformat(), "from": _describe(old), "to": _describe(new),
            "source": entry.source if entry else None, "url": entry.url if entry else None,
            "confirmed_by": confirmed_by,
        })
    for change in changes:
        logger.warning("market_calendar_changed", **change)
    state.changes = [*state.changes, *changes][-KEEP_CHANGES:]
    return changes


# ---------------------------------------------------------------------------
# Proposals: found, compared, confirmed, recorded
# ---------------------------------------------------------------------------


def proposal_changes(state: CalendarState, proposal: Proposal) -> list[tuple[date, str, str]]:
    """Weekdays the proposal would change, as (day, recorded, proposed)."""
    if proposal.year is not None:
        old, new = _weekday_statuses(state.table(proposal.year)), _weekday_statuses(proposal.days)
        days = sorted(set(old) | set(new))
        return [(d, old.get(d, "open"), new.get(d, "open")) for d in days if old.get(d, "open") != new.get(d, "open")]
    calendar = state.calendar()
    return [
        (d, _describe(calendar.day(d)), status)
        for d, status in sorted(_weekday_statuses(proposal.days).items()) if _describe(calendar.day(d)) != status
    ]


def _drop(state: CalendarState, proposal_id: str) -> None:
    state.proposals = [p for p in state.proposals if p.id != proposal_id]


def propose(state: CalendarState, proposal: Proposal) -> None:
    """Queue it once; a changed text replaces the earlier proposal of the same source."""
    if proposal.key in state.rejected or any(p.key == proposal.key for p in state.proposals):
        return
    _drop(state, proposal.id)
    state.proposals.append(proposal)
    changes = [f"{d.isoformat()} {old} -> {new}" for d, old, new in proposal_changes(state, proposal)]
    logger.warning("market_calendar_change_found", id=proposal.id, url=proposal.url, changes=changes[:20])


def proposal_due(proposal: Proposal, now: datetime) -> bool:
    if proposal.tried_at is None:
        return True
    return now - proposal.tried_at >= (RETRY_DISPUTED if proposal.disputed else RETRY_SILENT)


def _differences(state: CalendarState, proposal: Proposal, answer: Mapping[date, str]) -> list[str]:
    """Weekdays on which the record would end up different if the model were followed instead."""
    calendar = state.calendar()
    ours = _weekday_statuses(proposal.days)
    named = {d for d in answer if d.weekday() < 5}
    if proposal.published_at is not None:
        # Closed at noon: for us a halt today plus closed days from tomorrow on; the model may
        # call today closed as well. The halt already stops today, so that is no contradiction.
        today = proposal.published_at.astimezone(mc.ISTANBUL_TZ).date()
        named -= {today} - set(ours)
    found = []
    for day in sorted(set(ours) | named):
        # A table lists every special day of its year; a notice only what it changes.
        unnamed = "open" if proposal.year is not None else _describe(calendar.day(day))
        read, model = ours.get(day, unnamed), answer.get(day, unnamed)
        if read != model:
            found.append(f"{day:%d.%m.%Y}: okunan {_WORDS[read]}, Nemotron {_WORDS[model]}")
    return found


def settle(state: CalendarState, proposal: Proposal, confirmed_by: str, now: datetime) -> list[dict[str, Any]]:
    """Write a confirmed proposal into the record."""
    before = state.calendar()
    stamp = {"by": confirmed_by, "at": _iso(now), "url": proposal.url}
    if proposal.year is not None:
        state.tables[proposal.year] = dict(proposal.days)
        state.verified[str(proposal.year)] = {**stamp, "fingerprint": _fingerprint(proposal.days)}
    else:
        state.notice_days.update(proposal.days)
        state.verified.update({day.isoformat(): dict(stamp) for day in proposal.days})
    _drop(state, proposal.id)
    return _record_changes(state, before, state.calendar(), now, confirmed_by)


def judge(
    state: CalendarState, proposal: Proposal, answer: Mapping[date, str], model: str, now: datetime,
    *, stand_in: bool = False,
) -> bool:
    """Compare the model's own reading with the proposal: record it, or hold it back.

    The smaller ``stand_in`` model can confirm, since it only matches by reading the same days.
    When it differs, that says little: the first model is asked again as soon as it answers.
    """
    differences = _differences(state, proposal, answer)
    if not differences:
        settle(state, proposal, model, now)
        return True
    proposal.tried_at, proposal.disputed, proposal.note = now, not stand_in, "; ".join(differences[:5])
    if stand_in:
        proposal.note = "asıl model yanıt vermiyor, yedek model farklı okudu"
        return False
    logger.error("market_calendar_change_disputed", id=proposal.id, url=proposal.url, note=proposal.note)
    return False


# ---------------------------------------------------------------------------
# Official tables
# ---------------------------------------------------------------------------


def _choose_source(state: CalendarState, year: int, html: Mapping[date, mc.CalendarDay],
                   pdf: Mapping[date, mc.CalendarDay]) -> str:
    """Page and PDF disagree: the one that changed since the last look is the newer one.

    Remembered in ``state.readings``, so that the older document does not win the day back on
    the next look.
    """
    seen = state.readings.get(str(year))
    moved = {
        name for name, days in (("page", html), ("pdf", pdf)) if seen and seen.get(name) != _fingerprint(days)
    }
    if len(moved) == 1:
        return moved.pop()
    if seen and not moved:
        return seen["chosen"]
    return "pdf" if _fingerprint(state.table(year)) == _fingerprint(html) else "page"


def propose_official(
    state: CalendarState, page: source.HolidayPage, pdfs: Mapping[int, source.EquityTable], now: datetime
) -> None:
    """Compare the page and PDF tables with the record; every difference becomes a proposal."""
    conflicts = [f"{year}: sayfadaki tablo okunamadı ({reason})" for year, reason in sorted(page.errors.items())]
    this_year = now.astimezone(mc.ISTANBUL_TZ).year
    for year in sorted(set(page.tables) | set(pdfs)):
        html, pdf = page.tables.get(year), pdfs.get(year)
        chosen = "page" if html is not None else "pdf"
        if html is not None and pdf is not None:
            one, other = _weekday_statuses(html), _weekday_statuses(pdf.days)
            if one != other:
                chosen = _choose_source(state, year, html, pdf.days)
                differing = sorted(d for d in set(one) | set(other) if one.get(d) != other.get(d))
                conflicts.append(f"{year}: sayfa ile PDF farklı ({', '.join(d.isoformat() for d in differing[:5])})")
            state.readings[str(year)] = {
                "page": _fingerprint(html), "pdf": _fingerprint(pdf.days), "chosen": chosen,
            }
        if chosen == "pdf" and pdf is not None:
            days, text, url = pdf.days, pdf.text, pdf.url or source.HOLIDAY_PAGE_URL
        else:
            days, text, url = dict(html or {}), page.texts.get(year, ""), source.HOLIDAY_PAGE_URL
        unchanged = _weekday_statuses(days) == _weekday_statuses(state.table(year))
        confirmed = (state.verified.get(str(year)) or {}).get("fingerprint") == _fingerprint(days)
        if unchanged:
            state.tables[year] = dict(days)  # at most a name or a link differs
            if confirmed or year < this_year:
                _drop(state, f"table:{year}")
                continue
        propose(state, Proposal(f"table:{year}", dict(days), text, url, found_at=now))
    state.conflicts = conflicts


async def _fetch_official(year: int) -> tuple[source.HolidayPage, dict[int, source.EquityTable], list[str]]:
    """The page and the PDFs of this and the next year; an unreadable PDF must not lose the page."""
    page = await source.fetch_holiday_page()
    pdfs: dict[int, source.EquityTable] = {}
    problems = []
    for wanted in (year, year + 1):
        if wanted not in page.pdf_links:
            continue
        try:
            pdfs[wanted] = await source.fetch_equity_table(page.pdf_links[wanted], wanted)
        except Exception as e:
            problems.append(f"{wanted} PDF: {e}")
    # Only years that matter for the site: earlier ones are in the bundled copy.
    page = replace(
        page,
        tables={y: t for y, t in page.tables.items() if y >= year - 1},
        errors={y: e for y, e in page.errors.items() if y >= year},
    )
    if year not in page.tables and year not in pdfs:
        raise source.CalendarFormatError("; ".join([f"{year} tablosu okunamadı", *problems]))
    return page, pdfs, problems


async def refresh_official(state: CalendarState, now: datetime) -> None:
    """Read the official tables. Bounded in time: the next look at the notices waits for it."""
    state.official_tried_at = now
    try:
        page, pdfs, problems = await asyncio.wait_for(
            _fetch_official(now.astimezone(mc.ISTANBUL_TZ).year), timeout=OFFICIAL_TIMEOUT_SECONDS
        )
    except (source.CalendarSourceError, source.CalendarFormatError, TimeoutError) as e:
        state.official_error = str(e)[:300] or "zaman aşımı"
        logger.warning("market_calendar_source_failed", error=state.official_error)
        return
    propose_official(state, page, pdfs, now)
    state.conflicts.extend(problems)
    state.official_ok_at, state.official_error, state.table_wanted = now, None, False


def official_due(state: CalendarState, now: datetime) -> bool:
    interval = timedelta(hours=settings.market_calendar_refresh_hours)
    if state.official_error or state.table_wanted:
        interval = min(interval, timedelta(minutes=10))
    return state.official_tried_at is None or now - state.official_tried_at >= interval


# ---------------------------------------------------------------------------
# Exchange notices
# ---------------------------------------------------------------------------

BodyReader = Callable[[str], Awaitable[Sequence[Mapping[str, Any]]]]


async def _read_body(index: str) -> Sequence[Mapping[str, Any]]:
    from src.adapters import kap

    content = await kap.fetch_disclosure_text(index)
    return list(content.to_json()["blocks"])


def _apply_halt(state: CalendarState, notice: source.NoticeText, reading: source.HaltReading) -> None:
    """Add the halt, or complete the one it belongs to (the follow-up brings the end)."""
    for i, known in enumerate(state.halts):
        if known.kind == reading.kind and abs(known.starts_at - reading.starts_at) <= timedelta(minutes=2):
            ends_at = reading.ends_at or known.ends_at
            starts_at = min(known.starts_at, reading.starts_at)
            state.halts[i] = replace(known, starts_at=starts_at, ends_at=ends_at, url=notice.url)
            return
    state.halts.append(mc.Halt(notice.id, reading.kind, reading.starts_at, reading.ends_at, notice.url))
    logger.warning("market_halted", kind=reading.kind, starts_at=_iso(reading.starts_at), url=notice.url)


def apply_reading(
    state: CalendarState, notice: source.NoticeText, reading: source.NoticeReading, now: datetime
) -> None:
    """Halts take effect at once; days wait for the second reader."""
    if reading.halt:
        _apply_halt(state, notice, reading.halt)
    if reading.days:
        text = "\n".join(part for part in (notice.subject, notice.summary, notice.body) if part)
        proposal = Proposal(f"notice:{notice.id}", dict(reading.days), text, notice.url, now, notice.published_at)
        if proposal_changes(state, proposal):
            propose(state, proposal)
    if reading.resumes_at:
        for i, halt in enumerate(state.halts):
            same_day = halt.starts_at.astimezone(mc.ISTANBUL_TZ).date() == reading.resumes_at.date()
            if halt.kind == "suspension" and halt.ends_at is None and same_day and halt.starts_at < reading.resumes_at:
                state.halts[i] = replace(halt, ends_at=reading.resumes_at, url=notice.url)
    state.table_wanted = state.table_wanted or reading.refresh_table
    if reading.unread and all(known.id != notice.id for known in state.unread):
        state.unread.append(UnreadNotice(notice.id, notice.url, notice.summary[:300], notice.published_at))
        logger.error("market_notice_unread", url=notice.url, summary=notice.summary[:200])


async def apply_notices(
    state: CalendarState,
    items: Iterable[Mapping[str, Any]],
    now: datetime,
    read_body: BodyReader = _read_body,
) -> None:
    """Apply the exchange notices in a KAP list, oldest first; each one once.

    A circuit breaker counts from its list row alone, so a slow detail page does not delay it;
    a notice whose body could not be read is tried again on the next round.
    """
    seen = set(state.seen)
    pending: str | None = None
    notices = [i for i in items if source.is_exchange_notice(i) and str(i.get("disclosureIndex")) not in seen]
    for item in sorted(notices, key=lambda i: int(i.get("disclosureIndex") or 0)):
        head = source.notice_from_item(item)
        if head is None:
            continue
        try:
            blocks = await read_body(head.id)
        except Exception as e:
            pending = f"{head.url}: {type(e).__name__}"
            reading = source.read_notice(head, state.calendar())
            if reading.halt:
                apply_reading(state, head, replace(reading, unread=False), now)
            continue
        notice = source.notice_from_item(item, blocks) or head
        apply_reading(state, notice, source.read_notice(notice, state.calendar()), now)
        state.seen.append(notice.id)
    state.halts = sorted((h for h in state.halts if h.starts_at >= now - KEEP_HALTS), key=lambda h: h.starts_at)
    state.unread = [n for n in state.unread if n.published_at >= now - timedelta(days=14)]
    state.proposals = [p for p in state.proposals if p.year or p.found_at >= now - timedelta(days=14)]
    state.notices_error = f"bildirim metni okunamadı: {pending}" if pending else None
    state.notices_ok_at = now if pending is None else state.notices_ok_at


# ---------------------------------------------------------------------------
# Is anybody actually trading? (independent of every announcement)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Pulse:
    """Seen in the quotes themselves: ``last_trade_at`` is when the volumes were last seen growing."""

    checked_at: datetime | None = None
    last_trade_at: datetime | None = None


_volumes: dict[str, float] = {}
_volumes_at: datetime | None = None


def trading_share(before: Mapping[str, float], after: Mapping[str, float]) -> float:
    """Share of the symbols whose day volume grew between two reads."""
    common = [symbol for symbol, volume in before.items() if volume > 0 and symbol in after]
    if len(common) < 50:
        return 0.0
    return sum(1 for symbol in common if after[symbol] > before[symbol]) / len(common)


async def note_quotes(volumes: Mapping[str, float | None], now: datetime) -> bool:
    """Called with every full quote cycle; stores the pulse. True when trading was seen."""
    global _volumes, _volumes_at
    current = {symbol: float(volume) for symbol, volume in volumes.items() if volume}
    previous, previous_at = _volumes, _volumes_at
    _volumes, _volumes_at = current, now
    if previous_at is None or now - previous_at > timedelta(minutes=30):
        return False  # nothing recent to compare with
    moving = trading_share(previous, current) >= TRADING_SHARE
    async with async_session_factory() as session:
        repo = SnapshotRepository(session)
        row = await repo.get(PULSE_KEY)
        last = now if moving else _moment((row.payload if row else {}).get("last_trade_at"))
        await repo.upsert(
            PULSE_KEY, kind=PULSE_KEY, payload={"checked_at": _iso(now), "last_trade_at": _iso(last)},
            source="tradingview", fetched_at=now, expires_at=None,
        )
        await session.commit()
    return moving


def end_open_halts(state: CalendarState, pulse: Pulse) -> None:
    """An open-ended halt is over once shares trade again, announced or not."""
    if pulse.last_trade_at is None:
        return
    for i, halt in enumerate(state.halts):
        traded_from = pulse.last_trade_at - FEED_DELAY
        if halt.ends_at is None and halt.starts_at + timedelta(minutes=10) < traded_from:
            state.halts[i] = replace(halt, ends_at=traded_from)


# ---------------------------------------------------------------------------
# The control test
# ---------------------------------------------------------------------------


def _result(check: str, status: str, note: str | None = None, /, **details: Any) -> dict[str, Any]:
    return {
        "check_name": f"calendar.{check}", "subject": "bist", "status": status,
        "expected": None, "actual": None, "details": {"note": note, **details},
    }


def _hours_since(moment: datetime | None, now: datetime) -> float | None:
    return None if moment is None else round((now - moment).total_seconds() / 3600, 2)


def _check_official(state: CalendarState, now: datetime) -> dict[str, Any]:
    age = _hours_since(state.official_ok_at, now)
    details: dict[str, Any] = {"age_hours": age, "error": state.official_error}
    if age is None or age > settings.market_calendar_fail_hours:
        since = "hiç" if age is None else f"{age:.0f} saattir"
        return _result("official_table", "fail", f"Resmî tatil tablosu {since} okunamadı.", **details)
    if state.official_error or age > 2 * settings.market_calendar_refresh_hours:
        return _result("official_table", "warn", "Resmî tatil tablosunun son okuması başarısız.", **details)
    return _result("official_table", "pass", **details)


def _check_notices(state: CalendarState, now: datetime) -> dict[str, Any]:
    age = _hours_since(state.notices_ok_at, now)
    details: dict[str, Any] = {"age_hours": age, "error": state.notices_error}
    trading = state.calendar().phase(now) in ("preOpen", "open", "halted")
    limit = 0.5 if trading else 3.0
    if age is None or age > limit:
        return _result("notices", "fail", "Borsa İstanbul'un KAP bildirimleri okunamıyor.", **details)
    return _result("notices", "pass", **details)


def _check_unread(state: CalendarState) -> dict[str, Any]:
    if not state.unread:
        return _result("unread_notice", "pass")
    first = state.unread[0]
    note = f"Borsa İstanbul'un duyurusu kesin okunamadı, elle bakılmalı: {first.summary} ({first.url})"
    return _result("unread_notice", "fail", note, notices=[n.to_json() for n in state.unread])


def _check_confirmation(state: CalendarState, now: datetime) -> dict[str, Any]:
    """Changes found in an official source that are not in the record (yet)."""
    notes, status = [], "pass"
    for p in state.proposals:
        changes = [f"{d:%d.%m.%Y} {_WORDS[old]} → {_WORDS[new]}" for d, old, new in proposal_changes(state, p)]
        what = ", ".join(changes[:5]) or "kayıtlı günler"
        if p.disputed:
            status = "fail"
            notes.append(f"{what}: Nemotron resmî metni farklı okudu, kayda alınmadı ({p.note}). {p.url} [{p.id}]")
        elif changes and now - p.found_at > CONFIRM_WITHIN:
            status = "fail"
            notes.append(f"{what}: doğrulanamadığı için kayda alınmadı ({p.note or 'sırada'}). {p.url} [{p.id}]")
        elif not changes and now - p.found_at > timedelta(days=1):
            status = "warn" if status == "pass" else status
            notes.append(f"{p.id}: kayıtlı günler Nemotron ile henüz doğrulanamadı ({p.note or 'sırada'})")
    return _result("confirmation", status, " | ".join(notes[:3]) or None, waiting=[p.id for p in state.proposals])


def _check_coverage(calendar: mc.MarketCalendar, now: datetime) -> dict[str, Any]:
    today = now.astimezone(mc.ISTANBUL_TZ).date()
    if today.year not in calendar.years:
        return _result("coverage", "fail", f"{today.year} yılının resmî tatil tablosu yok.")
    if today >= date(today.year, 12, 20) and today.year + 1 not in calendar.years:
        status = "fail" if today >= date(today.year, 12, 28) else "warn"
        return _result("coverage", status, f"{today.year + 1} yılının resmî tatil tablosu henüz yok.")
    return _result("coverage", "pass", years=sorted(y for y in calendar.years if y >= today.year))


def _check_sources(state: CalendarState, now: datetime) -> dict[str, Any]:
    """The page, the PDF and the notices must tell the same story."""
    problems = list(state.conflicts)
    today = now.astimezone(mc.ISTANBUL_TZ).date()
    for day, entry in sorted(state.notice_days.items()):
        table = state.tables.get(day.year)
        if table is None or day < today or _describe(table.get(day)) == entry.status:
            continue
        problems.append(f"{day.isoformat()}: duyuru ({entry.status}) resmî tabloda yok ({_describe(table.get(day))})")
    return _result("sources", "warn" if problems else "pass", "; ".join(problems[:5]) or None)


def _closed_since(state: CalendarState, day: date) -> datetime | None:
    """When the calendar learned that ``day`` is closed (trades before that prove nothing)."""
    moments = [c["at"] for c in state.changes if c.get("date") == day.isoformat() and c.get("to") != "open"]
    return _moment(moments[-1]) if moments else None


def _check_trading(
    calendar: mc.MarketCalendar, pulse: Pulse, now: datetime, closed_since: datetime | None = None
) -> dict[str, Any]:
    """Compare the calendar with what the shares do. Knows nothing about announcements."""
    local = now.astimezone(mc.ISTANBUL_TZ)
    day, phase = local.date(), calendar.phase(now)
    details = {"phase": phase, "last_trade_at": _iso(pulse.last_trade_at), "checked_at": _iso(pulse.checked_at)}
    if phase == "weekend" or local.time() < time(10, 20):
        return _result("trading", "pass", **details)
    if pulse.checked_at is None or now - pulse.checked_at > SILENCE_LIMIT:
        # Without fresh quotes nothing can be said; freshness.quotes reports that outage.
        status = "warn" if phase == "open" else "pass"
        return _result("trading", status, "Fiyat akışı olmadığı için karşılaştırılamadı." if status == "warn" else None, **details)
    traded = pulse.last_trade_at
    if phase in ("holiday", "closure") or (phase == "afterClose" and calendar.is_half_day(day)):
        ended = time(0, 0) if phase != "afterClose" else mc.HALF_DAY.end
        quiet_from = datetime.combine(day, max(ended, time(10, 0)), tzinfo=mc.ISTANBUL_TZ) + FEED_DELAY + timedelta(minutes=15)
        if closed_since is not None:
            quiet_from = max(quiet_from, closed_since + FEED_DELAY + timedelta(minutes=15))
        if traded is not None and traded >= quiet_from:
            return _result("trading", "fail", "Takvime göre borsa kapalı, ama hisselerde işlem geçiyor.", **details)
        return _result("trading", "pass", **details)
    if phase == "open":
        started = datetime.combine(day, mc.FULL_DAY.open, tzinfo=mc.ISTANBUL_TZ)
        for halt in calendar.halts:
            if halt.starts_at.astimezone(mc.ISTANBUL_TZ).date() == day:
                started = max(started, calendar.halt_end(halt))
        due = started + FEED_DELAY + SILENCE_LIMIT
        if now >= due and (traded is None or now - traded > SILENCE_LIMIT):
            note = "Takvime göre borsa açık, ama hisselerde işlem geçmiyor: duyurulmamış bir kapanış ya da durdurma olabilir."
            return _result("trading", "fail", note, **details)
    return _result("trading", "pass", **details)


def audit(state: CalendarState, pulse: Pulse, now: datetime) -> list[dict[str, Any]]:
    calendar = state.calendar()
    closed_since = _closed_since(state, now.astimezone(mc.ISTANBUL_TZ).date())
    return [
        _check_official(state, now),
        _check_notices(state, now),
        _check_unread(state),
        _check_confirmation(state, now),
        _check_coverage(calendar, now),
        _check_sources(state, now),
        _check_trading(calendar, pulse, now, closed_since),
    ]


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


async def load_state() -> CalendarState | None:
    async with async_session_factory() as session:
        row = await SnapshotRepository(session).get(STATE_KEY)
        return CalendarState.from_json(row.payload) if row else None


async def load_pulse() -> Pulse:
    async with async_session_factory() as session:
        row = await SnapshotRepository(session).get(PULSE_KEY)
    payload = row.payload if row else {}
    return Pulse(_moment(payload.get("checked_at")), _moment(payload.get("last_trade_at")))


def _session_days(state: CalendarState, now: datetime) -> dict[str, list[str]]:
    """Closed and half weekdays around today, for the watchdog (it cannot import our code)."""
    first = now.astimezone(mc.ISTANBUL_TZ).date() - timedelta(days=40)
    calendar = state.calendar()
    days = [day for i in range(80) if (day := first + timedelta(days=i)).weekday() < 5]
    return {
        "closed_days": [day.isoformat() for day in days if not calendar.is_trading_day(day)],
        "half_days": [day.isoformat() for day in days if calendar.is_half_day(day)],
    }


async def save(state: CalendarState, results: Sequence[Mapping[str, Any]], now: datetime) -> None:
    async with async_session_factory() as session:
        repo = SnapshotRepository(session)
        await repo.upsert(
            STATE_KEY, kind=STATE_KEY, payload=state.to_json(), source="borsaistanbul", fetched_at=now, expires_at=None
        )
        await repo.upsert(
            AUDIT_KEY, kind=STATE_KEY,
            payload={"checked_at": _iso(now), "results": list(results), **_session_days(state, now)},
            source="audit", fetched_at=now, expires_at=None,
        )
        await session.commit()


_state: CalendarState | None = None
_pulse = Pulse()


def active_state() -> CalendarState | None:
    """The state behind the installed calendar (``None``: still on the bundled copy)."""
    return _state


def activate(state: CalendarState | None) -> None:
    global _state
    _state = state
    mc.install(state.calendar() if state else None)


async def reload() -> bool:
    """Install the stored calendar in this process. False when none is stored yet."""
    state = await load_state()
    if state is None:
        return False
    global _pulse
    _pulse = await load_pulse()
    activate(state)
    return True


async def refresh_loop(stop: asyncio.Event) -> None:
    """API processes: follow the worker's calendar."""
    failed = False
    while not stop.is_set():
        try:
            await asyncio.wait_for(reload(), timeout=5.0)
            failed = False
        except Exception as e:  # database down: the last calendar stays in force
            if not failed:
                logger.warning("market_calendar_reload_failed", error=f"{type(e).__name__}: {e}"[:200])
            failed = True
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.market_calendar_reload_seconds)
        except TimeoutError:
            pass


# ---------------------------------------------------------------------------
# What the site shows
# ---------------------------------------------------------------------------


def _settled_notices(state: CalendarState) -> list[str]:
    waiting = {p.id.removeprefix("notice:") for p in state.proposals}
    return [index for index in state.seen if index not in waiting]


def record_payload(year: int | None = None) -> dict[str, Any] | None:
    """``GET /market/calendar``: the record of one year (default: this one), day by day.
    ``None``: the exchange has not published that year yet."""
    year = year or utcnow().astimezone(mc.ISTANBUL_TZ).year
    calendar, state = mc.current(), _state or CalendarState()
    if year not in calendar.years:
        return None
    table_stamp = state.verified.get(str(year))
    rows, counts = [], {"full": 0, "half": 0, "closed": 0, "weekend": 0}
    day = date(year, 1, 1)
    while day.year == year:
        entry = calendar.day(day)
        kind = "weekend" if day.weekday() >= 5 else "full" if entry is None or entry.status == "open" else entry.status
        counts[kind] += 1
        special = entry is not None and kind in ("half", "closed", "full")
        rows.append({
            "date": day.isoformat(),
            "kind": kind,
            "trading": calendar.is_trading_day(day),
            "name": mc.HOLIDAY_NAMES.get(entry.name, entry.name) if entry and special and kind != "full" else None,
            "url": entry.url if entry and special else None,
            "confirmed_by": ((state.verified.get(day.isoformat()) if entry and entry.source == "notice" else table_stamp) or {}).get("by"),
        })
        day += timedelta(days=1)
    return {
        "year": year,
        "years": sorted(calendar.years),
        "trading_days": counts["full"] + counts["half"],
        "counts": counts,
        "confirmed": {k: v for k, v in table_stamp.items() if k != "fingerprint"} if table_stamp else None,
        "checked_at": _iso(state.official_ok_at),
        "days": rows,
        "waiting": [
            {
                "id": p.id, "url": p.url, "found_at": _iso(p.found_at), "disputed": p.disputed, "note": p.note,
                "changes": [{"date": d.isoformat(), "from": old, "to": new} for d, old, new in proposal_changes(state, p)],
            }
            for p in state.proposals if p.year in (None, year)
        ],
        "changes": [c for c in state.changes if str(c.get("date", "")).startswith(f"{year}-")],
    }


def session_payload(now: datetime | None = None) -> dict[str, Any]:
    """``GET /market/session``: the state now plus every day and halt the site needs to follow it alone."""
    current = (now or utcnow()).astimezone(mc.ISTANBUL_TZ)
    calendar, state = mc.current(), _state
    today = current.date()
    hours = calendar.hours(today)
    entry = calendar.day(today)
    phase = calendar.phase(current)
    halt = calendar.active_halt(current) if phase == "halted" else None
    trading = calendar.is_trading_day(today)
    first, last = today - timedelta(days=40), today + timedelta(days=400)
    recent = current - timedelta(days=7)
    # Open by the calendar, but no share trades: shown as such until the reason is known.
    silent = phase == "open" and _check_trading(calendar, _pulse, current)["status"] == "fail"
    return {
        "as_of": current.isoformat(),
        "phase": phase,
        "is_open": phase == "open" and not silent,
        "no_trades": silent,
        "date": today.isoformat(),
        "is_trading_day": trading,
        "is_half_day": calendar.is_half_day(today),
        "name": entry.name if entry and entry.status != "open" else None,
        "opens_at": hours.open.strftime("%H:%M") if trading else None,
        "closes_at": hours.close.strftime("%H:%M") if trading else None,
        "halt": halt.to_json() if halt else None,
        "next_open_at": calendar.next_open(current).isoformat(),
        "days": [row for row in mc.days_to_json(calendar.days) if first.isoformat() <= row["date"] <= last.isoformat()],
        "halts": [h.to_json() for h in calendar.halts if h.starts_at >= recent],
        "years": sorted(y for y in calendar.years if y >= today.year),
        "changes": state.changes[-10:] if state else [],
        # One that still waits for its confirmation has not reached the site.
        "seen_notices": _settled_notices(state)[-50:] if state else [],
        "official_checked_at": _iso(state.official_ok_at) if state else None,
        "notices_checked_at": _iso(state.notices_ok_at) if state else None,
        "source_url": source.HOLIDAY_PAGE_URL,
    }
