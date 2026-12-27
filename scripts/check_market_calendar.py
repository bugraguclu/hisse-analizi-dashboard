#!/usr/bin/env python3
"""Control test: does the live site show what Borsa İstanbul has announced?

Looks at both ends itself — the exchange's holiday page and its KAP notices on one side, the
site's public ``/api/market/session`` on the other — and shares no code with the application,
so a bug (or an outage) in the application's own reading cannot hide from it. Standard library
only, Python 3.10+, read-only.

    python3 scripts/check_market_calendar.py https://hisse.example.com

Exit code 0: in step; 1: something official is missing on the site; 2: a source did not
answer, nothing can be said. ``scripts/watchdog.py`` runs the same checks from cron.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any

ISTANBUL = timezone(timedelta(hours=3))
HOLIDAY_PAGE = "https://www.borsaistanbul.com/resmi-tatil-gunleri"
KAP_LIST = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
KAP_NOTICE = "https://www.kap.org.tr/tr/Bildirim/{}"
USER_AGENT = "takvim-kontrol/1.0"
TIMEOUT = 20.0
#: The application gets this long to show a notice.
NOTICE_GRACE = timedelta(minutes=5)

MONTHS = {
    name: number
    for number, name in enumerate(
        ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık"), 1
    )
}
#: Closed every year by law. While the page has no table for a year yet (the exchange publishes
#: the next one as a PDF first), these days can still be checked.
FIXED_HOLIDAYS = ((1, 1), (4, 23), (5, 1), (5, 19), (7, 15), (8, 30), (10, 29))
_DATES_RE = re.compile(r"(\d{1,2}(?:\s*-\s*\d{1,2})*)\s+(" + "|".join(MONTHS) + ")")


class SourceError(Exception):
    """A source did not answer, or not in a readable form."""


def lower(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").replace("İ", "i").replace("I", "ı").lower()).strip()


# ---------------------------------------------------------------------------
# The three sources
# ---------------------------------------------------------------------------


def fetch(url: str, body: Any = None) -> str:
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers.update({"Content-Type": "application/json", "Referer": "https://www.kap.org.tr/tr/"})
    try:
        request = urllib.request.Request(url, data=data, headers=headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.read(20_000_000).decode("utf-8", errors="replace")
    except Exception as e:
        raise SourceError(f"{url.split('/')[2]}: {type(e).__name__}") from None


def fetch_json(url: str, body: Any = None) -> Any:
    try:
        return json.loads(fetch(url, body))
    except ValueError:
        raise SourceError(f"{url.split('/')[2]}: beklenmeyen yanıt") from None


def fetch_session(site: str) -> Mapping[str, Any]:
    session = fetch_json(site.rstrip("/") + "/api/market/session")
    if not isinstance(session, dict) or "days" not in session:
        raise SourceError("site: beklenmeyen yanıt")
    return session


def fetch_notices(now: datetime) -> list[Mapping[str, Any]]:
    today = now.astimezone(ISTANBUL).date()
    rows = fetch_json(KAP_LIST, {
        "fromDate": (today - timedelta(days=1)).isoformat(), "toDate": today.isoformat(),
        "mkkMemberOidList": [], "subjectList": [],
    })
    if not isinstance(rows, list):
        raise SourceError("KAP: beklenmeyen yanıt")
    return [row for row in rows if isinstance(row, dict)]


class _Rows(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._cell = False

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self.rows[-1].append("")
            self._cell = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th"):
            self._cell = False

    def handle_data(self, data: str) -> None:
        if self._cell and self.rows and self.rows[-1]:
            self.rows[-1][-1] += data


def official_days(html: str) -> dict[int, dict[str, str]]:
    """``{2026: {"2026-01-01": "closed", …}}`` from the exchange's page."""
    parser = _Rows()
    parser.feed(html)
    years: dict[int, dict[str, str]] = {}
    for row in parser.rows:
        cells = [lower(cell) for cell in row]
        year = re.search(r"\b(20\d{2})\b", cells[0]) if len(cells) == 3 else None
        if year is None:
            continue
        for numbers, month in _DATES_RE.findall(cells[0]):
            for number in re.findall(r"\d+", numbers):
                day = date(int(year[1]), MONTHS[month], int(number))
                status = "closed" if "kapalı" in cells[2] else "half"
                years.setdefault(day.year, {})[day.isoformat()] = status
    if not years:
        raise SourceError("borsaistanbul.com: tatil tablosu okunamadı")
    return years


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------

