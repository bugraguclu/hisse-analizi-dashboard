import uuid
from collections.abc import AsyncIterator, Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal, Protocol

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Row,
    Select,
    String,
    and_,
    case,
    cast,
    delete,
    distinct,
    exists,
    func,
    literal,
    literal_column,
    null,
    or_,
    select,
    true,
    union_all,
    update,
)
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, defer, selectinload

from src.core.enums import (
    SEVERITY_RANK,
    EventCategory,
    EventType,
    NotificationProvider,
    NotificationStatus,
    OutboxStatus,
    PriceInterval,
    Severity,
)
from src.core.time import utcnow
from src.db.models import (
    AuditLog,
    Company,
    EventOutbox,
    FinancialRatio,
    FinancialStatement,
    NormalizedEvent,
    Notification,
    NotificationRule,
    PollingState,
    PriceBar,
    RawEvent,
    Source,
)

_MAX_ERROR_LENGTH = 2000


def _truncate_error(error: str) -> str:
    return error if len(error) <= _MAX_ERROR_LENGTH else error[: _MAX_ERROR_LENGTH - 1] + "…"


def escape_like(term: str, escape_char: str = "\\") -> str:
    """Escape LIKE/ILIKE wildcards so user input is matched literally."""
    return (
        term.replace(escape_char, escape_char * 2)
        .replace("%", f"{escape_char}%")
        .replace("_", f"{escape_char}_")
    )


class CompanyRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_ticker(self, ticker: str) -> Company | None:
        result = await self.session.execute(select(Company).where(Company.ticker == ticker))
        return result.scalar_one_or_none()

    async def get_all(self, tier: str | None = "core", *, include_inactive: bool = False) -> Sequence[Company]:
        """Companies ordered by ticker; ``tier`` ``core`` (default, BIST 100) / ``universe`` / ``None`` = all tiers."""
        q = select(Company).order_by(Company.ticker)
        if not include_inactive:
            q = q.where(Company.is_active.is_(True))
        if tier:
            q = q.where(Company.tracking_tier == tier)
        result = await self.session.execute(q)
        return result.scalars().all()

    async def upsert(self, **kwargs: Any) -> Company:
        """Atomic upsert using ON CONFLICT on ticker."""
        stmt = (
            pg_insert(Company)
            .values(**kwargs)
            .on_conflict_do_update(
                index_elements=["ticker"],
                set_={**{k: v for k, v in kwargs.items() if k != "ticker"}, "updated_at": func.now()},
            )
            .returning(Company)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()


class SourceRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_code(self, code: str) -> Source | None:
        result = await self.session.execute(select(Source).where(Source.code == code))
        return result.scalar_one_or_none()

    async def get_enabled(self) -> Sequence[Source]:
        result = await self.session.execute(select(Source).where(Source.enabled.is_(True)))
        return result.scalars().all()

    async def get_all(self) -> Sequence[Source]:
        result = await self.session.execute(select(Source).order_by(Source.code))
        return result.scalars().all()

    async def upsert(self, *, keep_existing: Iterable[str] = (), **kwargs: Any) -> Source:
        """Atomic upsert using ON CONFLICT on code.

        ``keep_existing`` names columns that are only set on insert, so operator-tuned
        values (e.g. ``poll_interval_seconds``) survive a re-seed.
        """
        preserved = {"code", *keep_existing}
        stmt = (
            pg_insert(Source)
            .values(**kwargs)
            .on_conflict_do_update(
                index_elements=["code"],
                set_={**{k: v for k, v in kwargs.items() if k not in preserved}, "updated_at": func.now()},
            )
            .returning(Source)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()


class PollingStateRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_source_id(self, source_id: uuid.UUID) -> PollingState | None:
        result = await self.session.execute(
            select(PollingState).where(PollingState.source_id == source_id)
        )
        return result.scalar_one_or_none()

    async def upsert(self, source_id: uuid.UUID) -> PollingState:
        """Create the polling state row if missing (idempotent) and return it."""
        stmt = pg_insert(PollingState).values(source_id=source_id).on_conflict_do_nothing(index_elements=["source_id"])
        await self.session.execute(stmt)
        result = await self.session.execute(
            select(PollingState).where(PollingState.source_id == source_id)
        )
        return result.scalar_one()

    async def update_success(
        self,
        source_id: uuid.UUID,
        last_seen_external_id: str | None = None,
        last_seen_published_at: datetime | None = None,
        warning: str | None = None,
    ) -> None:
        """Record a successful cycle; ``warning`` keeps a note about partial failures."""
        now = utcnow()
        values: dict[str, Any] = {
            "last_success_at": now,
            "last_attempt_at": now,
            "consecutive_failures": 0,
            "last_error": _truncate_error(warning) if warning else None,
        }
        if last_seen_external_id is not None:
            values["last_seen_external_id"] = last_seen_external_id
        if last_seen_published_at is not None:
            values["last_seen_published_at"] = last_seen_published_at
        await self.session.execute(
            update(PollingState).where(PollingState.source_id == source_id).values(**values)
        )

    async def update_failure(self, source_id: uuid.UUID, error: str) -> None:
        await self.session.execute(
            update(PollingState)
            .where(PollingState.source_id == source_id)
            .values(
                last_attempt_at=utcnow(),
                consecutive_failures=PollingState.consecutive_failures + 1,
                last_error=_truncate_error(error),
            )
        )

    async def get_all(self) -> Sequence[PollingState]:
        result = await self.session.execute(
            select(PollingState).order_by(PollingState.updated_at.desc())
        )
        return result.scalars().all()


class RawEventRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def insert_if_not_exists(self, **kwargs: Any) -> RawEvent | None:
        """Atomic dedup insert using ON CONFLICT DO NOTHING on (source_id, company_id, content_hash)."""
        stmt = (
            pg_insert(RawEvent)
            .values(**kwargs)
            .on_conflict_do_nothing(constraint="uq_raw_events_source_company_hash")
            .returning(RawEvent)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()


EventSort = Literal["newest", "oldest", "severity", "ticker"]
EVENT_SORTS: tuple[EventSort, ...] = ("newest", "oldest", "severity", "ticker")
EventFacet = Literal["category", "severity", "ticker"]


@dataclass(frozen=True)
class EventFilters:
    """/events filters. ``ticker`` / ``tickers`` are exact matches; ``search`` is a
    case-insensitive substring match on the title (form name), the KAP summary and the
    company name plus a ticker prefix match; the category/severity sequences match any
    of their values."""

    source_code: str | None = None
    event_type: EventType | None = None
    ticker: str | None = None
    tickers: Sequence[str] = ()
    categories: Sequence[EventCategory] = ()
    severities: Sequence[Severity] = ()
    since: datetime | None = None
    until: datetime | None = None
    search: str | None = None

    def clauses(self, *, ignore: Collection[EventFacet] = ()) -> list[ColumnElement[bool]]:
        """WHERE clauses; ``ignore`` drops those facets' own filters (faceted counts)."""
        clauses: list[ColumnElement[bool]] = []
        if self.source_code:
            clauses.append(NormalizedEvent.source_code == self.source_code)
        if self.event_type is not None:
            clauses.append(NormalizedEvent.event_type == self.event_type)
        if self.ticker and "ticker" not in ignore:
            clauses.append(Company.ticker == self.ticker.strip().upper())
        tickers = sorted({t.strip().upper() for t in self.tickers if t and t.strip()})
        if tickers and "ticker" not in ignore:
            clauses.append(Company.ticker.in_(tickers))
        if self.categories and "category" not in ignore:
            clauses.append(self.category_clause())
        if self.severities and "severity" not in ignore:
            clauses.append(self.severity_clause())
        if self.since is not None:
            clauses.append(NormalizedEvent.published_at >= self.since)
        if self.until is not None:
            clauses.append(NormalizedEvent.published_at <= self.until)
        term = (self.search or "").strip()
        if term:
            contains = f"%{escape_like(fold_search_text(term))}%"
            clauses.append(
                or_(
                    folded_text(NormalizedEvent.title).like(contains, escape="\\"),
                    folded_text(NormalizedEvent.excerpt).like(contains, escape="\\"),
                    folded_text(Company.display_name).like(contains, escape="\\"),
                    Company.ticker.like(f"{escape_like(term.upper())}%", escape="\\"),
                )
            )
        return clauses

    def category_clause(self) -> ColumnElement[bool]:
        return NormalizedEvent.category.in_(list(self.categories)) if self.categories else true()

    def severity_clause(self) -> ColumnElement[bool]:
        return NormalizedEvent.severity.in_(list(self.severities)) if self.severities else true()


# Search ignores case and Turkish diacritics ("temettu" finds "Temettü", "is bankasi"
# finds "İş Bankası"): both sides are lower-cased and folded to ASCII the same way.
_FOLD_FROM = "çğıöşüâîû"
_FOLD_TO = "cgiosuaiu"
_FOLD_TABLE = str.maketrans(_FOLD_FROM, _FOLD_TO)


def fold_search_text(text: str) -> str:
    lowered = text.replace("İ", "i").replace("I", "ı").lower().replace("\u0307", "")
    return " ".join(lowered.translate(_FOLD_TABLE).split())


def folded_text(column: Any) -> ColumnElement[str]:
    """SQL counterpart of :func:`fold_search_text` (PostgreSQL ``lower`` maps "İ"/"I" to "i")."""
    return func.translate(func.replace(func.lower(column), "\u0307", ""), _FOLD_FROM, _FOLD_TO)


def disclosure_key() -> ColumnElement[str]:
    """One KAP disclosure = one row per concerned company, all sharing the disclosure URL."""
    return func.coalesce(NormalizedEvent.event_url, cast(NormalizedEvent.id, String))


def disclosure_hash() -> ColumnElement[int]:
    """64-bit hash of :func:`disclosure_key`, for grouping and counting. Sorting the URLs
    themselves uses the database collation and spills to disk: on 120k rows a page took
    ~1.7 s instead of ~0.1 s. (Two of a million disclosures colliding: odds ~1 in 10^7.)"""
    return func.hashtextextended(disclosure_key(), 0, type_=BigInteger)


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def severity_rank() -> ColumnElement[int]:
    return case(*((NormalizedEvent.severity == sev, rank) for sev, rank in SEVERITY_RANK.items()), else_=0)


#: First index window read for a "newest" page: rows per wanted disclosure, and at least this many.
WINDOW_ROWS_PER_DISCLOSURE = 4
WINDOW_MIN_ROWS = 200
WINDOW_GROWTH = 8


def build_event_window_query(filters: EventFilters | None, *, rows: int) -> Select[tuple[str, datetime]]:
    """The newest ``rows`` matching company rows — an index range scan, not a table scan."""
    return (
        select(disclosure_key(), NormalizedEvent.published_at)
        .select_from(NormalizedEvent)
        .join(NormalizedEvent.company)
        .where(*(filters or EventFilters()).clauses())
        .order_by(NormalizedEvent.published_at.desc())
        .limit(rows)
    )


def newest_page_keys(window: Sequence[tuple[str, datetime]], wanted: int, *, complete: bool) -> list[str] | None:
    """Disclosure keys that must contain the ``wanted`` newest disclosures of a window.

    ``window`` runs newest first. Unless it is ``complete`` (every matching row), its LIMIT
    may have cut off rows sharing the last timestamp, so only strictly newer rows count and
    ``None`` means they hold fewer than ``wanted`` disclosures: read a larger window. Ties
    with the last wanted disclosure are included; the page query orders them.
    """
    newest: dict[str, datetime] = {}
    for key, published_at in window:
        if not complete and published_at <= window[-1][1]:
            break
        newest.setdefault(key, published_at)  # first occurrence = the disclosure's latest row
    if len(newest) < wanted:
        return list(newest) if complete else None
    cutoff = list(newest.values())[wanted - 1]
    return [key for key, published_at in newest.items() if published_at >= cutoff]


def build_event_page_query(
    filters: EventFilters | None = None,
    *,
    sort: EventSort = "newest",
    limit: int = 50,
    offset: int = 0,
    keys: Sequence[str] | None = None,
) -> Select[tuple[uuid.UUID]]:
    """Ids of one page of disclosures (the per-company rows of a disclosure collapsed into
    one group; its representative is the row of the alphabetically first matching ticker).
    ``id`` is the final tie-breaker so offset pagination never skips or repeats rows.
    ``keys`` restricts the page to known disclosures (:func:`newest_page_keys`)."""
    restrict: list[ColumnElement[bool]] = []
    if keys is not None:
        # Spelled per column so both sides use an index (a key is a URL, or the row id without one).
        ids = [uuid.UUID(key) for key in keys if _is_uuid(key)]
        restrict.append(
            or_(
                NormalizedEvent.event_url.in_([key for key in keys if not _is_uuid(key)]),
                and_(NormalizedEvent.event_url.is_(None), NormalizedEvent.id.in_(ids)),
            )
        )
    groups = (
        select(
            array_agg(aggregate_order_by(NormalizedEvent.id, Company.ticker, NormalizedEvent.id))[1].label("rep_id"),
            func.max(NormalizedEvent.published_at).label("published_at"),
            func.max(severity_rank()).label("severity_rank"),
            func.min(Company.ticker).label("first_ticker"),
        )
        .select_from(NormalizedEvent)
        .join(NormalizedEvent.company)
        .where(*(filters or EventFilters()).clauses(), *restrict)
        .group_by(disclosure_hash())
        .subquery("disclosures")
    )
    newest = (groups.c.published_at.desc(), groups.c.rep_id.desc())
    order_by = {
        "newest": newest,
        "oldest": (groups.c.published_at.asc(), groups.c.rep_id.asc()),
        "severity": (groups.c.severity_rank.desc(), *newest),
        "ticker": (groups.c.first_ticker.asc(), *newest),
    }[sort]
    return select(groups.c.rep_id).order_by(*order_by).limit(limit).offset(offset)


def build_event_count_query(filters: EventFilters | None = None) -> Select[tuple[int]]:
    """Number of matching disclosures (not company rows)."""
    return (
        select(func.count(distinct(disclosure_hash())))
        .select_from(NormalizedEvent)
        .join(NormalizedEvent.company)
        .where(*(filters or EventFilters()).clauses())
    )


def build_event_facets_query(filters: EventFilters | None = None) -> Select[tuple[str, str | None, int]]:
    """``(facet, value, disclosures)`` rows for "category", "severity" and "total".

    Each facet ignores its own filter; the total applies all of them. One pass over the
    matching rows: a separate query per facet would repeat the scan (and a text search)."""
    filters = filters or EventFilters()
    rows = (
        select(
            NormalizedEvent.category.label("category"),
            NormalizedEvent.severity.label("severity"),
            disclosure_hash().label("disclosure"),
            filters.category_clause().label("category_ok"),
            filters.severity_clause().label("severity_ok"),
        )
        .select_from(NormalizedEvent)
        .join(NormalizedEvent.company)
        .where(
            *filters.clauses(ignore=("category", "severity")),
            or_(filters.category_clause(), filters.severity_clause()),
        )
        .cte("matching")
        .prefix_with("MATERIALIZED")
    )
    disclosures = func.count(distinct(rows.c.disclosure))
    counts = union_all(
        select(literal("category").label("facet"), cast(rows.c.category, String).label("value"), disclosures.label("n"))
        .where(rows.c.severity_ok)
        .group_by(rows.c.category),
        select(literal("severity"), cast(rows.c.severity, String), disclosures)
        .where(rows.c.category_ok)
        .group_by(rows.c.severity),
        select(literal("total"), null(), disclosures).where(rows.c.category_ok, rows.c.severity_ok),
    ).subquery("counts")
    return select(counts.c.facet, counts.c.value, counts.c.n)


_TICKER_FACET: tuple[EventFacet, ...] = ("ticker",)


def build_ticker_facet_query(filters: EventFilters | None, tickers: Sequence[str]) -> Select[tuple[str, int]]:
    """Disclosure counts of ``tickers`` (the choices a filter panel lists), ignoring the ticker filter."""
    return (
        select(Company.ticker, func.count(distinct(disclosure_hash())))
        .select_from(NormalizedEvent)
        .join(NormalizedEvent.company)
        .where(
            *(filters or EventFilters()).clauses(ignore=_TICKER_FACET),
            Company.ticker.in_(sorted({t.strip().upper() for t in tickers if t and t.strip()})),
        )
        .group_by(Company.ticker)
    )


@dataclass(frozen=True)
class EventFacets:
    total: int
    categories: dict[str, int]
    severities: dict[str, int]
    tickers: dict[str, int] = field(default_factory=dict)


class _EnrichmentRow(Protocol):
    id: uuid.UUID
    event_url: str | None
    title: str | None
    excerpt: str | None
    source_code: str
    metadata_json: dict[str, Any] | None
    severity: Severity
    category: EventCategory | None
    triage_json: dict[str, Any] | None


@dataclass(frozen=True)
class TriageRow:
    """One company row of a disclosure waiting for its AI verdict."""

    id: uuid.UUID
    company_id: uuid.UUID
    ticker: str
    title: str | None
    excerpt: str | None
    severity: Severity
    published_at: datetime
    company_name: str = ""


@dataclass(frozen=True)
class SearchCandidate:
    """One disclosure matching a full-text search, under the company it is listed for."""

    id: uuid.UUID
    rank: float
    ticker: str


@dataclass(frozen=True)
class GroupedSearch:
    """See :meth:`NormalizedEventRepository.search_grouped`."""

    hits: list[SearchCandidate]
    market_wide: list[SearchCandidate]
    market_wide_total: int
    per_ticker: dict[str, int]
    #: Companies with a disclosure whose title or KAP summary matches the whole query
    #: (the rest match only somewhere in a long text, often a periodic report).
    headline_tickers: frozenset[str] = frozenset()


class NormalizedEventRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def insert_if_not_exists(self, **kwargs: Any) -> NormalizedEvent | None:
        """Atomic dedup insert using ON CONFLICT DO NOTHING on dedup_key."""
        stmt = (
            pg_insert(NormalizedEvent)
            .values(**kwargs)
            .on_conflict_do_nothing(index_elements=["dedup_key"])
            .returning(NormalizedEvent)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_page(
        self,
        filters: EventFilters | None = None,
        *,
        sort: EventSort = "newest",
        limit: int = 50,
        offset: int = 0,
    ) -> list[NormalizedEvent]:
        """One page of disclosures (company + every related ticker attached), in page order."""
        keys = await self._newest_keys(filters, limit + offset) if sort == "newest" else None
        if keys is not None and len(keys) <= offset:
            return []
        query = build_event_page_query(filters, sort=sort, limit=limit, offset=offset, keys=keys)
        ids = list((await self.session.execute(query)).scalars())
        if not ids:
            return []
        result = await self.session.execute(
            select(NormalizedEvent)
            .join(NormalizedEvent.company)
            .options(contains_eager(NormalizedEvent.company), defer(NormalizedEvent.body_text))
            .where(NormalizedEvent.id.in_(ids))
        )
        by_id = {event.id: event for event in result.scalars().unique()}
        events = [by_id[event_id] for event_id in ids if event_id in by_id]
        await self.attach_related_tickers(events)
        return events

    async def _newest_keys(self, filters: EventFilters | None, wanted: int) -> list[str]:
        """Disclosures the ``wanted`` newest matching ones are among."""
        rows = max(WINDOW_MIN_ROWS, wanted * WINDOW_ROWS_PER_DISCLOSURE)
        while True:
            result = await self.session.execute(build_event_window_query(filters, rows=rows))
            window = [(key, published_at) for key, published_at in result.all()]
            keys = newest_page_keys(window, wanted, complete=len(window) < rows)
            if keys is not None:
                return keys
            rows *= WINDOW_GROWTH

    async def attach_related_tickers(self, events: Sequence[NormalizedEvent]) -> None:
        """Set ``tickers`` on each event: every tracked company of the same disclosure."""
        urls = {event.event_url for event in events if event.event_url}
        tickers_by_url: dict[str, list[str]] = {}
        if urls:
            rows = await self.session.execute(
                select(NormalizedEvent.event_url, array_agg(distinct(Company.ticker)))
                .join(NormalizedEvent.company)
                .where(NormalizedEvent.event_url.in_(urls))
                .group_by(NormalizedEvent.event_url)
            )
            tickers_by_url = {url: list(tickers or []) for url, tickers in rows.all()}
        for event in events:
            event.set_related_tickers(tickers_by_url.get(event.event_url or "") or ([event.ticker] if event.ticker else []))

    async def count(self, filters: EventFilters | None = None) -> int:
        return int((await self.session.execute(build_event_count_query(filters))).scalar_one())

    async def facets(self, filters: EventFilters | None = None, *, tickers: Sequence[str] = ()) -> EventFacets:
        counts: dict[str, dict[str, int]] = {
            "category": {category.name: 0 for category in EventCategory},
            "severity": {severity.name: 0 for severity in Severity},
        }
        total = 0
        for facet, value, count in (await self.session.execute(build_event_facets_query(filters))).all():
            if facet == "total":
                total = int(count)
            elif value is not None:
                counts[facet][value] = int(count)
        ticker_counts: dict[str, int] = {}
        if tickers:
            ticker_counts = {ticker.strip().upper(): 0 for ticker in tickers if ticker and ticker.strip()}
            for ticker, count in (await self.session.execute(build_ticker_facet_query(filters, tickers))).all():
                ticker_counts[ticker] = int(count)
        return EventFacets(
            total=total, categories=counts["category"], severities=counts["severity"], tickers=ticker_counts
        )

    async def get_by_id(self, event_id: uuid.UUID) -> NormalizedEvent | None:
        result = await self.session.execute(
            select(NormalizedEvent)
            .options(selectinload(NormalizedEvent.company))
            .where(NormalizedEvent.id == event_id)
        )
        event = result.scalar_one_or_none()
        if event is not None:
            await self.attach_related_tickers([event])
        return event

    async def get_latest(self, limit: int = 10) -> list[NormalizedEvent]:
        return await self.get_page(limit=limit)

    async def get_content(self, event_id: uuid.UUID) -> tuple[dict[str, Any] | None, datetime | None] | None:
        """Cached disclosure content of one event: ``(content_json, fetched_at)``; None = unknown id."""
        row = (
            await self.session.execute(
                select(NormalizedEvent.content_json, NormalizedEvent.content_fetched_at).where(NormalizedEvent.id == event_id)
            )
        ).first()
        return (row[0], row[1]) if row is not None else None

    async def save_content(
        self,
        event_url: str,
        content: dict[str, Any],
        body_text: str | None,
        fetched_at: datetime,
        summary: str | None = None,
    ) -> None:
        """Cache the content on every company row of the disclosure; fill a missing summary
        (older rows only carry the form name) without touching an existing one."""
        await self.session.execute(
            update(NormalizedEvent)
            .where(NormalizedEvent.event_url == event_url)
            .values(content_json=content, content_fetched_at=fetched_at, body_text=body_text)
            .execution_options(synchronize_session=False)
        )
        if summary:
            await self.session.execute(
                update(NormalizedEvent)
                .where(
                    NormalizedEvent.event_url == event_url,
                    or_(NormalizedEvent.excerpt.is_(None), NormalizedEvent.excerpt == NormalizedEvent.title),
                )
                .values(excerpt=summary)
                .execution_options(synchronize_session=False)
            )

    async def get_enrichment_rows(self, urls: Sequence[str]) -> Sequence[_EnrichmentRow]:
        """Stored rows of the given disclosure URLs, with the columns enrichment compares."""
        if not urls:
            return []
        result = await self.session.execute(
            select(
                NormalizedEvent.id,
                NormalizedEvent.event_url,
                NormalizedEvent.title,
                NormalizedEvent.excerpt,
                NormalizedEvent.source_code,
                NormalizedEvent.metadata_json,
                NormalizedEvent.severity,
                NormalizedEvent.category,
                NormalizedEvent.triage_json,
            ).where(NormalizedEvent.event_url.in_(list(urls)))
        )
        return result.all()  # type: ignore[return-value]

    async def bulk_update_events(self, changes: list[dict[str, Any]]) -> None:
        """ORM bulk UPDATE by primary key; each dict holds ``id`` plus the columns to set."""
        if changes:
            await self.session.execute(update(NormalizedEvent), changes)

    async def iter_classification_batches(
        self, batch_size: int = 500
    ) -> AsyncIterator[
        Sequence[Row[tuple[uuid.UUID, str | None, str | None, str, Severity, EventCategory | None, dict[str, Any] | None]]]
    ]:
        """Yield (id, title, excerpt, source_code, severity, category, triage_json) rows in keyset pages."""
        last_id: uuid.UUID | None = None
        while True:
            q = (
                select(
                    NormalizedEvent.id,
                    NormalizedEvent.title,
                    NormalizedEvent.excerpt,
                    NormalizedEvent.source_code,
                    NormalizedEvent.severity,
                    NormalizedEvent.category,
                    NormalizedEvent.triage_json,
                )
                .order_by(NormalizedEvent.id)
                .limit(batch_size)
            )
            if last_id is not None:
                q = q.where(NormalizedEvent.id > last_id)
            rows = (await self.session.execute(q)).all()
            if not rows:
                return
            yield rows
            last_id = rows[-1][0]

    async def bulk_update_classification(self, changes: list[dict[str, Any]]) -> None:
        """ORM bulk UPDATE by primary key; each dict holds id, severity, category (and
        triage_json when it changes)."""
        # Rows with and without triage_json cannot share one executemany statement.
        for keys in {tuple(sorted(change)) for change in changes}:
            await self.bulk_update_events([c for c in changes if tuple(sorted(c)) == keys])

    # --- AI importance (src/workers/triage_worker.py) ------------------------------------

    async def triage_queue(self, *, since: datetime, max_attempts: int, limit: int) -> list[str]:
        """KAP disclosure URLs published since ``since`` whose full text is cached but which
        have no verdict yet, newest first; one that failed ``max_attempts`` times keeps its
        rule severity."""
        query = (
            select(NormalizedEvent.event_url)
            .where(
                NormalizedEvent.source_code == "kap",
                NormalizedEvent.event_url.is_not(None),
                NormalizedEvent.published_at >= since,
                NormalizedEvent.triaged_at.is_(None),
                NormalizedEvent.content_fetched_at.is_not(None),
            )
            .group_by(NormalizedEvent.event_url)
            .having(func.max(NormalizedEvent.triage_attempts) < max_attempts)
            .order_by(func.max(NormalizedEvent.published_at).desc())
            .limit(limit)
        )
        return [url for url in (await self.session.execute(query)).scalars() if url]

    async def triage_rows(self, event_url: str) -> list[TriageRow]:
        """Every company row of the disclosure, with what the triage needs."""
        rows = await self.session.execute(
            select(
                NormalizedEvent.id,
                NormalizedEvent.company_id,
                Company.ticker,
                NormalizedEvent.title,
                NormalizedEvent.excerpt,
                NormalizedEvent.severity,
                NormalizedEvent.published_at,
                Company.display_name,
            )
            .join(Company, Company.id == NormalizedEvent.company_id)
            .where(NormalizedEvent.event_url == event_url)
            .order_by(Company.ticker)
        )
        return [TriageRow(*row) for row in rows.all()]

    async def cached_content(self, event_url: str) -> tuple[dict[str, Any] | None, str | None]:
        """``(content_json, body_text)`` of one row of the disclosure."""
        row = (
            await self.session.execute(
                select(NormalizedEvent.content_json, NormalizedEvent.body_text)
                .where(NormalizedEvent.event_url == event_url, NormalizedEvent.content_fetched_at.is_not(None))
                .limit(1)
            )
        ).first()
        return (row[0], row[1]) if row is not None else (None, None)

    async def save_triage(
        self, event_url: str, severity: Severity, triage_json: dict[str, Any], triaged_at: datetime
    ) -> None:
        await self.session.execute(
            update(NormalizedEvent)
            .where(NormalizedEvent.event_url == event_url)
            .values(severity=severity, triage_json=triage_json, triaged_at=triaged_at)
            .execution_options(synchronize_session=False)
        )

    async def mark_triage_attempt(self, event_url: str) -> None:
        await self.session.execute(
            update(NormalizedEvent)
            .where(NormalizedEvent.event_url == event_url)
            .values(triage_attempts=NormalizedEvent.triage_attempts + 1)
            .execution_options(synchronize_session=False)
        )

    # --- Background content prefetch (src/workers/content_worker.py) -------------------

    @staticmethod
    def _lacks_content() -> ColumnElement[bool]:
        """Content never cached. ``content_fetched_at`` is set with every cached copy; it is
        checked instead of ``content_json`` so the queue never detoasts the large JSON
        (content cached in an older format is refreshed by the next view, as before)."""
        return NormalizedEvent.content_fetched_at.is_(None)

    async def content_queue(
        self,
        *,
        since: datetime,
        max_attempts: int,
        retry_before: datetime,
        limit: int,
    ) -> list[str]:
        """KAP disclosure URLs published since ``since`` whose content is not cached yet,
        newest first. Attempts are counted per disclosure (all its
        company rows): one that failed ``max_attempts`` times is left alone, and one tried
        after ``retry_before`` waits for a later cycle."""
        last_attempt = func.max(NormalizedEvent.content_attempted_at)
        query = (
            select(NormalizedEvent.event_url)
            .where(
                NormalizedEvent.source_code == "kap",
                NormalizedEvent.event_url.is_not(None),
                NormalizedEvent.published_at >= since,
                self._lacks_content(),
            )
            .group_by(NormalizedEvent.event_url)
            .having(
                func.max(NormalizedEvent.content_attempts) < max_attempts,
                or_(last_attempt.is_(None), last_attempt < retry_before),
            )
            .order_by(func.max(NormalizedEvent.published_at).desc())
            .limit(limit)
        )
        return [url for url in (await self.session.execute(query)).scalars() if url]

    async def copy_sibling_content(self, event_url: str, format_version: int) -> bool:
        """A company row added after the disclosure's content was cached: copy it from a
        sibling row instead of asking KAP again. False when no row has it."""
        source = (
            await self.session.execute(
                select(NormalizedEvent.content_json, NormalizedEvent.content_fetched_at, NormalizedEvent.body_text)
                .where(
                    NormalizedEvent.event_url == event_url,
                    NormalizedEvent.content_json["v"].astext == str(format_version),
                )
                .limit(1)
            )
        ).first()
        if source is None:
            return False
        await self.session.execute(
            update(NormalizedEvent)
            .where(NormalizedEvent.event_url == event_url, self._lacks_content())
            .values(content_json=source[0], content_fetched_at=source[1], body_text=source[2])
            .execution_options(synchronize_session=False)
        )
        return True

    async def mark_content_attempt(
        self, event_url: str, attempted_at: datetime, *, attempts: int | None = None, count: bool = True
    ) -> None:
        """Record a failed prefetch of the disclosure: one more attempt, or ``attempts`` (the
        worker gives up on a disclosure KAP cannot serve at all); ``count=False`` only delays
        the retry (KAP itself failed, not the disclosure)."""
        values: dict[str, Any] = {"content_attempted_at": attempted_at}
        if attempts is not None:
            values["content_attempts"] = attempts
        elif count:
            values["content_attempts"] = NormalizedEvent.content_attempts + 1
        await self.session.execute(
            update(NormalizedEvent)
            .where(NormalizedEvent.event_url == event_url)
            .values(**values)
            .execution_options(synchronize_session=False)
        )

    async def save_partial_body_text(self, event_url: str, body_text: str) -> None:
        """Searchable text of a disclosure whose attachments could not all be read yet:
        ``content_json`` stays empty, so views and the worker still fetch it again."""
        await self.session.execute(
            update(NormalizedEvent)
            .where(NormalizedEvent.event_url == event_url, self._lacks_content())
            .values(body_text=body_text)
            .execution_options(synchronize_session=False)
        )

    # --- Full-text search (src/services/kap_search.py) ---------------------------------

    async def search_grouped(
        self,
        tsquery: str,
        *,
        since: datetime,
        until: datetime,
        tickers: Sequence[str] = (),
        sort: Literal["relevance", "newest"] = "relevance",
        limit: int = 15,
        per_company: int = 2,
        market_wide_companies: int = 10,
        max_market_wide: int = 3,
    ) -> GroupedSearch:
        """KAP disclosures whose ``search_tsv`` matches ``tsquery`` (to_tsquery syntax over
        folded terms, built by the caller), one per disclosure:

        - ``hits``: best first, at most ``per_company`` per company (the company a
          disclosure is filed under, or the asked one), at most ``limit``;
        - ``market_wide``: disclosures concerning more than ``market_wide_companies``
          companies (SPK/Borsa lists), kept apart;
        - ``per_ticker``: every matching company (market-wide notices aside) with its
          number of matching disclosures, best match first.
        """
        query_value = func.to_tsquery(literal_column("'simple'::regconfig"), tsquery)
        rank = func.ts_rank(NormalizedEvent.search_tsv, query_value)
        matches = (
            select(
                NormalizedEvent.id.label("id"),
                NormalizedEvent.event_url.label("event_url"),
                NormalizedEvent.published_at.label("published_at"),
                Company.ticker.label("ticker"),
                rank.label("rank"),
                func.ts_filter(NormalizedEvent.search_tsv, literal_column("'{a,b}'"))
                .op("@@")(query_value)
                .label("headline"),
                # All rows of a disclosure share its text, so every concerned company matches.
                func.dense_rank()
                .over(partition_by=NormalizedEvent.event_url, order_by=NormalizedEvent.company_id)
                .label("company_no"),
            )
            .join(NormalizedEvent.company)
            .where(
                NormalizedEvent.search_tsv.op("@@")(query_value),
                NormalizedEvent.source_code == "kap",
                NormalizedEvent.event_url.is_not(None),
                NormalizedEvent.published_at >= since,
                NormalizedEvent.published_at <= until,
            )
            .subquery()
        )
        counted = select(
            matches, func.max(matches.c.company_no).over(partition_by=matches.c.event_url).label("companies")
        ).subquery()
        # One row per disclosure (a KAP disclosure has a row per concerned company).
        best = select(counted)
        if tickers:
            best = best.where(counted.c.ticker.in_(list(tickers)))
        per_disclosure = (
            best.distinct(counted.c.event_url)
            .order_by(counted.c.event_url, counted.c.rank.desc(), counted.c.published_at.desc(), counted.c.ticker)
            .subquery()
        )
        wide = per_disclosure.c.companies > market_wide_companies
        if sort == "newest":
            order = (per_disclosure.c.published_at.desc(), per_disclosure.c.rank.desc(), per_disclosure.c.id)
        else:
            order = (per_disclosure.c.rank.desc(), per_disclosure.c.published_at.desc(), per_disclosure.c.id)
        numbered = (
            select(
                per_disclosure.c.id,
                per_disclosure.c.rank,
                per_disclosure.c.ticker,
                per_disclosure.c.published_at,
                func.row_number().over(partition_by=per_disclosure.c.ticker, order_by=order).label("n"),
            )
            .where(~wide)
            .subquery()
        )
        if sort == "newest":
            numbered_order = (numbered.c.published_at.desc(), numbered.c.rank.desc(), numbered.c.id)
        else:
            numbered_order = (numbered.c.rank.desc(), numbered.c.published_at.desc(), numbered.c.id)
        hits = (
            await self.session.execute(
                select(numbered.c.id, numbered.c.rank, numbered.c.ticker)
                .where(numbered.c.n <= per_company)
                .order_by(*numbered_order)
                .limit(limit)
            )
        ).all()
        market_wide = (
            await self.session.execute(
                select(per_disclosure.c.id, per_disclosure.c.rank, per_disclosure.c.ticker)
                .where(wide)
                .order_by(*order)
                .limit(max_market_wide)
            )
        ).all()
        per_ticker = (
            await self.session.execute(
                select(per_disclosure.c.ticker, func.count(), func.bool_or(per_disclosure.c.headline))
                .where(~wide)
                .group_by(per_disclosure.c.ticker)
                .order_by(func.max(per_disclosure.c.rank).desc(), func.count().desc(), per_disclosure.c.ticker)
            )
        ).all()
        wide_total = (await self.session.execute(select(func.count()).select_from(per_disclosure).where(wide))).scalar_one()

        def found(rows: Sequence[Row[Any]]) -> list[SearchCandidate]:
            return [SearchCandidate(id=r.id, rank=float(r.rank), ticker=r.ticker) for r in rows]

        return GroupedSearch(
            hits=found(hits),
            market_wide=found(market_wide),
            market_wide_total=int(wide_total),
            per_ticker={ticker: int(count) for ticker, count, _ in per_ticker},
            headline_tickers=frozenset(ticker for ticker, _, headline in per_ticker if headline),
        )

    async def get_with_text(self, ids: Sequence[uuid.UUID]) -> list[NormalizedEvent]:
        """Events by id, in the given order, with the company, every related ticker and
        ``body_text`` loaded."""
        if not ids:
            return []
        result = await self.session.execute(
            select(NormalizedEvent)
            .join(NormalizedEvent.company)
            .options(contains_eager(NormalizedEvent.company))
            .where(NormalizedEvent.id.in_(list(ids)))
        )
        by_id = {event.id: event for event in result.scalars().unique()}
        events = [by_id[event_id] for event_id in ids if event_id in by_id]
        await self.attach_related_tickers(events)
        return events

    async def get_kap_disclosure(self, event_url: str) -> NormalizedEvent | None:
        """The KAP disclosure at ``event_url`` (the row with the longest text), with the
        company, every related ticker and ``body_text`` loaded."""
        event = (
            await self.session.execute(
                select(NormalizedEvent)
                .join(NormalizedEvent.company)
                .options(contains_eager(NormalizedEvent.company))
                .where(NormalizedEvent.event_url == event_url, NormalizedEvent.source_code == "kap")
                .order_by(func.coalesce(func.length(NormalizedEvent.body_text), 0).desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if event is not None:
            await self.attach_related_tickers([event])
        return event


PriceUpsertOutcome = Literal["inserted", "updated", "unchanged"]


def _interval_value(interval: PriceInterval | str) -> str:
    return interval.value if isinstance(interval, PriceInterval) else str(interval)


class PriceDataRepository:
    """``price_bars``: one series per symbol — unique on (symbol, interval, bar_date).

    Writes go through :func:`src.db.repositories.market.upsert_bars`, which applies
    the provider precedence of the market store (TradingView > İş Yatırım > Yahoo;
    a running-session bar never replaces a final one).
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    async def insert_if_not_exists(self, **kwargs: Any) -> PriceBar | None:
        """Atomic dedup insert using ON CONFLICT DO NOTHING on (symbol, interval, bar_date)."""
        stmt = (
            pg_insert(PriceBar)
            .values(**kwargs)
            .on_conflict_do_nothing(constraint="uq_price_bars_symbol_interval_date")
            .returning(PriceBar)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert(self, **kwargs: Any) -> PriceUpsertOutcome:
        """Insert a bar or refresh its values when they changed (the running session's
        bar keeps moving until the close). Unchanged rows are not rewritten; columns
        not passed keep their stored values."""
        from src.db.repositories.market import upsert_bars

        values = {"interval": "1d", **kwargs}
        values["interval"] = _interval_value(values["interval"])
        stats = await upsert_bars(self.session, [values])
        if stats.inserted:
            return "inserted"
        return "updated" if stats.updated else "unchanged"

    def _bars(self, symbol: str, interval: PriceInterval | str) -> Select[tuple[PriceBar]]:
        return (
            select(PriceBar)
            .where(PriceBar.symbol == symbol, PriceBar.interval == _interval_value(interval))
            .order_by(PriceBar.bar_date.desc())
        )

    async def get_list(
        self,
        ticker: str,
        since: date | None = None,
        until: date | None = None,
        interval: PriceInterval | str = PriceInterval.ONE_DAY,
        limit: int = 100,
    ) -> Sequence[PriceBar]:
        q = self._bars(ticker, interval)
        if since is not None:
            q = q.where(PriceBar.bar_date >= since)
        if until is not None:
            q = q.where(PriceBar.bar_date <= until)
        result = await self.session.execute(q.limit(limit))
        return result.scalars().all()

    async def get_latest(self, ticker: str, interval: PriceInterval | str = PriceInterval.ONE_DAY) -> PriceBar | None:
        result = await self.session.execute(self._bars(ticker, interval).limit(1))
        return result.scalar_one_or_none()


PriceBarRepository = PriceDataRepository


@dataclass(frozen=True)
class ClaimedOutboxEntry:
    id: uuid.UUID
    normalized_event_id: uuid.UUID
    attempts: int


def outbox_retry_delay(attempt: int, base_seconds: int, max_seconds: int) -> int:
    """Exponential retry delay after the ``attempt``-th failure (1-based), capped."""
    exponent = min(max(attempt, 1) - 1, 16)
    return int(min(base_seconds * (2**exponent), max_seconds))


class OutboxRepository:
    """Transactional outbox. ``attempts`` counts failed processing attempts; an entry
    that reaches ``max_attempts`` is dead (status=failed) and never retried again."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self, normalized_event_id: uuid.UUID, payload: dict[str, Any], *, available_at: datetime | None = None
    ) -> EventOutbox:
        entry = EventOutbox(
            normalized_event_id=normalized_event_id,
            payload_json=payload,
            status=OutboxStatus.PENDING,
            available_at=available_at,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def release_held(self, event_ids: Sequence[uuid.UUID]) -> int:
        """Make the pending, not-yet-due entries of these events due now (their AI verdict
        is in); returns how many were held."""
        if not event_ids:
            return 0
        result = await self.session.execute(
            update(EventOutbox)
            .where(
                EventOutbox.normalized_event_id.in_(list(event_ids)),
                EventOutbox.status == OutboxStatus.PENDING,
                EventOutbox.attempts == 0,
                EventOutbox.available_at > func.now(),
            )
            .values(available_at=func.now(), updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def pending_for(self, event_ids: Sequence[uuid.UUID]) -> int:
        """Entries of these events not processed yet (their alerts are still to come)."""
        if not event_ids:
            return 0
        query = select(func.count()).where(
            EventOutbox.normalized_event_id.in_(list(event_ids)),
            EventOutbox.status.in_((OutboxStatus.PENDING, OutboxStatus.PROCESSING)),
        )
        return int((await self.session.execute(query)).scalar_one())

    async def claim_pending(self, limit: int = 10) -> list[ClaimedOutboxEntry]:
        """Atomically claim due pending entries (SELECT ... FOR UPDATE SKIP LOCKED).

        Concurrent workers never receive the same entry; claimed entries move to
        PROCESSING. The caller must commit to publish the claim.
        """
        candidates = (
            select(EventOutbox.id)
            .where(
                EventOutbox.status == OutboxStatus.PENDING,
                or_(EventOutbox.available_at.is_(None), EventOutbox.available_at <= func.now()),
            )
            .order_by(EventOutbox.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        stmt = (
            update(EventOutbox)
            .where(EventOutbox.id.in_(candidates.scalar_subquery()))
            .values(status=OutboxStatus.PROCESSING, updated_at=func.now())
            .returning(EventOutbox.id, EventOutbox.normalized_event_id, EventOutbox.attempts)
            .execution_options(synchronize_session=False)
        )
        rows = (await self.session.execute(stmt)).all()
        return [ClaimedOutboxEntry(id=r[0], normalized_event_id=r[1], attempts=r[2]) for r in rows]

    async def mark_done(self, outbox_id: uuid.UUID, note: str | None = None) -> None:
        await self.session.execute(
            update(EventOutbox)
            .where(EventOutbox.id == outbox_id)
            .values(status=OutboxStatus.DONE, processed_at=func.now(), updated_at=func.now(), last_error=note)
            .execution_options(synchronize_session=False)
        )

    async def mark_failed(self, outbox_id: uuid.UUID, error: str) -> None:
        """Dead-letter an entry immediately (non-retryable error)."""
        await self.session.execute(
            update(EventOutbox)
            .where(EventOutbox.id == outbox_id)
            .values(
                status=OutboxStatus.FAILED,
                last_error=_truncate_error(error),
                attempts=EventOutbox.attempts + 1,
                processed_at=func.now(),
                updated_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )

    async def mark_retry(
        self,
        entry: ClaimedOutboxEntry,
        error: str,
        *,
        max_attempts: int,
        base_delay_seconds: int,
        max_delay_seconds: int,
    ) -> OutboxStatus:
        """Record a failed attempt: requeue with exponential backoff, or dead-letter
        the entry once ``max_attempts`` is reached. Returns the new status."""
        attempts = entry.attempts + 1
        if attempts >= max_attempts:
            status = OutboxStatus.FAILED
            values: dict[str, Any] = {"processed_at": func.now()}
        else:
            status = OutboxStatus.PENDING
            delay = outbox_retry_delay(attempts, base_delay_seconds, max_delay_seconds)
            values = {"available_at": func.now() + timedelta(seconds=delay)}
        await self.session.execute(
            update(EventOutbox)
            .where(EventOutbox.id == entry.id)
            .values(status=status, attempts=attempts, last_error=_truncate_error(error), updated_at=func.now(), **values)
            .execution_options(synchronize_session=False)
        )
        return status

    async def reclaim_stuck(self, stuck_seconds: int = 300, max_attempts: int = 5) -> tuple[int, int]:
        """Recover entries left in PROCESSING by a crashed worker.

        Each recovery counts as a failed attempt, so a poison entry that keeps killing
        the worker is dead-lettered instead of looping forever.
        Returns (requeued, dead_lettered).
        """
        stuck = and_(
            EventOutbox.status == OutboxStatus.PROCESSING,
            EventOutbox.updated_at < func.now() - timedelta(seconds=stuck_seconds),
        )
        note = "processing timed out (worker crashed or stalled)"
        dead = await self.session.execute(
            update(EventOutbox)
            .where(stuck, EventOutbox.attempts + 1 >= max_attempts)
            .values(
                status=OutboxStatus.FAILED,
                attempts=EventOutbox.attempts + 1,
                last_error=note,
                processed_at=func.now(),
                updated_at=func.now(),
            )
            .returning(EventOutbox.id)
            .execution_options(synchronize_session=False)
        )
        dead_count = len(dead.all())
        requeued = await self.session.execute(
            update(EventOutbox)
            .where(stuck)
            .values(
                status=OutboxStatus.PENDING,
                attempts=EventOutbox.attempts + 1,
                last_error=note,
                available_at=func.now(),
                updated_at=func.now(),
            )
            .returning(EventOutbox.id)
            .execution_options(synchronize_session=False)
        )
        return len(requeued.all()), dead_count

    async def purge_processed(self, older_than_days: int, *, batch_size: int = 1000) -> int:
        """Delete DONE entries older than the retention window that have no
        notification rows referencing them. Returns the number of deleted rows.

        Deletes in ``batch_size`` chunks so each statement stays well inside the
        connection's ``statement_timeout`` however large the backlog is."""
        referenced = exists().where(Notification.outbox_id == EventOutbox.id)
        total = 0
        size = max(1, batch_size)
        while True:
            victims = (
                select(EventOutbox.id)
                .where(
                    EventOutbox.status == OutboxStatus.DONE,
                    EventOutbox.processed_at < func.now() - timedelta(days=older_than_days),
                    ~referenced,
                )
                .limit(size)
            )
            result = await self.session.execute(
                delete(EventOutbox)
                .where(EventOutbox.id.in_(victims))
                .returning(EventOutbox.id)
                .execution_options(synchronize_session=False)
            )
            deleted = len(result.all())
            total += deleted
            if deleted < size:
                return total

    async def get_all(self, limit: int = 50) -> Sequence[EventOutbox]:
        result = await self.session.execute(
            select(EventOutbox).order_by(EventOutbox.created_at.desc()).limit(limit)
        )
        return result.scalars().all()


class RuleLike(Protocol):
    @property
    def min_severity(self) -> Severity: ...
    @property
    def source_filters(self) -> Sequence[str] | None: ...


def rule_matches(rule: RuleLike, source_code: str, severity: Severity) -> bool:
    """Severity threshold + optional source filter."""
    if SEVERITY_RANK.get(severity, 0) < SEVERITY_RANK.get(rule.min_severity, 0):
        return False
    return not rule.source_filters or source_code in rule.source_filters


class NotificationRuleRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_matching(
        self,
        company_id: uuid.UUID,
        source_code: str,
        severity: Severity,
    ) -> list[NotificationRule]:
        rules = await self.get_enabled_by_company([company_id])
        return [r for r in rules.get(company_id, []) if rule_matches(r, source_code, severity)]

    async def get_enabled_by_company(self, company_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[NotificationRule]]:
        """All enabled rules for the given companies in one query, grouped by company."""
        grouped: dict[uuid.UUID, list[NotificationRule]] = {}
        if not company_ids:
            return grouped
        result = await self.session.execute(
            select(NotificationRule).where(
                NotificationRule.company_id.in_(set(company_ids)),
                NotificationRule.enabled.is_(True),
            )
        )
        for rule in result.scalars().all():
            grouped.setdefault(rule.company_id, []).append(rule)
        return grouped

    async def get_all(self) -> Sequence[NotificationRule]:
        result = await self.session.execute(select(NotificationRule))
        return result.scalars().all()

    async def create(self, **kwargs: Any) -> NotificationRule:
        rule = NotificationRule(**kwargs)
        self.session.add(rule)
        await self.session.flush()
        return rule


class NotificationRepository:
    """Notification rows double as idempotency records: at most one row per
    (normalized_event_id, email), inserted and committed BEFORE the e-mail is sent."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def claim(
        self,
        *,
        rule_id: uuid.UUID,
        outbox_id: uuid.UUID,
        normalized_event_id: uuid.UUID,
        email: str,
        provider: NotificationProvider,
        subject: str,
        body_text: str,
    ) -> uuid.UUID | None:
        """Claim the right to deliver (event, email). Returns the notification id, or
        None when it was already delivered/claimed. A previous FAILED delivery is
        re-claimed atomically (FAILED -> PENDING) so it can be retried exactly once
        per outbox attempt."""
        inserted = await self.session.execute(
            pg_insert(Notification)
            .values(
                id=uuid.uuid4(),
                rule_id=rule_id,
                outbox_id=outbox_id,
                normalized_event_id=normalized_event_id,
                email=email,
                provider=provider,
                status=NotificationStatus.PENDING,
                subject=subject,
                body_text=body_text,
            )
            .on_conflict_do_nothing(constraint="uq_notification_event_email")
            .returning(Notification.id)
        )
        new_id = inserted.scalar_one_or_none()
        if new_id is not None:
            return new_id
        retried = await self.session.execute(
            update(Notification)
            .where(
                Notification.normalized_event_id == normalized_event_id,
                Notification.email == email,
                Notification.status == NotificationStatus.FAILED,
            )
            .values(
                status=NotificationStatus.PENDING,
                rule_id=rule_id,
                outbox_id=outbox_id,
                provider=provider,
                subject=subject,
                body_text=body_text,
                error_message=None,
                updated_at=func.now(),
            )
            .returning(Notification.id)
            .execution_options(synchronize_session=False)
        )
        return retried.scalar_one_or_none()

    async def mark_sent(self, notification_id: uuid.UUID) -> None:
        await self.session.execute(
            update(Notification)
            .where(Notification.id == notification_id)
            .values(status=NotificationStatus.SENT, sent_at=func.now(), error_message=None, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )

    async def mark_failed(self, notification_id: uuid.UUID, error: str) -> None:
        await self.session.execute(
            update(Notification)
            .where(Notification.id == notification_id)
            .values(status=NotificationStatus.FAILED, error_message=_truncate_error(error), updated_at=func.now())
            .execution_options(synchronize_session=False)
        )

    async def create_if_not_exists(self, **kwargs: Any) -> Notification | None:
        """Atomic dedup insert (ON CONFLICT DO NOTHING on (normalized_event_id, email))."""
        stmt = (
            pg_insert(Notification)
            .values(**kwargs)
            .on_conflict_do_nothing(constraint="uq_notification_event_email")
            .returning(Notification)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def exists(self, normalized_event_id: uuid.UUID, email: str) -> bool:
        result = await self.session.execute(
            select(Notification.id).where(
                Notification.normalized_event_id == normalized_event_id,
                Notification.email == email,
            )
        )
        return result.first() is not None

    async def get_all(self, limit: int = 50) -> Sequence[Notification]:
        result = await self.session.execute(
            select(Notification).order_by(Notification.created_at.desc()).limit(limit)
        )
        return result.scalars().all()


class FinancialStatementRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def upsert(self, **kwargs: Any) -> FinancialStatement:
        """Atomic upsert using ON CONFLICT on (company_id, source, period, statement_type)."""
        key = ("company_id", "source", "period", "statement_type")
        set_fields = {k: v for k, v in kwargs.items() if k not in key}
        set_fields["fetched_at"] = func.now()
        stmt = (
            pg_insert(FinancialStatement)
            .values(**kwargs)
            .on_conflict_do_update(constraint="uq_financial_statements_key", set_=set_fields)
            .returning(FinancialStatement)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()

    async def get_for_company(
        self, company_id: uuid.UUID, statement_type: str | None = None, source: str | None = None
    ) -> Sequence[FinancialStatement]:
        q = select(FinancialStatement).where(FinancialStatement.company_id == company_id)
        if statement_type:
            q = q.where(FinancialStatement.statement_type == statement_type)
        if source:
            q = q.where(FinancialStatement.source == source)
        q = q.order_by(FinancialStatement.period.desc(), FinancialStatement.source, FinancialStatement.statement_type)
        result = await self.session.execute(q)
        return result.scalars().all()


class FinancialRatioRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def upsert(self, **kwargs: Any) -> FinancialRatio:
        """Atomic upsert using ON CONFLICT on (company_id, period, basis); ``basis`` defaults to annual."""
        values = {"basis": "annual", **kwargs}
        set_fields = {k: v for k, v in values.items() if k not in ("company_id", "period", "basis")}
        set_fields["calculated_at"] = func.now()
        stmt = (
            pg_insert(FinancialRatio)
            .values(**values)
            .on_conflict_do_update(constraint="uq_financial_ratios_period_basis", set_=set_fields)
            .returning(FinancialRatio)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()

    async def get_for_company(self, company_id: uuid.UUID, basis: str | None = None) -> Sequence[FinancialRatio]:
        q = select(FinancialRatio).where(FinancialRatio.company_id == company_id)
        if basis:
            q = q.where(FinancialRatio.basis == basis)
        result = await self.session.execute(q.order_by(FinancialRatio.period.desc(), FinancialRatio.basis))
        return result.scalars().all()


class StatsRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_counts(self) -> dict[str, int]:
        """All dashboard counters in a single round trip."""

        def count(model: Any, *where: Any) -> Any:
            return select(func.count()).select_from(model).where(*where).scalar_subquery()

        stmt = select(
            count(RawEvent).label("total_raw_events"),
            count(NormalizedEvent).label("total_normalized_events"),
            count(PriceBar).label("total_price_records"),
            count(Notification).label("total_notifications"),
            count(FinancialStatement).label("total_financial_records"),
            count(EventOutbox, EventOutbox.status == OutboxStatus.PENDING).label("pending_outbox"),
        )
        row = (await self.session.execute(stmt)).one()
        return {key: int(value or 0) for key, value in row._mapping.items()}


class AuditLogRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def log(
        self,
        action: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        entry = AuditLog(
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details_json=details,
        )
        self.session.add(entry)
        await self.session.flush()
