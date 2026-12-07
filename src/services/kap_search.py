"""Full-text search over KAP disclosure texts (title, KAP summary, full text + PDFs).

PostgreSQL keeps ``normalized_events.search_tsv`` (migration 028): the texts folded by
``fold_tr`` (lower case, Turkish diacritics removed) and split by the ``simple`` parser,
weighted title A > summary B > body C. Queries are folded the same way here
(:func:`event_service.fold_turkish`), so "Alım", "ALIM" and "alim" all match.

Turkish is agglutinative ("alım", "alımı", "alımına"), and ``simple`` does not stem, so
terms of 3+ characters match as prefixes (``alim:*``); shorter terms and stop words would
match half the archive and are dropped or matched exactly.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import NormalizedEvent
from src.db.repository import NormalizedEventRepository
from src.services.event_service import fold_turkish

MAX_TERMS = 8
MIN_PREFIX_LENGTH = 3
SNIPPET_CHARS = 280

# Folded Turkish function words that carry no meaning in a disclosure search.
STOP_WORDS = frozenset(
    {
        "ve", "ile", "veya", "ya", "da", "de", "ki", "mi", "bu", "bir", "icin", "gibi",
        "olan", "olarak", "hakkinda", "ilgili", "ait", "en", "cok", "her", "ne", "nasil", "hangi",
    }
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


def build_terms(query: str, match: Match = "all") -> SearchTerms | None:
    """Folded search terms and their ``to_tsquery`` text; None when nothing usable is left.

    Only ``[a-z0-9]`` (and dots between digits) survives the folding, so the tsquery can
    never carry operators or quotes from the user's text.
    """
    terms: list[str] = []
    for token in _TOKEN_RE.findall(fold_turkish(query or "")):
        if token in STOP_WORDS or token in terms:
            continue
        if len(token) < 2 and not token.isdigit():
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


def snippet(text: str | None, terms: Sequence[str], width: int = SNIPPET_CHARS) -> str | None:
    """About ``width`` characters of ``text`` around the first word starting with a term
    (folded comparison, original spelling returned); None when no term occurs."""
    if not text or not terms:
        return None
    folded: list[str] = []
    origin: list[int] = []  # folded position -> original index
    for index, char in enumerate(text):
        for piece in _fold_char(char):
            folded.append(piece)
            origin.append(index)
    haystack = "".join(folded)
    # Like the SQL query: 3+ characters match as a word prefix, shorter terms whole words.
    alternatives = [
        re.escape(term) if len(term) >= MIN_PREFIX_LENGTH else re.escape(term) + r"(?![a-z0-9])" for term in terms
    ]
    pattern = re.compile(r"(?<![a-z0-9])(?:" + "|".join(alternatives) + ")")
    found = pattern.search(haystack)
    if found is None:
        return None
    hit = origin[found.start()]
    start = max(0, hit - width // 3)
    end = min(len(text), start + width)
    start = max(0, min(start, end - width))
    # Cut at word boundaries where possible.
    if start > 0:
        space = text.find(" ", start, hit)
        start = space + 1 if space != -1 else start
    if end < len(text):
        space = text.rfind(" ", hit, end)
        end = space if space > hit else end
    piece = re.sub(r"\s+", " ", text[start:end]).strip()
    return ("…" if start > 0 else "") + piece + ("…" if end < len(text) else "")


async def search_disclosures(
    session: AsyncSession,
    terms: SearchTerms,
    *,
    since: datetime,
    until: datetime,
    tickers: Sequence[str] = (),
    sort: Literal["relevance", "newest"] = "relevance",
    limit: int = 10,
) -> list[SearchHit]:
    """Matching disclosures (one per KAP disclosure) with a snippet around the first hit."""
    rows = await NormalizedEventRepository(session).search(
        terms.tsquery, since=since, until=until, tickers=tickers, sort=sort, limit=limit
    )
    hits: list[SearchHit] = []
    for event, rank in rows:
        text = snippet(event.body_text, terms.terms) or snippet(event.excerpt, terms.terms)
        hits.append(SearchHit(event=event, rank=rank, snippet=text))
    return hits