WORDS = {"open": "açık", "half": "yarım gün", "closed": "kapalı"}


def compare_days(official: Mapping[int, Mapping[str, str]], session: Mapping[str, Any], today: date) -> list[str]:
    """Weekdays from today on: the official table against the site's days."""
    problems = []
    shown = {row["date"]: row for row in session.get("days") or []}
    last = today + timedelta(days=390)
    for year in (today.year, today.year + 1):
        table = official.get(year)
        if table is None:
            if year in (session.get("years") or []):
                for month, number in FIXED_HOLIDAYS:
                    when = date(year, month, number)
                    if today <= when <= last and when.weekday() < 5 and when.isoformat() not in shown:
                        problems.append(f"{when:%d.%m.%Y}: her yıl resmî tatil, sitede açık")
            continue
        if year not in (session.get("years") or []):
            problems.append(f"{year} resmî tatil tablosu sitede yok")
            continue
        for day in sorted(set(table) | {d for d in shown if d.startswith(str(year))}):
            when = date.fromisoformat(day)
            row = shown.get(day) or {}
            ours, theirs = row.get("status", "open"), table.get(day, "open")
            # A later decision on KAP may differ from the yearly table; the notices are compared below.
            if not today <= when <= last or when.weekday() >= 5 or ours == theirs or row.get("source") == "notice":
                continue
            problems.append(f"{when:%d.%m.%Y}: Borsa İstanbul'da {WORDS[theirs]}, sitede {WORDS.get(ours, ours)}")
    return problems


def concerns_everyone(row: Mapping[str, Any]) -> bool:
    """A notice in which the exchange speaks to the whole market. Deliberately generous: the
    application records every one of these, also those that turn out to change nothing."""
    if not lower(row.get("kapTitle")).startswith("borsa istanbul") or row.get("relatedStocks"):
        return False
    subject, summary = lower(row.get("subject")), lower(row.get("summary"))
    if "endekse bağlı devre kesici" in subject + summary or "ebdk" in subject:
        return True
    return subject.startswith("borsa istanbul a.ş. duyurusu")


def published_at(row: Mapping[str, Any]) -> datetime | None:
    match = re.match(r"(\d{2})\.(\d{2})\.(\d{2,4}) (\d{2}):(\d{2})", str(row.get("publishDate") or ""))
    if not match:
        return None
    day, month, year, hour, minute = map(int, match.groups())
    return datetime(year + 2000 if year < 100 else year, month, day, hour, minute, tzinfo=ISTANBUL)


def compare_notices(rows: Iterable[Mapping[str, Any]], session: Mapping[str, Any], now: datetime) -> list[str]:
    problems = []
    seen = {str(i) for i in session.get("seen_notices") or []}
    halts = [datetime.fromisoformat(h["starts_at"]).astimezone(ISTANBUL).date() for h in session.get("halts") or []]
    for row in rows:
        index, moment = str(row.get("disclosureIndex")), published_at(row)
        if not concerns_everyone(row) or (moment and now - moment < NOTICE_GRACE):
            continue
        text = str(row.get("summary") or row.get("subject") or "").strip()[:120]
        if index not in seen:
            problems.append(f"Borsa İstanbul duyurusu siteye işlenmedi: {text} ({KAP_NOTICE.format(index)})")
        elif "ebdk" in lower(row.get("subject")) and moment and moment.date() not in halts:
            problems.append(f"devre kesici sitede görünmüyor: {KAP_NOTICE.format(index)}")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not argv[1].startswith(("http://", "https://")):
        print("Kullanım: check_market_calendar.py https://site-adresi", file=sys.stderr)
        return 2
    now = datetime.now(ISTANBUL)
    problems: list[str] = []
    silent: list[str] = []
    try:
        session = fetch_session(argv[1])
    except SourceError as e:
        print(f"OKUNAMADI  {e}")
        return 2
    for check in (
        lambda: compare_days(official_days(fetch(HOLIDAY_PAGE)), session, now.date()),
        lambda: compare_notices(fetch_notices(now), session, now),
    ):
        try:
            problems += check()
        except SourceError as e:
            silent.append(str(e))
    for problem in problems:
        print(f"SORUN      {problem}")
    for source in silent:
        print(f"OKUNAMADI  {source}")
    if not problems and not silent:
        print(f"TAMAM      site, Borsa İstanbul ile aynı ({session['phase']}, {now:%d.%m.%Y %H:%M})")
    return 1 if problems else 2 if silent else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
