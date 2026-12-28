"""Official Borsa İstanbul sources of the market calendar (reading only, no storage).

1. The holiday page (``/resmi-tatil-gunleri``): one HTML table per year plus the yearly
   "Pay Piyasası … Yılı Tatil Tablosu" PDFs. The exchange updates both when a trading day
   changes during the year ("yıl içinde … değişiklik olması halinde tablolarda …
   güncellemeler yapılarak duyurulacaktır"). A new year appears as a PDF first.
2. Exchange notices on KAP, published within seconds of a decision: the index circuit
   breaker ("EBDK … Seans Durdurma Bildirimi"), halts, closures and changed session days.

Everything here is strict: a row, date or weekday that does not add up raises
:class:`CalendarFormatError` and the caller keeps the last good calendar. Nothing is guessed.
A notice that is clearly about a market-wide stop but cannot be read is reported as
``unread`` so that a person looks at it.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from src.adapters.utils import get_http_client
from src.core.market_calendar import (
    FULL_DAY,
    ISTANBUL_TZ,
    CalendarDay,
    DayStatus,
    HaltKind,
    MarketCalendar,
)
from src.parsers.helpers import TURKISH_MONTHS, parse_date, turkish_lower
from src.parsers.pdf_text import extract_pdf_text

HOLIDAY_PAGE_URL = "https://www.borsaistanbul.com/resmi-tatil-gunleri"
KAP_NOTICE_URL = "https://www.kap.org.tr/tr/Bildirim/{index}"
_MAX_PAGE_BYTES = 3_000_000
_MAX_PDF_BYTES = 5_000_000
#: Older tables use other layouts and matter to nobody.
FIRST_YEAR = 2015


class CalendarSourceError(RuntimeError):
    """The official source did not answer."""


class CalendarFormatError(ValueError):
    """The official source answered, but not in a form that can be read with certainty."""


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

_MONTH = "(" + "|".join(sorted((m for m in TURKISH_MONTHS), key=len, reverse=True)) + ")"
_WEEKDAYS = {"pazartesi": 0, "salı": 1, "çarşamba": 2, "perşembe": 3, "cuma": 4, "cumartesi": 5, "pazar": 6}
_WEEKDAY = "(" + "|".join(sorted(_WEEKDAYS, key=len, reverse=True)) + ")"

_FIXED_HOLIDAYS: dict[tuple[int, int], str] = {
    (1, 1): "new_year",
    (4, 23): "sovereignty",
    (5, 1): "labour",
    (5, 19): "youth",
    (7, 15): "democracy",
    (8, 30): "victory",
    (10, 28): "republic",
    (10, 29): "republic",
}


def normalize(text: Any) -> str:
    """Lower-case Turkish text on one line, with plain apostrophes and dashes."""
    flat = turkish_lower(str(text or "")).replace("\u0307", "")
    flat = re.sub(r"[’‘`´]", "'", flat)
    flat = re.sub(r"[–—]", "-", flat)
    flat = re.sub(r"(?<=\w)\?(?=\w)", "'", flat)  # KAP's broken apostrophes
    return re.sub(r"\s+", " ", flat).strip()


def holiday_name(day: date, context: str) -> str:
    """Key of the holiday; ``context`` is normalized text naming it (the row, or what precedes it)."""
    ramadan, sacrifice = context.rfind("ramazan"), context.rfind("kurban")
    if (day.month, day.day) in _FIXED_HOLIDAYS:
        return _FIXED_HOLIDAYS[(day.month, day.day)]
    if ramadan < 0 and sacrifice < 0:
        return "official"
    return "ramadan" if ramadan > sacrifice else "sacrifice"


def _merge(days: dict[date, CalendarDay], day: date, entry: CalendarDay) -> None:
    """Two holidays can share a day (23 April and the bayram): closed wins over half."""
    known = days.get(day)
    if known is None or (known.status == "half" and entry.status == "closed"):
        days[day] = entry


# ---------------------------------------------------------------------------
# The holiday page (HTML)
# ---------------------------------------------------------------------------

_DAY_GROUP_RE = re.compile(rf"(\d{{1,2}}(?:\s*-\s*\d{{1,2}})*)\s+{_MONTH}(?![a-zçğıöşü])")
_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_PDF_LABEL_RE = re.compile(r"^pay piyasası.*?(20\d{2}) yılı tatil tablosu")


@dataclass(frozen=True)
class HolidayPage:
    tables: dict[int, dict[date, CalendarDay]]
    pdf_links: dict[int, str]
    #: Year → why its table was rejected.
    errors: dict[int, str]
    #: Year → the table as printed, for the second reader (``calendar_verifier``).
    texts: dict[int, str] = field(default_factory=dict)


@dataclass(frozen=True)
class EquityTable:
    """The yearly PDF: what was read from it and the text it was read from."""

    days: dict[date, CalendarDay]
    text: str
    url: str | None = None


def _row_dates(cell: str, year: int) -> list[date]:
    dates: list[date] = []
    for numbers, month in _DAY_GROUP_RE.findall(cell):
        days = [int(n) for n in re.split(r"\s*-\s*", numbers)]
        if len(days) == 2 and days[1] - days[0] > 1:  # "15-18 Ekim": a range, not two days
            days = list(range(days[0], days[1] + 1))
        try:
            dates.extend(date(year, TURKISH_MONTHS[month], day) for day in days)
        except ValueError as e:
            raise CalendarFormatError(f"geçersiz tarih: {cell}") from e
    if not dates:
        raise CalendarFormatError(f"tarih okunamadı: {cell}")
    if any(b - a != timedelta(days=1) for a, b in zip(dates, dates[1:], strict=False)):
        raise CalendarFormatError(f"günler ardışık değil: {cell}")
    return dates


def _check_weekdays(dates: Sequence[date], text: str) -> None:
    """The page prints the weekday of every date: a free checksum against misread dates."""
    printed = [_WEEKDAYS[name] for name in re.findall(rf"(?<![a-zçğıöşü]){_WEEKDAY}(?![a-zçğıöşü])", text)]
    if len(printed) == len(dates) and printed != [d.weekday() for d in dates]:
        raise CalendarFormatError(f"tarih ile gün adı uyuşmuyor: {text}")


def _row_status(cell: str) -> DayStatus:
    if cell == "kapalı":
        return "closed"
    if re.fullmatch(r"saat 1[23][:.]\d{2}'?\s*[ea] kadar", cell):
        return "half"
    raise CalendarFormatError(f"bilinmeyen durum: {cell!r}")


def parse_holiday_page(html: str) -> HolidayPage:
    soup = BeautifulSoup(html, "lxml")
    tables: dict[int, dict[date, CalendarDay]] = {}
    errors: dict[int, str] = {}
    texts: dict[int, str] = {}
    for table in soup.find_all("table"):
        rows = [[normalize(c.get_text(" ")) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]
        rows = [r for r in rows if len(r) == 3]
        if not rows or rows[0] != ["tarih", "resmi tatil", "durum"]:
            continue
        years = {int(y) for row in rows[1:] for y in _YEAR_RE.findall(row[0])}
        if len(years) != 1:  # the 2015 table prints no year at all
            continue
        year = years.pop()
        if year < FIRST_YEAR:
            continue
        days: dict[date, CalendarDay] = {}
        try:
            for when, name, state in rows[1:]:
                dates = _row_dates(when, year)
                _check_weekdays(dates, when)
                for day in dates:
                    _merge(days, day, CalendarDay(_row_status(state), holiday_name(day, name), "table", HOLIDAY_PAGE_URL))
            validate_year(year, days)
        except CalendarFormatError as e:
            errors[year] = str(e)
            continue
        tables[year] = days
        printed = [[" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]
        texts[year] = "\n".join(" | ".join(row) for row in printed if len(row) == 3)
    links: dict[int, str] = {}
    for anchor in soup.find_all("a", href=True):
        match = _PDF_LABEL_RE.match(normalize(anchor.get_text(" ")))
        href = str(anchor["href"])
        if match and int(match[1]) >= FIRST_YEAR and href.lower().endswith(".pdf"):
            links.setdefault(int(match[1]), urljoin(HOLIDAY_PAGE_URL, href))
    if not tables and not links:
        raise CalendarFormatError("resmî tatil sayfasında tablo bulunamadı")
    return HolidayPage(tables, links, errors, texts)


# ---------------------------------------------------------------------------
# Yearly table of the equity market (PDF text) and sentences of the same form in notices
# ---------------------------------------------------------------------------

_LONG_DATE = rf"(\d{{1,2}}) {_MONTH} (20\d{{2}})(?: {_WEEKDAY}(?![a-zçğıöşü]))?"
_LONG_DATE_RE = re.compile(_LONG_DATE)
# The same date without groups, repeated: "9 mart 2027 salı 10 mart 2027 çarşamba ve …".
_ONE_DATE = _LONG_DATE.replace("(20", "(?:20").replace(r"(\d", r"(?:\d").replace(_MONTH, f"(?:{_MONTH[1:]}").replace(
    _WEEKDAY, f"(?:{_WEEKDAY[1:]}"
)
_DATE_RUN = rf"(?:{_ONE_DATE}(?: ?\([^)]{{0,30}}\))?(?: günü| günleri| tarihinde| tarihlerinde)?(?: ?,)?(?: ve)? ?)+"
_SESSION_VERB = "seans(?:lar|ları)? (yapılacak|yapılmayacak|gerçekleştirilmeyecek)"
_SESSION_SENTENCE_RE = re.compile(rf"({_DATE_RUN})(yarım gün )?{_SESSION_VERB}")
#: The same in running text: "… 2026 Perşembe günü Borsamız Pay Piyasasında yarım gün seans yapılacaktır".
_LOOSE_SESSION_SENTENCE_RE = re.compile(rf"({_DATE_RUN})([^\d.;]{{0,90}}?){_SESSION_VERB}")
#: Settlement sentences sit in the last column and cut into the session sentences of the PDF text.
_SETTLEMENT_RE = re.compile(
    r"\d{1,2}(?: ve \d{1,2})? [a-zçğıöşü]+ (?:20\d{2} )?[a-zçğıöşü]*(?: 20\d{2})?"
    r"(?: ve \d{1,2} [a-zçğıöşü]+ (?:20\d{2} )?[a-zçğıöşü]*(?: 20\d{2})?)? tarihli işlemlerin takası"
    r".{0,80}?(?:gerçekleşecektir|gerçekleştirilecektir)\.?"
)


def _dates_in(text: str) -> list[date]:
    dates = []
    for day, month, year, weekday in _LONG_DATE_RE.findall(text):
        try:
            value = date(int(year), TURKISH_MONTHS[month], int(day))
        except ValueError as e:
            raise CalendarFormatError(f"geçersiz tarih: {day} {month} {year}") from e
        if weekday and _WEEKDAYS[weekday] != value.weekday():
            raise CalendarFormatError(f"tarih ile gün adı uyuşmuyor: {day} {month} {year} {weekday}")
        dates.append(value)
    return dates


def session_sentences(text: str, *, loose: bool = False) -> dict[date, DayStatus]:
    """``"9 Mart … ve 11 Mart 2027 Perşembe seans yapılmayacaktır"`` → day by day.

    In the PDF text the date column runs into the sentence ("8, 9, 10, 11 March, 8 March half
    day"), so only the last ascending run of dates before the verb belongs to it. ``loose``
    allows a few words between the dates and the verb (notices, never tables).
    """
    days: dict[date, DayStatus] = {}
    for match in (_LOOSE_SESSION_SENTENCE_RE if loose else _SESSION_SENTENCE_RE).finditer(text):
        dates = _dates_in(match[1])
        run = [dates[-1]]
        for day in reversed(dates[:-1]):
            if day >= run[0]:
                break
            run.insert(0, day)
        if match[2] and "yarım gün" in match[2]:
            # Tables list the whole holiday first; a notice means every day it names.
            run, status = run if loose else run[-1:], "half"
        else:
            status = "open" if match[3] == "yapılacak" else "closed"
        for day in run:
            days[day] = status  # type: ignore[assignment]
    return days


def parse_equity_table(text: str, year: int, url: str | None = None) -> dict[date, CalendarDay]:
    """Text of the yearly "Pay Piyasası … Tatil Tablosu" PDF."""
    flat = normalize(text)
    if f"pay piyasası {year} yılı tatil tablosu" not in flat:
        raise CalendarFormatError(f"{year} pay piyasası tablosu değil")
    flat = re.sub(r"\s+", " ", _SETTLEMENT_RE.sub(" ", flat))
    days: dict[date, CalendarDay] = {}
    for day, status in session_sentences(flat).items():
        if day.year != year:
            raise CalendarFormatError(f"{year} tablosunda başka yıldan bir gün var: {day.isoformat()}")
        month = next(name for name, number in TURKISH_MONTHS.items() if number == day.month)
        before = flat[: flat.find(f"{day.day} {month} {year}")]
        _merge(days, day, CalendarDay(status, holiday_name(day, before), "table", url))
    validate_year(year, days)
    return days


def validate_year(year: int, days: Mapping[date, CalendarDay]) -> None:
    """A year is accepted only when it can be a complete Turkish holiday table."""
    for (month, day), _ in _FIXED_HOLIDAYS.items():
        when = date(year, month, day)
        entry = days.get(when)
        if when.weekday() >= 5 or ((month, day) == (7, 15) and year < 2017):
            continue
        if entry is None or entry.status == "open" or ((month, day) != (10, 28) and entry.status != "closed"):
            raise CalendarFormatError(f"{year} tablosunda {when.isoformat()} yok")
    for name, least in (("ramadan", 1), ("sacrifice", 1)):
        if sum(1 for entry in days.values() if entry.name == name) < least:
            raise CalendarFormatError(f"{year} tablosunda {name} yok")
    if len(days) > 40:
        raise CalendarFormatError(f"{year} tablosunda {len(days)} gün var")


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------


async def _download(url: str, limit: int) -> bytes:
    try:
        response = await get_http_client().get(url)
        response.raise_for_status()
    except httpx.HTTPError as e:
        raise CalendarSourceError(f"{type(e).__name__}: {url}"[:200]) from e
    if len(response.content) > limit:
        raise CalendarSourceError(f"beklenenden büyük yanıt: {url}")
    return response.content


async def fetch_holiday_page() -> HolidayPage:
    html = (await _download(HOLIDAY_PAGE_URL, _MAX_PAGE_BYTES)).decode("utf-8", errors="replace")
    return await asyncio.to_thread(parse_holiday_page, html)


async def fetch_equity_table(url: str, year: int) -> EquityTable:
    raw = await _download(url, _MAX_PDF_BYTES)
    parsed = await asyncio.to_thread(extract_pdf_text, raw, layout=False)
    return EquityTable(parse_equity_table(parsed.text, year, url), parsed.text, url)


# ---------------------------------------------------------------------------
# Exchange notices on KAP
# ---------------------------------------------------------------------------

_BREAKER_SUBJECT_RE = re.compile(r"endekse bağlı devre kesici|\bebdk\b")
_TIME = r"(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?"
_BREAKER_START_RE = re.compile(rf"saat {_TIME} itibarıyla endekse bağlı devre kesici")
_BREAKER_RESUME_RE = re.compile(
    rf"{_TIME}'?\s*[dt][ae]n itibaren (?:işlemlere )?(?:seansa )?kaldığı yerden sürekli işlem ile devam"
)
_SCOPE_RE = re.compile(r"pay piyasası|pay piyasaları|tüm piyasa|borsamız piyasaları|piyasalarımız|borsa istanbul piyasaları")
_STOP_RE = re.compile(
    r"işlem\w* (?:\w+ ){0,4}durdurul|(?:pazar|piyasa)\w* (?:[\w/()'.,]+ ){0,12}kapatıl|"
    r"kapalı (?:olacak|kalacak|tutulacak)|seans\w* (?:\w+ ){0,2}(?:yapılmayacak|gerçekleştirilmeyecek)|"
    r"(?:işlem|seans|açılış)\w* (?:\w+ ){0,4}ertelen|geçici olarak kapatıl|işlem yapılmayacak"
)
_RESUME_RE = re.compile(
    r"yeniden (?:başla|açıl)|tekrar (?:başla|açıl)|(?:işleme|işlemlere) açıl|seans\w* (?:[\w:.']+ ){0,4}başla|devam edilecek"
)
_CALENDAR_RE = re.compile(r"resm[iî] tatil|tatil tablosu|tatil günleri|idari izin|yarım gün|seans saatleri|işlem saatleri")
#: Stops that concern one instrument, one member or another market.
_NARROW_RE = re.compile(
    r"sırasının|sıralarının geçici|sırası kapat|faaliyetlerinin durdurul|faaliyet izin|üyeli|paylarının işlem|"
    r"yukarı adım kuralı|yıldız pazar'?a|pazarı'?na alın"
)
_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](20\d{2})\b")
_UNTIL_RE = re.compile(rf"{_LONG_DATE}(?: günü| tarihi)?'?\s*(?:nin |nın )?(?:akşamına|sonuna|\(?dahil\)?|gününe|tarihine)? ?(?:\(dahil\) )?kadar")
_WORKDAYS_RE = re.compile(r"(\d{1,2}) iş günü")
_FROM_RE = re.compile(
    rf"{_LONG_DATE}(?: günü| tarihi)?(?:nden|nde|'?[dt][ae]n?)?(?: saat {_TIME})?(?:'?[dt][ae]n)? itibar(?P<open>en)?"
)
_FROM_TIME_RE = re.compile(rf"saat {_TIME}(?:'?[dt][ae]n)? itibar")
_CANCEL_RE = re.compile(r"işlemlerin(?: tamamının)?(?: [\w\"'./-]+){0,25}? ipta|tüm işlemler\w*(?: [\w\"'./-]+){0,25}? ipta")
_AT_TIME_RE = re.compile(rf"saat {_TIME}")


@dataclass(frozen=True)
class NoticeText:
    """One exchange notice: the list row plus the body when it was fetched."""

    id: str
    published_at: datetime
    subject: str
    summary: str
    body: str = ""
    rows: tuple[tuple[str, ...], ...] = ()

    @property
    def url(self) -> str:
        return KAP_NOTICE_URL.format(index=self.id)


@dataclass(frozen=True)
class HaltReading:
    kind: HaltKind
    starts_at: datetime
    ends_at: datetime | None


@dataclass
class NoticeReading:
    halt: HaltReading | None = None
    days: dict[date, CalendarDay] = field(default_factory=dict)
    #: Trading resumes at this moment (ends an open halt).
    resumes_at: datetime | None = None
    #: The official tables may have changed: read them now.
    refresh_table: bool = False
    #: Clearly about a market-wide stop, but not readable with certainty.
    unread: bool = False

    @property
    def relevant(self) -> bool:
        return bool(self.halt or self.days or self.resumes_at or self.refresh_table or self.unread)


#: KAP forms the exchange uses for market-wide announcements.
_MARKET_SUBJECTS = frozenset(
    normalize(name) for name in ("Borsa İstanbul A.Ş. Duyurusu", "BISTECH Pay Piyasası Alım Satım Sistemi Duyurusu")
)


def is_exchange_notice(item: Mapping[str, Any]) -> bool:
    """A KAP list row published by the exchange itself that can concern the whole market."""
    publisher = normalize(item.get("kapTitle"))
    if not publisher.startswith("borsa istanbul"):
        return False
    subject = normalize(item.get("subject"))
    if subject.startswith("pay bazında devre kesici"):
        return False  # one share: hundreds a day
    if _BREAKER_SUBJECT_RE.search(subject):
        return True
    if item.get("relatedStocks"):
        # A list of shares normally means "these shares", unless the headline says otherwise.
        summary = normalize(item.get("summary"))
        return bool(_SCOPE_RE.search(summary) and _STOP_RE.search(summary) and not _NARROW_RE.search(summary))
    return subject in _MARKET_SUBJECTS


def notice_from_item(item: Mapping[str, Any], blocks: Iterable[Mapping[str, Any]] = ()) -> NoticeText | None:
    published = parse_date(str(item.get("publishDate") or ""))
    index = str(item.get("disclosureIndex") or "").strip()
    if published is None or not index.isdigit():
        return None
    texts: list[str] = []
    rows: list[tuple[str, ...]] = []
    for block in blocks:
        if block.get("text"):
            texts.append(str(block["text"]))
        rows.extend(tuple(normalize(cell) for cell in row) for row in block.get("rows") or [])
    return NoticeText(
        id=index,
        published_at=published.astimezone(ISTANBUL_TZ),
        subject=normalize(item.get("subject")),
        summary=normalize(item.get("summary")),
        body=normalize("\n".join(texts)),
        rows=tuple(rows),
    )


def _clock(hours: str, minutes: str, seconds: str | None = None) -> time:
    try:
        return time(int(hours), int(minutes), int(seconds or 0))
    except ValueError as e:
        raise CalendarFormatError(f"geçersiz saat: {hours}:{minutes}") from e


def _on(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment, tzinfo=ISTANBUL_TZ)


def _read_breaker(notice: NoticeText) -> HaltReading:
    """Index circuit breaker. The end is in the table (since 2026) or in the follow-up text."""
    day = notice.published_at.date()
    start = _BREAKER_START_RE.search(notice.body)
    starts_at = _on(day, _clock(*start.groups())) if start else notice.published_at
    ends_at = None
    header = next((row for row in notice.rows if row and "ebdk bitişi" in row[-1]), None)
    if header is not None:
        for row in notice.rows:
            if row[0].startswith("sürekli işlem yöntemi uygulanan pay") and (end := re.fullmatch(_TIME, row[-1])):
                ends_at = _on(day, _clock(*end.groups()))
    elif resume := _BREAKER_RESUME_RE.search(notice.body):
        ends_at = _on(day, _clock(*resume.groups()))
    if ends_at is not None and not timedelta(0) < ends_at - starts_at <= timedelta(hours=9):
        raise CalendarFormatError("devre kesicinin bitişi başlangıcından önce")
    return HaltReading("circuit_breaker", starts_at, ends_at)


def _numeric_dates(text: str) -> str:
    """``08/02/2023`` → ``8 şubat 2023`` so that one set of patterns reads both spellings."""
    names = {number: name for name, number in reversed(TURKISH_MONTHS.items())}

    def spell(match: re.Match[str]) -> str:
        month = int(match[2])
        return f"{int(match[1])} {names[month]} {match[3]}" if 1 <= month <= 12 else match[0]

    return _NUMERIC_DATE_RE.sub(spell, text)


def _span(start: date, end: date, calendar: MarketCalendar) -> list[date]:
    days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    return [d for d in days if calendar.is_trading_day(d)]


def _read_stop(notice: NoticeText, text: str, calendar: MarketCalendar) -> NoticeReading:
    """A decision that stops or closes the whole equity market."""
    reading = NoticeReading()
    today = notice.published_at.date()

    # "… 9 Mart 2027 Salı seans yapılmayacaktır", "… yarım gün seans yapılacaktır"
    for day, status in session_sentences(text, loose=True).items():
        reading.days[day] = CalendarDay(status, "exchange_decision", "notice", notice.url)
    if reading.days:
        return reading

    first = _FROM_RE.search(text)
    start_day, start_time = today, None
    if first:
        start_day = _dates_in(first[0])[0]
        if first[5]:
            start_time = _clock(first[5], first[6], first[7])
    elif at := _FROM_TIME_RE.search(text):
        start_time = _clock(*at.groups())
    until = _UNTIL_RE.search(text)
    last_day = _dates_in(until[0])[0] if until else None
    if last_day is None and (count := _WORKDAYS_RE.search(text)):
        last_day = start_day
        for _ in range(int(count[1]) - 1):
            last_day = calendar.next_trading_day(last_day)

    if last_day is None and not first:
        # "Pay Piyasası 24 Aralık 2026 Perşembe günü kapalı olacaktır"
        named = sorted({d for d in _dates_in(text) if d >= today})
        if re.search(r"kapalı (?:olacak|kalacak|tutulacak)|işlem yapılmayacak", text):
            if not named or len(named) > 10:
                reading.unread = True
                return reading
            for day in named:
                reading.days[day] = CalendarDay("closed", "exchange_decision", "notice", notice.url)
            return reading
        if any(d > today for d in named):
            reading.unread = True
            return reading

    if re.search(r"ertelen", text):
        # A late opening: "seans saat 11:00'de başlayacaktır"
        times = [_clock(*t) for t in _AT_TIME_RE.findall(text)]
        if not times:
            reading.unread = True
            return reading
        begins = min(notice.published_at, _on(start_day, FULL_DAY.open)) if start_day == today else _on(start_day, time(9, 0))
        reading.halt = HaltReading("suspension", begins, _on(start_day, max(times)))
        return reading

    if last_day is not None and (last_day < start_day or (last_day - start_day).days > 60):
        reading.unread = True
        return reading

    cancelled = bool(_CANCEL_RE.search(text))
    if start_time is None and start_day > today:
        closed = _span(start_day, last_day or start_day, calendar)
        # "3 Mart'tan itibaren" without an end: the first day is certain, the rest is not.
        reading.unread = last_day is None and bool(first and first["open"])
    else:
        starts_at = _on(start_day, start_time) if start_time else notice.published_at
        if start_day == today or start_time:
            reading.halt = HaltReading("suspension", starts_at, None)
        closed = _span(start_day + timedelta(days=1), last_day, calendar) if last_day else []
        if cancelled:  # the day's trades never happened: it is no trading day in the price history
            closed.insert(0, start_day)
    for day in closed:
        reading.days[day] = CalendarDay("closed", "exchange_decision", "notice", notice.url)
    return reading


def read_notice(notice: NoticeText, calendar: MarketCalendar) -> NoticeReading:
    """What one exchange notice changes. Ordinary notices change nothing."""
    text = _numeric_dates(f"{notice.summary}. {notice.body}")
    breaker = _BREAKER_SUBJECT_RE.search(notice.subject) or _BREAKER_SUBJECT_RE.search(notice.summary)
    if breaker:
        try:
            return NoticeReading(halt=_read_breaker(notice))
        except CalendarFormatError:
            # The stop itself is certain, only its end is not.
            return NoticeReading(halt=HaltReading("circuit_breaker", notice.published_at, None), unread=True)
    reading = NoticeReading()
    if not _NARROW_RE.search(text) and _SCOPE_RE.search(text):
        try:
            if _STOP_RE.search(text):
                reading = _read_stop(notice, text, calendar)
            elif sentences := session_sentences(text, loose=True):
                for day, status in sentences.items():
                    reading.days[day] = CalendarDay(status, "exchange_decision", "notice", notice.url)
            elif _RESUME_RE.search(text) and (times := _AT_TIME_RE.findall(text)):
                named = _dates_in(text)
                reading.resumes_at = _on(named[0] if named else notice.published_at.date(), _clock(*times[0]))
        except CalendarFormatError:
            reading = NoticeReading(unread=True)
    if _CALENDAR_RE.search(notice.summary) or _CALENDAR_RE.search(notice.body[:600]):
        reading.refresh_table = True
    return reading
