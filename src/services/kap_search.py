"""Full-text search over KAP disclosure texts (title, KAP summary, full text + PDFs).

PostgreSQL keeps ``normalized_events.search_tsv`` (migration 028): the texts folded by
``fold_tr`` (lower case, Turkish diacritics removed) and split by the ``simple`` parser,
weighted title A > summary B > body C. Queries are folded the same way here
(:func:`event_service.fold_turkish`), so "Alım", "ALIM" and "alim" all match.

Turkish is agglutinative ("alım", "alımı", "alımına"), and ``simple`` does not stem, so
terms of 3+ characters match as prefixes (``alim:*``); shorter terms and stop words would
match half the archive and are dropped or matched exactly. Query words also lose their
common inflection endings (:func:`stem`), so "imzalandı" finds "imzalanması" too.

A disclosure that concerns many companies at once (an SPK or Borsa İstanbul list) is a
market-wide notice: results keep those apart, and rows are grouped by company so one
company's repeated filings cannot crowd the others out.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import NormalizedEvent
from src.db.repository import NormalizedEventRepository, SearchCandidate
from src.services.event_service import fold_turkish

MAX_TERMS = 8
MIN_PREFIX_LENGTH = 3
MIN_STEM_LENGTH = 4
SNIPPET_CHARS = 280
#: A disclosure concerning more companies than this is a market-wide notice.
MARKET_WIDE_COMPANIES = 10
MAX_MARKET_WIDE = 3

# Folded words that carry no meaning in a disclosure search: function words, question
# words, and verbs every disclosure uses ("aldı", "açıkladı"), which would otherwise make
# "sipariş aldı" require the literal "aldı" next to "sipariş".
STOP_WORDS = frozenset(
    {
        "ve", "ile", "veya", "ya", "da", "de", "ki", "mi", "mu", "bu", "su", "o", "bir", "icin", "gibi",
        "olan", "olarak", "hakkinda", "ilgili", "ait", "en", "cok", "her", "ne", "nasil", "hangi", "kim",
        "kimler", "var", "son", "sirket", "sirketler", "sirketi", "sirketin", "hisse", "hisseler",
        "aldi", "aldigi", "aldig", "yapti", "yaptigi", "yaptig", "yapan", "yapmis", "etti", "ettigi", "ettig",
        "eden", "oldu", "oldugu", "oldug", "verdi", "verdigi", "verdig", "veren", "acikladi", "acikladigi",
        "aciklad", "aciklayan", "duyurdu", "duyurdugu", "duyurd", "duyuran", "bildirdi", "bildirdigi", "bildird",
        "bildiren", "bahseden", "gecen", "gectigi",
    }
)  # fmt: skip
STOP_WORDS = STOP_WORDS - {"su"}  # "şu" folds to "su" (water): kept as a search word

# Common Turkish inflection endings, folded, longest first. Stripping them only shortens
# the prefix a term matches with, so it can widen a search but never lose a hit.
_SUFFIXES = (
    "mistir", "mustur", "maktadir", "mektedir", "acaktir", "ecektir", "lerinin", "larinin",
    "sinin", "sunun", "sinde", "sunda", "sindan", "sinden", "lerin", "larin", "leri", "lari",
    "acak", "ecek", "iyor", "uyor", "masi", "mesi", "mis", "mus", "dir", "dur", "tir", "tur",
    "ler", "lar", "nin", "nun", "nda", "nde", "dan", "den", "tan", "ten", "mak", "mek",
    "di", "du", "ti", "tu", "si", "su", "ni", "nu", "yi", "yu", "ya", "ye", "ma", "me", "da", "de",
    "in", "un", "i", "u", "a", "e",
)  # fmt: skip

# Dotted numbers ("1.250.000", "808.147") stay one token, as PostgreSQL's parser keeps them.
_TOKEN_RE = re.compile(r"[0-9]+(?:\.[0-9]+)+|[a-z0-9]+")

Match = Literal["all", "any"]


@dataclass(frozen=True)
class SearchTerms:
    terms: tuple[str, ...]
    tsquery: str


@dataclass(frozen=True)
class SearchHit:
    event: NormalizedEvent
    rank: float
    snippet: str | None


@dataclass(frozen=True)
class SearchResult:
    """Company disclosures (at most ``per_company`` per company, best first) and, apart,
    market-wide notices; totals count every match scanned."""

    hits: list[SearchHit]
    market_wide: list[SearchHit]
    market_wide_total: int
    total: int  # matching disclosures, market-wide notices aside
    companies: int
    #: Further matches of companies in ``hits``, and match counts of companies left out
    #: whose title or KAP summary matches.
    more_by_ticker: dict[str, int] = field(default_factory=dict)
    other_companies: dict[str, int] = field(default_factory=dict)
    #: Companies left out that match only somewhere in a long text (mostly reports).
    other_text_only: int = 0


_VOWELS = frozenset("aeiou")
# "-lık" softens to "-lığ-" before a vowel ("ortaklık", "ortaklığı"): the prefix stops before that letter.
_SOFTENING_RE = re.compile(r"(?<=[a-z]{3}l[iu])[kg]$")


#: Words in nearly every disclosure: a stem that is their prefix ("iliski" of "iliskisi")
#: would match them all, so such a term keeps its own form.
_PREFIX_TRAPS = ("iliskin", "ilgili", "hakkinda", "istinaden")


def stem(term: str) -> str:
    """``term`` without up to two inflection endings ("imzalanmasi" → "imzalan",
    "anlasmalari" → "anlas"), never shorter than :data:`MIN_STEM_LENGTH`; numbers and short
    words are kept as they are."""
    if not term.isalpha():
        return term
    word = term
    for round_no in range(2):
        for suffix in _SUFFIXES:
            rest = term[: -len(suffix)]
            if not term.endswith(suffix) or len(rest) < MIN_STEM_LENGTH:
                continue
            if round_no and len(suffix) == 1:
                continue  # "hisse-ler" → "hisse", not "hiss"
            # "s", "y", "n" open an ending only after a vowel ("ihale-si"), and a 4-letter
            # rest is more often a word of its own ("satı-şı" is "satış-ı", "sana-yi" is
            # "sanayi"): those fall through to the single vowel.
            if suffix[0] in "syn" and (rest[-1] not in _VOWELS or len(rest) < MIN_STEM_LENGTH + 1):
                continue
            term = rest
            break
        else:
            break
    if term != word and any(trap.startswith(term) and not trap.startswith(word) for trap in _PREFIX_TRAPS):
        return word
    return term


def build_terms(query: str, match: Match = "all") -> SearchTerms | None:
    """Folded, stemmed search terms and their ``to_tsquery`` text; None when nothing usable
    is left.

    Only ``[a-z0-9]`` (and dots between digits) survives the folding, so the tsquery can
    never carry operators or quotes from the user's text.
    """
    terms: list[str] = []
    for token in _TOKEN_RE.findall(fold_turkish(query or "")):
        if token in STOP_WORDS:
            continue
        if len(token) < 2 and not token.isdigit():
            continue
        token = _SOFTENING_RE.sub("", stem(token))
        if token in STOP_WORDS or token in terms:
            continue
        terms.append(token)
        if len(terms) == MAX_TERMS:
            break
    if not terms:
        return None
    parts = [f"{term}:*" if len(term) >= MIN_PREFIX_LENGTH else term for term in terms]
    return SearchTerms(terms=tuple(terms), tsquery=(" | " if match == "any" else " & ").join(parts))


def _fold_char(char: str) -> str:
    """One character folded like :func:`fold_turkish` ("İ"/"I" → "i", the combining dot
    dropped), without its whitespace collapse, so folded offsets map back to the text."""
    return " " if char.isspace() else fold_turkish(char)


def _match_starts(text: str, terms: Sequence[str]) -> list[int]:
    """Original indices of the words of ``text`` that start with a term (folded comparison;
    like the SQL query, 3+ characters match as a word prefix, shorter terms whole words)."""
    if not text or not terms:
        return []
    folded: list[str] = []
    origin: list[int] = []  # folded position -> original index
    for index, char in enumerate(text):
        for piece in _fold_char(char):
            folded.append(piece)
            origin.append(index)
    alternatives = [
        re.escape(term) if len(term) >= MIN_PREFIX_LENGTH else re.escape(term) + r"(?![a-z0-9])" for term in terms
    ]
    pattern = re.compile(r"(?<![a-z0-9])(?:" + "|".join(alternatives) + ")")
    return [origin[found.start()] for found in pattern.finditer("".join(folded))]


def _window(text: str, hit: int, width: int) -> tuple[int, int]:
    """About ``width`` characters around ``hit``, cut at word boundaries where possible."""
    start = max(0, hit - width // 3)
    end = min(len(text), start + width)
    start = max(0, min(start, end - width))
    if start > 0:
        space = text.find(" ", start, hit)
        start = space + 1 if space != -1 else start
    if end < len(text):
        space = text.rfind(" ", hit, end)
        end = space if space > hit else end
    return start, end


def _piece(text: str, start: int, end: int) -> str:
    piece = re.sub(r"\s+", " ", text[start:end]).strip()
    return ("…" if start > 0 else "") + piece + ("…" if end < len(text) else "")


def snippet(text: str | None, terms: Sequence[str], width: int = SNIPPET_CHARS) -> str | None:
    """About ``width`` characters of ``text`` around the first word starting with a term
    (folded comparison, original spelling returned); None when no term occurs."""
    starts = _match_starts(text or "", terms)
    if not starts:
        return None
    assert text is not None
    return _piece(text, *_window(text, starts[0], width))


def passages(text: str | None, terms: Sequence[str], *, width: int = 700, limit: int = 4) -> list[str]:
    """Up to ``limit`` non-overlapping pieces of ``text`` around words starting with a term,
    in text order, for disclosures too long to show whole."""
    found: list[str] = []
    covered = -1
    for hit in _match_starts(text or "", terms):
        if hit < covered:
            continue
        assert text is not None
        start, end = _window(text, hit, width)
        start = max(start, covered)
        found.append(_piece(text, start, end))
        covered = end
        if len(found) == limit:
            break
    return found


async def search_disclosures(
    session: AsyncSession,
    terms: SearchTerms,
    *,
    since: datetime,
    until: datetime,
    tickers: Sequence[str] = (),
    sort: Literal["relevance", "newest"] = "relevance",
    limit: int = 10,
    per_company: int = 2,
) -> SearchResult:
    """Matching disclosures with a snippet around the first hit: at most ``per_company`` per
    company (so one company's repeated filings leave room for the others) and, apart, up
    to :data:`MAX_MARKET_WIDE` market-wide notices; counts cover every match."""
    repo = NormalizedEventRepository(session)
    found = await repo.search_grouped(
        terms.tsquery,
        since=since,
        until=until,
        tickers=tickers,
        sort=sort,
        limit=limit,
        per_company=per_company,
        market_wide_companies=MARKET_WIDE_COMPANIES,
        max_market_wide=MAX_MARKET_WIDE,
    )
    chosen = [*found.hits, *found.market_wide]
    events = {event.id: event for event in await repo.get_with_text([c.id for c in chosen])}

    def hits(candidates: Sequence[SearchCandidate]) -> list[SearchHit]:
        out = []
        for candidate in candidates:
            event = events.get(candidate.id)
            if event is None:
                continue
            text = snippet(event.body_text, terms.terms) or snippet(event.excerpt, terms.terms)
            out.append(SearchHit(event=event, rank=candidate.rank, snippet=text))
        return out

    shown: dict[str, int] = {}
    for candidate in found.hits:
        shown[candidate.ticker] = shown.get(candidate.ticker, 0) + 1
    return SearchResult(
        hits=hits(found.hits),
        market_wide=hits(found.market_wide),
        market_wide_total=found.market_wide_total,
        total=sum(found.per_ticker.values()),
        companies=len(found.per_ticker),
        more_by_ticker={t: n - shown[t] for t, n in found.per_ticker.items() if t in shown and n > shown[t]},
        other_companies={
            t: n for t, n in found.per_ticker.items() if t not in shown and t in found.headline_tickers
        },
        other_text_only=sum(1 for t in found.per_ticker if t not in shown and t not in found.headline_tickers),
    )