"""Fundamentals store (data-infra WS3): statements → canonical facts → ratios, store-first reads.

Datasets (``docs/data-platform.md`` §3):

* ``financial_statements`` — one row per (company, source, period, statement type):
  the **KAP** financial summary (official, first published; balance sheet + income
  statement; presentation unit and consolidation per column) and **İş Yatırım**
  MaliTablo (12 quarters; balance sheet, income statement, cash flow). IAS 29 columns
  İş Yatırım re-expressed — fiscal year-ends as a whole, earlier-year interims in their
  income statement and cash flow — carry ``restated`` + ``restatement_factor`` (first
  published ÷ İşY; see :class:`src.adapters.fundamentals_statements.ColumnRestatement`).
* ``financial_facts`` — canonical items per period on the first-published basis
  (:func:`src.adapters.fundamentals_statements.build_canonical_facts`).
* ``financial_ratios`` — ``ttm`` / ``annual`` ratios (:func:`src.services.analysis_service.ratio_rows`).

Refresh (:func:`refresh_company_statements`, job ``fundamentals.statements``): fetch
KAP (process-wide gate, ≥3 s apart) and İş Yatırım (≤3 companies at once), merge
with the rows already stored (KAP's page only shows 3 year-ends + the latest interim;
earlier first-published periods stay in the store), write rows whose content hash
changed, rebuild facts, update the company's fundamentals columns, write KAP↔İşY
checks to ``data_quality_checks`` and a refresh manifest to ``data_snapshots``
(``fundamentals.statements:<TICKER>``: per-source periods/fetch time/errors — the
store-first views rebuild exactly the latest fetch from it).

Store-first reads (§4.1): statement views, cash flow, live ratios, ``/financials`` and
``/financials/ratios`` are served from the store while fresh
(``FUNDAMENTALS_MAX_AGE_*``), fetched live (and stored in the background) when stale
or missing, and served from the store with ``meta.stale = true`` when the provider
fails. Every payload keeps its historical fields and gains an additive ``meta``.
"""

from __future__ import annotations

import asyncio
import calendar
import functools
import statistics
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters import fundamentals_statements as fs
from src.adapters.financial_adapter import (
    ISYATIRIM_COMPANY_CARD_URL,
    cpi_quarter_factors,
    discrete_quarter_values,
    months_into_fiscal_year,
    parse_period,
    period_label,
    quarter_ends_before,
    shift_months,
    sort_periods_desc,
    to_number,
)
from src.adapters.fundamentals_common import (
    ISTANBUL_TZ,
    _MSG_CASHFLOW,
    _MSG_RATIOS,
    _MSG_STATEMENTS,
    _failure,
    kap_gate,
)
from src.adapters.utils import MarketDataError, SymbolNotFoundError, tradingview_scan
from src.core.config import settings
from src.core.latency import COPY_WAIT_SECONDS, REFRESHING_NOTE
from src.core.meta import DATA_META_HEADER, DataMeta, ServedFrom, meta_header, with_meta
from src.core.time import utcnow
from src.db.models import Company, DataSnapshot, FinancialFact, FinancialRatio, FinancialStatement
from src.db.repositories.fundamentals import FACT_COLUMNS, FundamentalsRepository, StatementUpsertResult
from src.db.repositories.macro import MacroRepository
from src.db.session import async_session_factory
from src.services.analysis_service import MarketInputs, choose_shares, ratio_rows, statement_currency

logger = structlog.get_logger(__name__)

SessionFactory = Callable[[], Any]  # async context manager yielding an AsyncSession

SOURCE_KAP = fs.SOURCE_KAP
SOURCE_ISYATIRIM = fs.SOURCE_ISYATIRIM
_STALE_NOTE = "Sağlayıcıya ulaşılamadı; son kayıtlı veri"
_API_RETRY_COOLDOWN = timedelta(minutes=30)  # a failed refresh is not retried by readers before this
_KAP_VS_ISY_ITEMS = ("total_assets", "total_equity", "revenue", "net_income")
_TV_MARKET_COLUMNS = (
    "close", "change_abs", "market_cap_basic", "total_shares_outstanding", "price_earnings_ttm", "price_book_ratio",
    "price_book_fq", "total_revenue_ttm", "net_income_ttm", "fiscal_period_current",
)
_REFERENCE_CACHE_SECONDS = 900.0
_reference_cache: dict[str, Any] = {"at": None, "value": {}}
_cpi_cache: dict[str, Any] = {"at": None, "value": {}}
#: TÜİK monthly CPI change (macro store, WS4): the IAS 29 quarter re-expression factors.
CPI_MONTHLY_SERIES = "tuik.cpi.mom"
#: CPI months loaded for the factors: the quarter before the first IAS 29 period on.
_CPI_SINCE = date(2023, 10, 1)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=ISTANBUL_TZ)


def _error_text(exc: BaseException) -> str:
    message = exc.message if isinstance(exc, MarketDataError) else str(exc)
    return f"{type(exc).__name__}: {message}"[:300]


def period_end(period: str) -> date | None:
    parsed = parse_period(period)
    if parsed is None:
        return None
    year, month = parsed
    return date(year, month, calendar.monthrange(year, month)[1])


def published_dates(
    periods: Iterable[str],
    report_times: Sequence[datetime],
    *,
    fiscal_year_end_month: int = 12,
    label_lag_months: int = 0,
    min_lag_days: int = 20,
    max_lag_days: int = 130,
) -> dict[str, date]:
    """``published_at`` per period from the company's KAP "Finansal Rapor" disclosures (Istanbul dates).

    Each disclosure reports the latest fiscal quarter that ended at least
    ``min_lag_days`` before it (no report comes out faster), if that was at most
    ``max_lag_days`` earlier; a period takes its earliest disclosure. A period
    whose own report is not among the disclosures stays unknown — it never
    borrows the next quarter's date. ``label_lag_months``:
    :data:`~src.adapters.fundamentals_statements.SPECIAL_YEAR_LABEL_LAG`.
    """
    wanted = set(periods)
    result: dict[str, date] = {}
    end_month = shift_months(2000, fiscal_year_end_month, label_lag_months)[1]
    for day in sorted({t.astimezone(ISTANBUL_TZ).date() for t in report_times}):
        ends = quarter_ends_before(day - timedelta(days=min_lag_days), 1, end_month)
        if not ends:
            continue
        label = period_label(*shift_months(*ends[0], -label_lag_months))
        end = period_end(period_label(*ends[0]))
        if label in wanted and label not in result and end is not None and (day - end).days <= max_lag_days:
            result[label] = day
    return result


# ---------------------------------------------------------------------------
# Refresh manifest (data_snapshots row per company)
# ---------------------------------------------------------------------------

@dataclass
class Manifest:
    """Per-company refresh bookkeeping (``data_snapshots`` payload)."""

    ticker: str
    payload: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, ticker: str, row: DataSnapshot | None) -> Manifest:
        return cls(ticker=ticker, payload=dict(row.payload or {}) if row is not None else {})

    def source(self, name: str) -> dict[str, Any]:
        value = self.payload.get(name)
        return value if isinstance(value, dict) else {}

    def fetched_at(self, name: str) -> datetime | None:
        return _parse_iso(self.source(name).get("fetched_at"))

    @property
    def refreshed_at(self) -> datetime | None:
        """Time of the last refresh in which BOTH sources answered (the store's freshness)."""
        kap, isy = self.fetched_at(SOURCE_KAP), self.fetched_at(SOURCE_ISYATIRIM)
        if kap is None or isy is None:
            return None
        return min(kap, isy)

    @property
    def last_success_at(self) -> datetime | None:
        times = [t for t in (self.fetched_at(SOURCE_KAP), self.fetched_at(SOURCE_ISYATIRIM)) if t is not None]
        return max(times) if times else None

    @property
    def last_attempt_at(self) -> datetime | None:
        return _parse_iso(self.payload.get("last_attempt_at"))

    @property
    def last_attempt_ok(self) -> bool:
        return bool(self.payload.get("last_attempt_ok"))

    def periods(self, name: str) -> list[str] | None:
        periods = self.source(name).get("periods")
        return [str(p) for p in periods] if isinstance(periods, list) else None


def refresh_due(manifest: Manifest | None, now: datetime, cadence: timedelta, retry_after: timedelta) -> bool:
    """Worker schedule: refresh when the last complete refresh is older than ``cadence``,
    but not sooner than ``retry_after`` after a failed/partial attempt."""
    if manifest is None or not manifest.payload:
        return True
    current = _aware_utc(now)
    refreshed = manifest.refreshed_at
    if refreshed is not None and current - _aware_utc(refreshed) < cadence:
        return False
    attempted = manifest.last_attempt_at
    return attempted is None or current - _aware_utc(attempted) >= retry_after


# ---------------------------------------------------------------------------
# Refresh: live fetch → financial_statements → financial_facts (→ ratios)
# ---------------------------------------------------------------------------

@dataclass
class RefreshResult:
    ticker: str
    ok: bool = False
    skipped: str | None = None  # "fresh" | "not_tracked"
    kap_ok: bool = False
    isy_ok: bool = False
    kap_error: str | None = None
    isy_error: str | None = None
    statements: StatementUpsertResult | None = None
    facts: int = 0
    ratios: int = 0
    duration_seconds: float = 0.0
    template: str | None = None
    isyatirim_scope: str | None = None
    kap: dict[str, Any] | None = None
    isy: dict[str, Any] | None = None

    def summary(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "skipped": self.skipped,
            "kap": "ok" if self.kap_ok else self.kap_error,
            "isyatirim": "ok" if self.isy_ok else self.isy_error,
            "inserted": self.statements.inserted if self.statements else 0,
            "updated": self.statements.updated if self.statements else 0,
            "unchanged": self.statements.unchanged if self.statements else 0,
            "facts": self.facts,
            "ratios": self.ratios,
            "template": self.template,
            "isyatirim_scope": self.isyatirim_scope,
            "seconds": round(self.duration_seconds, 2),
        }


class _LoopBound:
    """asyncio primitives created lazily per event loop (tests run several loops)."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.isy_semaphore: asyncio.Semaphore | None = None
        self.reference_lock: asyncio.Lock | None = None
        self.cpi_lock: asyncio.Lock | None = None
        self.refresh_tasks: dict[str, asyncio.Task[RefreshResult]] = {}
        self.recompute_tasks: dict[str, asyncio.Task[None]] = {}
        self.background_tasks: set[asyncio.Task[Any]] = set()

    def bind(self) -> _LoopBound:
        loop = asyncio.get_running_loop()
        if self.loop is not loop:
            self.loop = loop
            self.isy_semaphore = asyncio.Semaphore(max(1, settings.fundamentals_isy_concurrency))
            self.reference_lock = asyncio.Lock()
            self.cpi_lock = asyncio.Lock()
            self.refresh_tasks = {}
            self.recompute_tasks = {}
            self.background_tasks = set()
        return self


_state = _LoopBound()


def _track_background_task(task: asyncio.Task[Any], label: str) -> None:
    """Hold a strong reference to a background task and retrieve/log unhandled exceptions."""
    state = _state.bind()
    state.background_tasks.add(task)

    def _done(done: asyncio.Task[Any]) -> None:
        state.background_tasks.discard(done)
        if not done.cancelled():
            exc = done.exception()
            if exc is not None:
                logger.warning("fundamentals_background_task_failed", task=label, error=_error_text(exc))

    task.add_done_callback(_done)


async def cancel_background_tasks() -> None:
    """Cancel any in-flight tracked fundamentals tasks (call on graceful shutdown)."""
    tasks = list(_state.background_tasks) + list(_state.refresh_tasks.values()) + list(_state.recompute_tasks.values())
    unique = {id(t): t for t in tasks if not t.done()}
    for task in unique.values():
        task.cancel()
    if unique:
        await asyncio.gather(*unique.values(), return_exceptions=True)


async def _fetch_kap(ticker: str) -> dict[str, Any]:
    return await fs._get_kap_financial_summary(ticker)


async def _fetch_isy(ticker: str, fiscal_year_end_month: int) -> dict[str, Any]:
    state = _state.bind()
    assert state.isy_semaphore is not None
    async with state.isy_semaphore:
        return await fs._get_isyatirim_quarterly(ticker, fiscal_year_end_month)


async def fetch_sources(
    ticker: str, fiscal_year_end_month: int = 12
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None, str | None]:
    """``(kap, isy, kap_error, isy_error)`` — both providers, each failure isolated.

    İş Yatırım is asked for the fiscal quarters of the known fiscal year end and
    re-asked when KAP reveals a different one.
    """
    kap_task = asyncio.ensure_future(_fetch_kap(ticker))
    isy_task = asyncio.ensure_future(_fetch_isy(ticker, fiscal_year_end_month))
    kap: dict[str, Any] | None = None
    isy: dict[str, Any] | None = None
    kap_error: str | None = None
    isy_error: str | None = None
    try:
        kap = await kap_task
    except asyncio.CancelledError:
        isy_task.cancel()
        raise
    except Exception as e:
        kap_error = _error_text(e)
    try:
        isy = await isy_task
    except asyncio.CancelledError:
        raise
    except Exception as e:
        isy_error = _error_text(e)
    kap_fy = int((kap or {}).get("fiscal_year_end_month") or fiscal_year_end_month or 12)
    if kap is not None and kap_fy != fiscal_year_end_month:
        try:
            isy, isy_error = await _fetch_isy(ticker, kap_fy), None
        except Exception as e:
            isy, isy_error = None, _error_text(e)
    return kap, isy, kap_error, isy_error


def _merge_rows(stored: Iterable[FinancialStatement], fresh: Sequence[Mapping[str, Any]]) -> list[Any]:
    """Stored rows overlaid with freshly built rows (same source/period/type → fresh wins)."""
    fresh_keys = {(r["source"], r["period"], r["statement_type"]) for r in fresh}
    merged: list[Any] = [r for r in stored if (r.source, r.period, r.statement_type) not in fresh_keys]
    merged.extend(fresh)
    return merged


def _consolidation_for_isy(facts: fs.CanonicalFacts, kap_rows: Sequence[Any]) -> str | None:
    if facts.isyatirim_scope == "match":
        latest = max(kap_rows, key=lambda r: parse_period(fs._row_value(r, "period")) or (0, 0), default=None)
        return fs._row_value(latest, "consolidation") if latest is not None else None
    if facts.template == "bank":
        return "Konsolide Olmayan"  # İş Yatırım serves bank-only (solo) statements
    return None


def kap_vs_isy_checks(
    ticker: str,
    facts: fs.CanonicalFacts,
    kap_maps: Mapping[str, Mapping[str, Mapping[str, Any]]],
    isy_maps: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> list[dict[str, Any]]:
    """``data_quality_checks`` rows: KAP (expected) vs İş Yatırım (actual) per overlapping period.

    ``deviation`` is measured after converting İş Yatırım's value back to KAP's
    measuring unit with the period's restatement factor; ``details.raw_deviation``
    is the unconverted one. Different scope (bank/insurer solo figures) → ``warn``.
    """
    checks: list[dict[str, Any]] = []
    for period in sort_periods_desc(set(kap_maps) & set(isy_maps)):
        kap_items = fs._canonical_maps({period: kap_maps[period]}).get(period, {})
        isy_items = fs._canonical_maps({period: isy_maps[period]}).get(period, {})
        factor = facts.factors.get(period) or {}
        for item in _KAP_VS_ISY_ITEMS:
            expected, actual = to_number(kap_items.get(item)), to_number(isy_items.get(item))
            if expected is None or actual is None or expected == 0:
                continue
            f = fs._factor_for(item, factor) if factor.get("balance") is not None else 1.0
            deviation = actual * f / expected - 1
            raw = actual / expected - 1
            if facts.isyatirim_scope != "match":
                status = "warn"
            elif abs(deviation) <= 0.005:
                status = "pass"
            elif abs(deviation) <= 0.02:
                status = "warn"
            else:
                status = "fail"
            checks.append(
                {
                    "check_name": f"fundamentals.kap_vs_isy.{item}",
                    "subject": f"{ticker} {period}",
                    "status": status,
                    "expected": expected,
                    "actual": actual,
                    "deviation": deviation,
                    "details": {
                        "ticker": ticker,
                        "period": period,
                        "raw_deviation": raw,
                        "restatement_factor": {k: v for k, v in factor.items() if v is not None} or None,
                        "restated": period in facts.restated_periods,
                        "isyatirim_scope": facts.isyatirim_scope,
                        "template": facts.template,
                    },
                }
            )
    return checks


async def restatement_reference(session: AsyncSession) -> dict[str, float]:
    """Cross-company IAS 29 factor per interim period from every stored İş Yatırım column."""
    rows = await FundamentalsRepository(session).isyatirim_profit_evidence()
    return fs.restatement_reference_from_evidence(rows)


async def cpi_factors(session: AsyncSession) -> dict[str, float]:
    """IAS 29 quarter factors (:func:`~src.adapters.financial_adapter.cpi_quarter_factors`)
    from the stored TÜİK monthly CPI changes."""
    rows = await MacroRepository(session).history(CPI_MONTHLY_SERIES, since=_CPI_SINCE)
    return cpi_quarter_factors({f"{r.observation_date:%Y-%m}": to_number(r.value) for r in rows})


async def _cached_cpi_factors(session: AsyncSession) -> dict[str, float]:
    """:func:`cpi_factors` for read paths (15 min single-flight in-process cache; ``{}`` on errors — single
    quarters and TTM then stay plain YTD differences)."""
    now = time.monotonic()
    at = _cpi_cache.get("at")
    if at is not None and now - at < _REFERENCE_CACHE_SECONDS:
        return dict(_cpi_cache["value"])
    state = _state.bind()
    assert state.cpi_lock is not None
    async with state.cpi_lock:
        now = time.monotonic()
        at = _cpi_cache.get("at")
        if at is not None and now - at < _REFERENCE_CACHE_SECONDS:
            return dict(_cpi_cache["value"])
        try:
            value = await cpi_factors(session)
        except Exception as e:
            logger.warning("fundamentals_cpi_factors_failed", error=_error_text(e))
            return {}
        _cpi_cache.update(at=time.monotonic(), value=value)
        return dict(value)


async def _cached_reference(session: AsyncSession) -> dict[str, float]:
    """:func:`restatement_reference` for read paths (15 min single-flight in-process cache; ``{}`` on errors)."""
    now = time.monotonic()
    at = _reference_cache.get("at")
    if at is not None and now - at < _REFERENCE_CACHE_SECONDS:
        return dict(_reference_cache["value"])
    state = _state.bind()
    assert state.reference_lock is not None
    async with state.reference_lock:
        now = time.monotonic()
        at = _reference_cache.get("at")
        if at is not None and now - at < _REFERENCE_CACHE_SECONDS:
            return dict(_reference_cache["value"])
        try:
            value = await restatement_reference(session)
        except Exception as e:  # never fails a read; views then convert with own ratios only
            logger.warning("fundamentals_restatement_reference_failed", error=_error_text(e))
            return {}
        _reference_cache.update(at=time.monotonic(), value=value)
        return dict(value)


async def persist_refresh(
    session: AsyncSession,
    company: Company,
    *,
    kap: Mapping[str, Any] | None,
    isy: Mapping[str, Any] | None,
    kap_error: str | None = None,
    isy_error: str | None = None,
    now: datetime | None = None,
    write_checks: bool = True,
    record_fetch: bool = True,
    reference: Mapping[str, float] | None = None,
) -> RefreshResult:
    """Write one refresh (either source may be missing) and rebuild the company's facts.

    Pure database work (no network); the caller commits. ``record_fetch=False``
    (offline rebuild from stored rows) leaves the manifest's fetch bookkeeping alone.
    ``reference`` (the cross-company IAS 29 factor per period) is read from the store
    when not given.
    """
    now = now or utcnow()
    ticker = company.ticker
    repo = FundamentalsRepository(session)
    result = RefreshResult(
        ticker=ticker, kap_ok=kap is not None, isy_ok=isy is not None, kap_error=kap_error, isy_error=isy_error
    )
    stored = await repo.statement_rows(company.id)
    manifest = Manifest.from_row(ticker, (await repo.manifests([ticker])).get(ticker))

    fresh_kap_rows = fs.kap_statement_rows(kap) if kap is not None else []
    rows_for_facts = _merge_rows(stored, fresh_kap_rows)
    kap_maps = fs.statement_maps_from_rows(rows_for_facts, SOURCE_KAP)
    fresh_isy_maps = fs.isyatirim_statement_maps(isy) if isy is not None else {}
    isy_maps = {**fs.statement_maps_from_rows(stored, SOURCE_ISYATIRIM), **fresh_isy_maps}
    kap_units = {
        str(fs._row_value(r, "period")): fs._kap_unit(fs._row_value(r, "presentation_unit"))[0]
        for r in rows_for_facts
        if fs._row_value(r, "source") == SOURCE_KAP
        and fs._row_value(r, "statement_type") == "balance_sheet"
        and fs._row_value(r, "presentation_unit")
    }
    kap_currencies = {
        str(fs._row_value(r, "period")): str(fs._row_value(r, "currency"))
        for r in rows_for_facts
        if fs._row_value(r, "source") == SOURCE_KAP and (fs._row_value(r, "currency") or "TRY") != "TRY"
    }
    stored_template = next((r.template for r in stored if r.source == SOURCE_KAP and r.template), None)
    template = fs.combined_template(kap or ({"template": stored_template} if stored_template else None), isy)
    if kap is None and isy is None and company.statement_template:
        template = company.statement_template
    fy = int(
        (kap or {}).get("fiscal_year_end_month")
        or company.fiscal_year_end_month
        or next((r.fiscal_year_end_month for r in stored), 12)
    )
    if reference is None:
        reference = await restatement_reference(session)
    facts = fs.build_canonical_facts(
        kap_maps, isy_maps, template=template, fiscal_year_end_month=fy, kap_units=kap_units,
        reference=fs.factors_by_label(ticker, reference),
        kap_currencies=kap_currencies,
    )
    result.template, result.isyatirim_scope = template, facts.isyatirim_scope

    fresh_rows: list[dict[str, Any]] = list(fresh_kap_rows)
    if isy is not None:
        restated = {p: spec for p, spec in facts.statement_restatements().items() if p in fresh_isy_maps}
        fresh_rows.extend(
            fs.isyatirim_statement_rows(
                isy,
                ticker=ticker,
                fiscal_year_end_month=fy,
                restated=restated,
                consolidation=_consolidation_for_isy(facts, [r for r in rows_for_facts if fs._row_value(r, "source") == SOURCE_KAP]),
            )
        )
    report_times = await repo.financial_report_times(company.id)
    if report_times:
        dates = published_dates({r["period"] for r in fresh_rows}, report_times, fiscal_year_end_month=fy,
                                label_lag_months=fs.SPECIAL_YEAR_LABEL_LAG.get(ticker, 0))
        for row in fresh_rows:
            if row["period"] in dates:
                row["published_at"] = dates[row["period"]]
                row["content_hash"] = fs.statement_content_hash(row)
    result.statements = await repo.upsert_statements(company.id, fresh_rows, touch=record_fetch)

    months: dict[str, int | None] = {}
    for period in facts.items:
        parsed = parse_period(period)
        months[period] = months_into_fiscal_year(parsed[1], fy) if parsed else None
    result.facts = await repo.upsert_facts(
        company.id, facts.items, months=months, sources=facts.sources, template=template, fiscal_year_end_month=fy
    )
    latest_capital = next(
        (items.get("paid_in_capital") for p, items in sorted(facts.items.items(), key=lambda kv: parse_period(kv[0]) or (0, 0), reverse=True)
         if items.get("paid_in_capital") is not None and statement_currency(facts.sources.get(p)) == "TRY"),
        None,
    )
    if kap is not None or isy is not None:
        await repo.update_company_fundamentals(
            company.id, fiscal_year_end_month=fy, statement_template=template, paid_in_capital=latest_capital
        )
    if write_checks and result.statements.changed and kap_maps and isy_maps:
        await repo.add_quality_checks(kap_vs_isy_checks(ticker, facts, kap_maps, isy_maps))

    payload = dict(manifest.payload)
    if not record_fetch:
        payload.update(rebuilt_at=_iso(now), template=template, fiscal_year_end_month=fy,
                       isyatirim_scope=facts.isyatirim_scope, rejected_keys=facts.rejected_keys,
                       skipped_periods=facts.skipped_periods, partial_periods=facts.partial_periods,
                       restated_periods={p: round(f, 6) for p, f in facts.restated_periods.items()},
                       restated_columns=facts.column_summary())
        rebuilt = Manifest(ticker=ticker, payload=payload)
        await repo.save_manifest(
            ticker, payload, fetched_at=rebuilt.last_success_at or now,
            expires_at=None,
        )
        result.ok = True
        return result
    payload.update(
        version=1,
        ticker=ticker,
        last_attempt_at=_iso(now),
        last_attempt_ok=kap is not None and isy is not None,
        template=template,
        fiscal_year_end_month=fy,
        isyatirim_scope=facts.isyatirim_scope,
        rejected_keys=facts.rejected_keys,
        skipped_periods=facts.skipped_periods,
        partial_periods=facts.partial_periods,
        restated_periods={p: round(f, 6) for p, f in facts.restated_periods.items()},
        restated_columns=facts.column_summary(),
        statements={
            "inserted": result.statements.inserted,
            "updated": result.statements.updated,
            "unchanged": result.statements.unchanged,
        },
        facts=result.facts,
    )
    if kap is not None:
        payload[SOURCE_KAP] = {
            "ok": True,
            "fetched_at": _iso(now),
            "periods": list(kap.get("periods") or []),
            "source_url": kap.get("source_url"),
            "error": None,
        }
    else:
        payload[SOURCE_KAP] = {**manifest.source(SOURCE_KAP), "ok": False, "error": kap_error}
    if isy is not None:
        payload[SOURCE_ISYATIRIM] = {
            "ok": True,
            "fetched_at": _iso(now),
            "periods": list(isy.get("periods") or []),
            "group": isy.get("group"),
            "template": isy.get("template"),
            "error": None,
        }
    else:
        payload[SOURCE_ISYATIRIM] = {**manifest.source(SOURCE_ISYATIRIM), "ok": False, "error": isy_error}
    failures = int(manifest.payload.get("consecutive_failures") or 0)
    payload["consecutive_failures"] = 0 if (kap is not None and isy is not None) else failures + 1
    new_manifest = Manifest(ticker=ticker, payload=payload)
    fetched_at = new_manifest.last_success_at or now
    await repo.save_manifest(
        ticker,
        payload,
        fetched_at=fetched_at,
        expires_at=None,
    )
    result.ok = kap is not None or isy is not None
    return result


async def record_failed_attempt(
    session: AsyncSession, ticker: str, *, kap_error: str | None, isy_error: str | None, now: datetime | None = None
) -> None:
    """Both providers failed: only the manifest changes (stored data untouched)."""
    now = now or utcnow()
    repo = FundamentalsRepository(session)
    manifest = Manifest.from_row(ticker, (await repo.manifests([ticker])).get(ticker))
    payload = dict(manifest.payload)
    payload.update(
        version=1,
        ticker=ticker,
        last_attempt_at=_iso(now),
        last_attempt_ok=False,
        consecutive_failures=int(manifest.payload.get("consecutive_failures") or 0) + 1,
    )
    payload[SOURCE_KAP] = {**manifest.source(SOURCE_KAP), "ok": False, "error": kap_error}
    payload[SOURCE_ISYATIRIM] = {**manifest.source(SOURCE_ISYATIRIM), "ok": False, "error": isy_error}
    fetched_at = manifest.last_success_at or now
    await repo.save_manifest(ticker, payload, fetched_at=fetched_at, expires_at=None)


async def rebuild_from_store(
    ticker: str,
    *,
    compute_ratios: bool = True,
    market: MarketInputs | None = None,
    session_factory: SessionFactory = async_session_factory,
    reference: Mapping[str, float] | None = None,
    cpi: Mapping[str, float] | None = None,
) -> RefreshResult:
    """Re-derive rows (restatement flags, published dates), facts, company columns and ratios
    from the stored statements — no provider request. Use after mapping changes."""
    ticker = ticker.strip().upper()
    started = time.monotonic()
    async with session_factory() as session:
        repo = FundamentalsRepository(session)
        company = await repo.company_by_ticker(ticker)
        if company is None:
            return RefreshResult(ticker=ticker, skipped="not_tracked")
        rows = await repo.statement_rows(company.id)
        kap = fs.kap_summary_from_rows(rows)
        isy = fs.isyatirim_table_from_rows(rows)
        if kap is None and isy is None:
            return RefreshResult(ticker=ticker, skipped="empty")
        result = await persist_refresh(
            session, company, kap=kap, isy=isy, record_fetch=False, write_checks=False, reference=reference
        )
        if compute_ratios and result.facts:
            inputs = market if market is not None else (await load_market_inputs([ticker], session=session)).get(ticker)
            result.ratios = await compute_company_ratios(session, company, inputs, cpi=cpi)
        await session.commit()
    result.duration_seconds = time.monotonic() - started
    return result


async def rebuild_all_from_store(
    tickers: Sequence[str] | None = None,
    *,
    compute_ratios: bool = True,
    session_factory: SessionFactory = async_session_factory,
) -> dict[str, Any]:
    """:func:`rebuild_from_store` for every company with stored statements (or ``tickers``).

    One cross-company IAS 29 reference and one market scan for the batch; one commit
    per company. Returns per-company summaries plus totals.
    """
    async with session_factory() as session:
        repo = FundamentalsRepository(session)
        reference = await restatement_reference(session)
        cpi = await cpi_factors(session) if compute_ratios else None
        with_rows = set(await repo.companies_with_statements())
        companies = [
            c for c in await repo.companies(tickers=tickers, active_only=False, stocks_only=False) if c.id in with_rows
        ]
    market = await load_market_inputs([c.ticker for c in companies]) if compute_ratios and companies else {}
    summaries: dict[str, Any] = {}
    totals = {"statements_updated": 0, "statements_inserted": 0, "facts": 0, "ratios": 0, "failed": 0}
    for company in companies:
        try:
            result = await rebuild_from_store(
                company.ticker, compute_ratios=compute_ratios, market=market.get(company.ticker),
                session_factory=session_factory, reference=reference, cpi=cpi,
            )
        except Exception as e:
            totals["failed"] += 1
            summaries[company.ticker] = {"ok": False, "error": _error_text(e)}
            logger.warning("fundamentals_rebuild_failed", ticker=company.ticker, error=_error_text(e))
            continue
        summaries[company.ticker] = result.summary()
        if result.statements is not None:
            totals["statements_updated"] += result.statements.updated
            totals["statements_inserted"] += result.statements.inserted
        totals["facts"] += result.facts
        totals["ratios"] += result.ratios
    return {"companies": len(companies), **totals, "reference": {p: round(f, 6) for p, f in sorted(reference.items())},
            "results": summaries}


async def _refresh(
    ticker: str,
    *,
    max_age: timedelta | None,
    compute_ratios: bool,
    market: MarketInputs | None,
    session_factory: SessionFactory,
    reference: Mapping[str, float] | None = None,
    cpi: Mapping[str, float] | None = None,
) -> RefreshResult:
    started = time.monotonic()
    now = utcnow()
    async with session_factory() as session:
        repo = FundamentalsRepository(session)
        company = await repo.company_by_ticker(ticker)
        manifest = Manifest.from_row(ticker, (await repo.manifests([ticker])).get(ticker)) if company else None
    if company is None:
        return RefreshResult(ticker=ticker, skipped="not_tracked")
    if max_age is not None and manifest is not None and manifest.refreshed_at is not None:
        if now - _aware_utc(manifest.refreshed_at) < max_age:
            return RefreshResult(ticker=ticker, ok=True, skipped="fresh")

    kap, isy, kap_error, isy_error = await fetch_sources(ticker, int(company.fiscal_year_end_month or 12))
    async with session_factory() as session:
        if kap is None and isy is None:
            await record_failed_attempt(session, ticker, kap_error=kap_error, isy_error=isy_error, now=now)
            await session.commit()
            result = RefreshResult(ticker=ticker, kap_error=kap_error, isy_error=isy_error)
        else:
            company = await FundamentalsRepository(session).company_by_ticker(ticker)
            assert company is not None
            result = await persist_refresh(
                session,
                company,
                kap=kap,
                isy=isy,
                kap_error=kap_error,
                isy_error=isy_error,
                now=now,
                reference=reference,
            )
            if compute_ratios and result.facts:
                inputs = market
                if inputs is None:
                    inputs = (await load_market_inputs([ticker], session=session)).get(ticker)
                result.ratios = await compute_company_ratios(session, company, inputs, cpi=cpi)
            await session.commit()
    result.kap, result.isy = kap, isy
    result.duration_seconds = time.monotonic() - started
    logger.info("fundamentals_refreshed", ticker=ticker, **{k: v for k, v in result.summary().items() if k != "ok"},
                ok=result.ok)
    return result


async def refresh_company_statements(
    ticker: str,
    *,
    max_age: timedelta | None = None,
    compute_ratios: bool = True,
    market: MarketInputs | None = None,
    session_factory: SessionFactory = async_session_factory,
    reference: Mapping[str, float] | None = None,
    cpi: Mapping[str, float] | None = None,
) -> RefreshResult:
    """Fetch KAP + İş Yatırım for ``ticker`` and store statements/facts (and ratios).

    Single-flight per ticker (concurrent callers share one refresh) and shielded:
    a cancelled caller (client went away, timeout) does not abort the write.
    ``max_age`` skips companies refreshed more recently than that.
    """
    ticker = ticker.strip().upper()
    state = _state.bind()
    task = state.refresh_tasks.get(ticker)
    if task is None or task.done():
        task = asyncio.get_running_loop().create_task(
            _refresh(
                ticker,
                max_age=max_age,
                compute_ratios=compute_ratios,
                market=market,
                session_factory=session_factory,
                reference=reference,
                cpi=cpi,
            ),
            name=f"fundamentals-refresh:{ticker}",
        )
        state.refresh_tasks[ticker] = task
        task.add_done_callback(functools.partial(_forget_task, ticker))
    return await asyncio.shield(task)


def _forget_task(ticker: str, task: asyncio.Task[RefreshResult]) -> None:
    if _state.refresh_tasks.get(ticker) is task:
        del _state.refresh_tasks[ticker]
    if not task.cancelled() and task.exception() is not None:
        logger.warning("fundamentals_refresh_failed", ticker=ticker, error=repr(task.exception()))


def start_background_refresh(ticker: str, session_factory: SessionFactory = async_session_factory) -> None:
    """Tracked background refresh (the API's live path stores what it just fetched)."""

    async def run() -> None:
        try:
            await refresh_company_statements(ticker, session_factory=session_factory)
        except Exception as e:  # logged; readers fall back to the store
            logger.warning("fundamentals_background_refresh_failed", ticker=ticker, error=_error_text(e))

    task = asyncio.get_running_loop().create_task(run(), name=f"fundamentals-bg:{ticker}")
    _track_background_task(task, f"fundamentals-bg:{ticker}")


# ---------------------------------------------------------------------------
# Market inputs and ratios
# ---------------------------------------------------------------------------

def _quote_time(quote: Any) -> datetime | None:
    return getattr(quote, "quote_time", None) or getattr(quote, "fetched_at", None)


async def load_market_inputs(
    tickers: Sequence[str],
    *,
    session: AsyncSession | None = None,
    session_factory: SessionFactory = async_session_factory,
    scan: Callable[..., Awaitable[dict[str, dict[str, Any]]]] | None = None,
) -> dict[str, MarketInputs]:
    """Price and share evidence per ticker.

    Price: the ``quotes`` table (market store) when its row is recent
    (``FUNDAMENTALS_QUOTE_MAX_AGE_HOURS``), else TradingView's scanner close.
    Share evidence (TradingView ``total_shares_outstanding`` and
    ``market_cap_basic`` ÷ previous close) always comes from one scanner request.
    """
    wanted = sorted({t.strip().upper() for t in tickers if t and t.strip()})
    if not wanted:
        return {}
    quotes: dict[str, Any] = {}
    try:
        if session is not None:
            quotes = await FundamentalsRepository(session).quotes(wanted)
        else:
            async with session_factory() as own:
                quotes = await FundamentalsRepository(own).quotes(wanted)
    except Exception as e:
        logger.warning("fundamentals_quotes_unavailable", error=_error_text(e))
    rows: dict[str, dict[str, Any]] = {}
    try:
        rows = await (scan or tradingview_scan)(wanted, _TV_MARKET_COLUMNS)
    except Exception as e:
        logger.warning("fundamentals_tradingview_scan_failed", error=_error_text(e), tickers=len(wanted))
    now = utcnow()
    max_age = timedelta(hours=settings.fundamentals_quote_max_age_hours)
    result: dict[str, MarketInputs] = {}
    for ticker in wanted:
        row = rows.get(ticker) or {}
        close = to_number(row.get("close"))
        change = to_number(row.get("change_abs"))
        prev_close = close - change if close is not None and change is not None else None
        tv_cap = to_number(row.get("market_cap_basic"))
        implied = None
        if tv_cap is not None and tv_cap > 0:
            basis = prev_close if prev_close is not None and prev_close > 0 else close
            implied = tv_cap / basis if basis else None
        price, price_source, price_time = None, None, None
        quote = quotes.get(ticker)
        quote_last = to_number(getattr(quote, "last", None)) if quote is not None else None
        quote_at = _quote_time(quote) if quote is not None else None
        if quote_last is not None and quote_last > 0 and quote_at is not None and now - quote_at <= max_age:
            price, price_source, price_time = quote_last, "quotes", _iso(quote_at)
        elif close is not None and close > 0:
            price, price_source, price_time = close, "tradingview", _iso(now)
        if price is None and implied is None and to_number(row.get("total_shares_outstanding")) is None:
            continue
        book_fq = to_number(row.get("price_book_fq"))
        period = row.get("fiscal_period_current")
        result[ticker] = MarketInputs(
            price=price,
            price_source=price_source,
            price_time=price_time,
            total_shares=to_number(row.get("total_shares_outstanding")),
            implied_shares=implied,
            provider_market_cap=tv_cap,
            provider_pe=to_number(row.get("price_earnings_ttm")),
            provider_pb=book_fq if book_fq is not None else to_number(row.get("price_book_ratio")),
            provider_revenue_ttm=to_number(row.get("total_revenue_ttm")),
            provider_net_income_ttm=to_number(row.get("net_income_ttm")),
            provider_period=str(period) if period else None,
        )
    return result


def facts_by_period(rows: Iterable[FinancialFact]) -> tuple[dict[str, dict[str, float | None]], dict[str, dict[str, Any]]]:
    items: dict[str, dict[str, float | None]] = {}
    sources: dict[str, dict[str, Any]] = {}
    for row in rows:
        items[row.period] = {column: to_number(getattr(row, column)) for column in FACT_COLUMNS}
        sources[row.period] = dict(row.sources_json or {})
    return items, sources


def shares_check(ticker: str, paid_in_capital: float | None, market: MarketInputs | None) -> dict[str, Any] | None:
    """``fundamentals.shares.paid_in_capital_vs_tradingview`` (BIST: 1 TL nominal → capital = share count)."""
    capital = to_number(paid_in_capital)
    reported = to_number(market.total_shares) if market else None
    if capital is None or capital <= 0 or reported is None or reported <= 0:
        return None
    deviation = reported / capital - 1
    implied = to_number(market.implied_shares) if market else None
    status = "pass" if abs(deviation) <= 0.01 else "warn" if abs(deviation) <= 0.15 else "fail"
    shares, source, notes = choose_shares(capital, market)
    return {
        "check_name": "fundamentals.shares.paid_in_capital_vs_tradingview",
        "subject": ticker,
        "status": status,
        "expected": capital,
        "actual": reported,
        "deviation": deviation,
        "details": {
            "ticker": ticker,
            "tradingview_total_shares": reported,
            "tradingview_implied_shares": implied,
            "implied_deviation": (implied / capital - 1) if implied else None,
            "shares_used": shares,
            "shares_source": source,
            "notes": notes,
        },
    }


_PE_LIMITS = (0.05, 0.10)  # pass ≤ 5 %, warn ≤ 10 %, fail above (the IAS 29 interim bug read +10…16 %)
_PB_LIMITS = (0.02, 0.10)
_TTM_LIMITS = (0.02, 0.05)
_IMPLAUSIBLE_QUARTER_SHARE = 0.2  # a derived quarter below 20 % of the median quarter → warn
_NEGATIVE_QUARTER_NOISE = 0.005  # negative revenue quarters smaller than this share of the median → noise


def _check_status(deviation: float, limits: tuple[float, float]) -> str:
    pass_limit, warn_limit = limits
    return "pass" if abs(deviation) <= pass_limit else "warn" if abs(deviation) <= warn_limit else "fail"


def _tradingview_period(value: str | None) -> str | None:
    """TradingView ``fiscal_period_current`` (``"2026-Q2"``) → ``"2026/06"`` (calendar quarters)."""
    parsed = parse_period(str(value or "").replace("-", ""))
    return period_label(*parsed) if parsed is not None else None


def ratio_checks(ticker: str, rows: Sequence[Mapping[str, Any]], market: MarketInputs | None) -> list[dict[str, Any]]:
    """Our newest P/E (TTM) and P/B against TradingView's own ratios.

    TradingView's P/E is price / TTM EPS and ``price_book_fq`` uses the latest quarter's
    equity — like our valuation, which always takes the latest balance sheet. Our TTM
    is on the first-published basis (each cumulative period in its own measuring unit);
    a P/E more than 10 % away fails.
    """
    if market is None:
        return []
    checks: list[dict[str, Any]] = []
    latest = {basis: next((r for r in rows if r["basis"] == basis), None) for basis in ("ttm", "annual")}
    pb_row = latest["ttm"] if latest["ttm"] and latest["ttm"].get("pb_ratio") is not None else latest["annual"]
    pairs = (
        ("pe_vs_tradingview", latest["ttm"], "pe_ratio", market.provider_pe, _PE_LIMITS),
        ("pb_vs_tradingview", pb_row, "pb_ratio", market.provider_pb, _PB_LIMITS),
    )
    for name, row, column, provider, limits in pairs:
        ours = to_number(row.get(column)) if row else None
        theirs = to_number(provider)
        if ours is None or theirs is None or theirs <= 0:
            continue
        deviation = ours / theirs - 1
        status = _check_status(deviation, limits)
        checks.append(
            {
                "check_name": f"fundamentals.ratios.{name}",
                "subject": ticker,
                "status": status,
                "expected": theirs,
                "actual": ours,
                "deviation": deviation,
                "details": {"ticker": ticker, "period": row["period"] if row else None,
                            "basis": row["basis"] if row else None, "price": market.price,
                            "limits": {"pass": limits[0], "warn": limits[1]}},
            }
        )
    return checks


def ttm_checks(ticker: str, rows: Sequence[Mapping[str, Any]], market: MarketInputs | None) -> list[dict[str, Any]]:
    """``fundamentals.ttm_vs_tradingview``: our newest TTM revenue / parent net income vs TradingView's.

    TradingView's ``total_revenue_ttm`` / ``net_income_ttm`` (parent share). A different
    latest fiscal period (TradingView not updated yet) only warns.
    """
    if market is None:
        return []
    row = next((r for r in rows if r["basis"] == "ttm" and (r.get("inputs_json") or {}).get("flows")), None)
    if row is None:
        return []
    flows = row["inputs_json"]["flows"]
    parent = flows.get("net_income_parent")
    tv_period = _tradingview_period(market.provider_period)
    same_period = tv_period is None or tv_period == row["period"]
    checks: list[dict[str, Any]] = []
    for item, ours_raw, theirs_raw in (
        ("revenue", flows.get("revenue"), market.provider_revenue_ttm),
        ("net_income", parent if parent is not None else flows.get("net_income"), market.provider_net_income_ttm),
    ):
        ours, theirs = to_number(ours_raw), to_number(theirs_raw)
        if ours is None or theirs is None or theirs == 0:
            continue
        deviation = ours / theirs - 1
        checks.append(
            {
                "check_name": "fundamentals.ttm_vs_tradingview",
                "subject": f"{ticker} {item}",
                "status": _check_status(deviation, _TTM_LIMITS) if same_period else "warn",
                "expected": theirs,
                "actual": ours,
                "deviation": deviation,
                "details": {"ticker": ticker, "item": item, "period": row["period"], "tradingview_period": tv_period,
                            "same_period": same_period, "ttm_quarters": row.get("ttm_quarters"),
                            "flow_periods": row["inputs_json"].get("flow_periods"),
                            "limits": {"pass": _TTM_LIMITS[0], "warn": _TTM_LIMITS[1]}},
            }
        )
    return checks


def derived_quarter_check(
    ticker: str,
    items_by_period: Mapping[str, Mapping[str, Any]],
    fiscal_year_end_month: int = 12,
    quarter_factors: Mapping[str, float] | None = None,
) -> dict[str, Any] | None:
    """``fundamentals.derived_quarter_negative``: single quarters derived from the cumulative facts.

    A quarter (YTD − previous YTD of the same fiscal year) with negative revenue means the
    two cumulative figures are on different bases (e.g. an IAS 29 re-expressed comparative
    next to a first-published figure: AEFES 2023/Q4 −19.1 bn) → ``fail`` (amounts below
    0.5 % of the median quarter are rounding noise). Negative EBITDA quarters are listed
    too but only ``warn`` — genuine operating losses exist (holdings, airlines' first
    quarters) — as does a revenue quarter below 20 % of the median quarter (TUPRS 2024/Q4
    11.5 bn before the fix).
    """
    periods = sort_periods_desc(p for p in items_by_period if parse_period(p) is not None)
    if not periods:
        return None
    revenue = {p: to_number(items_by_period[p].get("revenue")) for p in periods}
    ebitda: dict[str, float | None] = {}
    for p in periods:
        operating = to_number(items_by_period[p].get("operating_profit"))
        d_and_a = to_number(items_by_period[p].get("depreciation_amortization"))
        ebitda[p] = operating + d_and_a if operating is not None and d_and_a is not None else None
    quarters = {"revenue": discrete_quarter_values(revenue, fiscal_year_end_month, quarter_factors),
                "ebitda": discrete_quarter_values(ebitda, fiscal_year_end_month, quarter_factors)}
    positive_revenue = sorted(v for v in quarters["revenue"].values() if v is not None and v > 0)
    typical = statistics.median(positive_revenue) if positive_revenue else None
    noise = _NEGATIVE_QUARTER_NOISE * typical if typical else 0.0
    negatives: list[dict[str, Any]] = [
        {"period": p, "item": item, "value": v}
        for item, values in quarters.items() for p, v in values.items()
        if v is not None and v < 0 and (item != "revenue" or -v > noise)
    ]
    implausible = [
        {"period": p, "item": "revenue", "value": v, "median_quarter": typical}
        for p, v in quarters["revenue"].items()
        if v is not None and typical and 0 <= v < _IMPLAUSIBLE_QUARTER_SHARE * typical
    ]
    derived = sum(1 for values in quarters.values() for v in values.values() if v is not None)
    if not derived:
        return None
    negative_revenue = [n for n in negatives if n["item"] == "revenue"]
    status = "fail" if negative_revenue else "warn" if negatives or implausible else "pass"
    worst = min((float(n["value"]) for n in negative_revenue), default=None)
    return {
        "check_name": "fundamentals.derived_quarter_negative",
        "subject": ticker,
        "status": status,
        "expected": 0,
        "actual": worst,
        "deviation": None,
        "details": {"ticker": ticker, "quarters_checked": derived, "negative": sorted(negatives, key=lambda n: n["period"]),
                    "implausible": sorted(implausible, key=lambda n: n["period"])},
    }


def accuracy_checks(
    ticker: str,
    items_by_period: Mapping[str, Mapping[str, Any]],
    rows: Sequence[Mapping[str, Any]],
    market: MarketInputs | None,
    *,
    fiscal_year_end_month: int = 12,
    quarter_factors: Mapping[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Every fundamentals accuracy check of one company (``data_quality_checks`` rows).

    TradingView P/E and P/B, TTM revenue / net income vs TradingView, paid-in capital
    vs TradingView's share count, and derived quarters that cannot be real.
    """
    checks = [*ratio_checks(ticker, rows, market), *ttm_checks(ticker, rows, market)]
    quarter = derived_quarter_check(ticker, items_by_period, fiscal_year_end_month, quarter_factors)
    if quarter is not None:
        checks.append(quarter)
    if items_by_period and market is not None:
        latest = sort_periods_desc(items_by_period)[0]
        shares = shares_check(ticker, items_by_period[latest].get("paid_in_capital"), market)
        if shares is not None:
            checks.append(shares)
    return checks


async def compute_company_ratios(
    session: AsyncSession,
    company: Company,
    market: MarketInputs | None,
    *,
    write_checks: bool = False,
    cpi: Mapping[str, float] | None = None,
) -> int:
    """Recompute every ``financial_ratios`` row of ``company`` from its stored facts (caller commits).

    ``write_checks``: also record the accuracy checks (:func:`accuracy_checks`; the daily
    ratio job does — one row per check, subject and Istanbul day — ad-hoc recomputes do not).
    """
    repo = FundamentalsRepository(session)
    fact_rows = await repo.facts(company.id)
    if not fact_rows:
        return 0
    items, sources = facts_by_period(fact_rows)
    fy = int(fact_rows[0].fiscal_year_end_month or company.fiscal_year_end_month or 12)
    template = fact_rows[0].template or company.statement_template or "industrial"
    quarter_factors = (
        fs.ias29_quarter_factors(
            True, fs.factors_by_label(company.ticker, cpi if cpi is not None else await cpi_factors(session))
        )
        if fs.applies_ias29_sources(sources, fy)
        else None
    )
    rows = ratio_rows(
        items, fiscal_year_end_month=fy, template=template, market=market, sources_by_period=sources,
        quarter_factors=quarter_factors,
    )
    written = await repo.replace_ratios(company.id, rows)
    # The checks compare TL amounts with TradingView's.
    if write_checks and all(statement_currency(summary) == "TRY" for summary in sources.values()):
        checks = accuracy_checks(
            company.ticker, items, rows, market, fiscal_year_end_month=fy, quarter_factors=quarter_factors
        )
        if checks:
            await repo.add_quality_checks(checks)  # one row per check, subject and day
    return written


async def recompute_ratios(
    tickers: Sequence[str] | None = None,
    *,
    session_factory: SessionFactory = async_session_factory,
    market: Mapping[str, MarketInputs] | None = None,
    write_checks: bool = False,
) -> dict[str, Any]:
    """Ratios for every company with facts (or ``tickers``): one market scan, one commit per company."""
    async with session_factory() as session:
        repo = FundamentalsRepository(session)
        with_facts = set(await repo.companies_with_facts())
        companies = [
            c for c in await repo.companies(tickers=tickers, stocks_only=False, active_only=tickers is None)
            if c.id in with_facts
        ]
        cpi = await cpi_factors(session) if companies else None
    inputs = dict(market) if market is not None else await load_market_inputs([c.ticker for c in companies])
    written = failed = 0
    errors: dict[str, str] = {}
    for company in companies:
        try:
            async with session_factory() as session:
                written += await compute_company_ratios(
                    session, company, inputs.get(company.ticker), write_checks=write_checks, cpi=cpi
                )
                await session.commit()
        except Exception as e:
            failed += 1
            errors[company.ticker] = _error_text(e)
            logger.warning("fundamentals_ratios_failed", ticker=company.ticker, error=_error_text(e))
    priced = sum(1 for c in companies if (inputs.get(c.ticker) and inputs[c.ticker].price is not None))
    return {
        "companies": len(companies),
        "ratios_written": written,
        "failed": failed,
        "priced": priced,
        "errors": dict(list(errors.items())[:20]),
    }


# ---------------------------------------------------------------------------
# Store-first reads
# ---------------------------------------------------------------------------

@dataclass
class StoreState:
    """What the store holds for one ticker (loaded in one short session)."""

    ticker: str
    company: Company | None = None
    manifest: Manifest | None = None
    rows: list[FinancialStatement] = field(default_factory=list)
    facts: list[FinancialFact] = field(default_factory=list)
    #: cross-company IAS 29 factor per interim period (:func:`restatement_reference`)
    reference: dict[str, float] = field(default_factory=dict)
    #: CPI quarter factors (:func:`cpi_factors`) for IAS 29 reporters' single quarters / TTM
    cpi_factors: dict[str, float] = field(default_factory=dict)

    @property
    def tracked(self) -> bool:
        return self.company is not None

    @property
    def refreshed_at(self) -> datetime | None:
        if self.manifest is not None and self.manifest.refreshed_at is not None:
            return self.manifest.refreshed_at
        return max((r.fetched_at for r in self.rows), default=None) if self.rows else None

    def is_fresh(self, max_age: timedelta, now: datetime) -> bool:
        refreshed = self.refreshed_at
        return refreshed is not None and _aware_utc(now) - _aware_utc(refreshed) <= max_age

    def recently_attempted(self, now: datetime) -> bool:
        """A refresh failed moments ago: readers serve the store instead of retrying the providers."""
        if self.manifest is None or self.manifest.last_attempt_ok:
            return False
        attempted = self.manifest.last_attempt_at
        return attempted is not None and _aware_utc(now) - _aware_utc(attempted) < _API_RETRY_COOLDOWN

    def sources(self) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Adapter payloads of the latest fetch (manifest periods; every stored period without one)."""
        kap_periods = self.manifest.periods(SOURCE_KAP) if self.manifest else None
        isy_periods = self.manifest.periods(SOURCE_ISYATIRIM) if self.manifest else None
        kap = fs.kap_summary_from_rows(self.rows, set(kap_periods) if kap_periods else None)
        isy = fs.isyatirim_table_from_rows(self.rows, set(isy_periods) if isy_periods else None)
        return kap, isy

    def meta(
        self, served_from: ServedFrom, *, stale: bool = False, notes: Sequence[str] = (), as_of: str | None = None
    ) -> DataMeta:
        sources = {r.source for r in self.rows}
        source = "+".join(s for s in (SOURCE_KAP, SOURCE_ISYATIRIM) if s in sources) or "kap+isyatirim"
        kap_url = self.manifest.source(SOURCE_KAP).get("source_url") if self.manifest else None
        kap_url = kap_url or next((r.source_url for r in self.rows if r.source == SOURCE_KAP and r.source_url), None)
        return DataMeta(
            source=source,
            fetched_at=self.refreshed_at or (self.manifest.last_success_at if self.manifest else None) or utcnow(),
            source_url=kap_url or ISYATIRIM_COMPANY_CARD_URL.format(ticker=self.ticker),
            as_of=as_of or next(iter(sort_periods_desc({r.period for r in self.rows})), None),
            served_from=served_from,
            stale=stale,
            notes=list(notes),
            refreshing=REFRESHING_NOTE in notes,
        )


async def load_store(
    ticker: str, *, with_facts: bool = False, session_factory: SessionFactory = async_session_factory
) -> StoreState:
    state = StoreState(ticker=ticker)
    async with session_factory() as session:
        repo = FundamentalsRepository(session)
        # also converts live payloads of untracked tickers
        state.reference = fs.factors_by_label(ticker, await _cached_reference(session))
        state.cpi_factors = fs.factors_by_label(ticker, await _cached_cpi_factors(session))
        company = await repo.company_by_ticker(ticker)
        if company is None:
            return state
        state.company = company
        state.manifest = Manifest.from_row(ticker, (await repo.manifests([ticker])).get(ticker))
        state.rows = await repo.statement_rows(company.id)
        if with_facts:
            state.facts = await repo.facts(company.id)
    return state


def _live_meta(ticker: str, kap: Mapping[str, Any] | None, isy: Mapping[str, Any] | None, as_of: Any) -> DataMeta:
    source = "+".join(name for name, present in ((SOURCE_KAP, kap), (SOURCE_ISYATIRIM, isy)) if present) or SOURCE_KAP
    return DataMeta(
        source=source,
        fetched_at=utcnow(),
        source_url=(kap or {}).get("source_url") or ISYATIRIM_COMPANY_CARD_URL.format(ticker=ticker),
        as_of=str(as_of) if as_of else None,
        served_from="live",
    )


def _is_error(payload: Any) -> bool:
    return isinstance(payload, dict) and bool(payload.get("error"))


class _StillFetching(Exception):
    """The provider needs longer than a visitor should wait, and there are stored figures to show."""


def _stale_reason(error: BaseException) -> str:
    return REFRESHING_NOTE if isinstance(error, _StillFetching) else _STALE_NOTE


async def _live_sources(
    ticker: str, isy_wait: float, copy_wait: float | None = None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Adapter sources within the view's latency budget; the full fetch is stored in the background.

    ``copy_wait``: the shorter budget of a view that has stored figures to show instead.
    """
    budget = asyncio.timeout(settings.fundamentals_live_timeout_seconds if copy_wait is None else copy_wait)
    try:
        async with budget:
            return await fs._load_statement_sources(ticker, isy_wait=isy_wait)
    except TimeoutError as e:
        if budget.expired() and copy_wait is not None:
            raise _StillFetching from e
        raise


async def _store_first_view(
    ticker: str,
    *,
    build: Callable[
        [dict[str, Any] | None, dict[str, Any] | None, Mapping[str, float], Mapping[str, float]], dict[str, Any]
    ],
    isy_wait: float,
    message: str,
    event: str,
    session_factory: SessionFactory,
    copy_wait: float | None = None,
) -> dict[str, Any]:
    now = utcnow()
    max_age = timedelta(hours=settings.fundamentals_max_age_statements_hours)
    try:
        store = await load_store(ticker, session_factory=session_factory)
    except Exception as e:  # database down: behave like before (live only)
        logger.warning("fundamentals_store_unavailable", ticker=ticker, error=_error_text(e))
        store = StoreState(ticker=ticker)

    def from_store(served_from: ServedFrom, stale: bool, notes: Sequence[str] = ()) -> dict[str, Any]:
        kap, isy = store.sources()
        payload = build(kap, isy, store.reference, store.cpi_factors)
        return with_meta(payload, store.meta(served_from, stale=stale, notes=notes, as_of=payload.get("as_of")))

    if store.rows and store.is_fresh(max_age, now):
        return from_store("store", False)
    if store.rows and store.recently_attempted(now):
        return from_store("stale", True, [_STALE_NOTE])
    try:
        if store.tracked:
            start_background_refresh(ticker, session_factory)
        kap, isy = await _live_sources(ticker, isy_wait, copy_wait if store.rows else None)
        payload = build(kap, isy, store.reference, store.cpi_factors)
        return with_meta(payload, _live_meta(ticker, kap, isy, payload.get("as_of")))
    except SymbolNotFoundError as e:
        if store.rows:
            return from_store("stale", True, [_STALE_NOTE])
        return _failure(e, message, event, ticker, data=[])
    except Exception as e:
        if store.rows:
            logger.info("fundamentals_served_stale", ticker=ticker, error=_error_text(e))
            return from_store("stale", True, [_stale_reason(e)])
        return _failure(e, message, event, ticker, data=[])


async def get_statement_view(
    ticker: str,
    *,
    section: str,
    quarterly: bool = False,
    session_factory: SessionFactory = async_session_factory,
    copy_wait: float | None = None,
) -> dict[str, Any]:
    """``/fundamentals/{t}/balance-sheet`` (``section="balance"``) and ``/income-statement`` (``"income"``)."""
    ticker = ticker.strip().upper()

    def build(
        kap: dict[str, Any] | None, isy: dict[str, Any] | None, reference: Mapping[str, float], cpi: Mapping[str, float]
    ) -> dict[str, Any]:
        return fs.build_statement_view(
            ticker, kap, isy, quarterly=quarterly, section=section, reference=reference, cpi_factors=cpi
        )

    return await _store_first_view(
        ticker,
        build=build,
        isy_wait=fs._ISY_WAIT_STATEMENTS if quarterly else 0.0,
        message=_MSG_STATEMENTS,
        event="fundamentals_balance_sheet_error" if section == "balance" else "fundamentals_income_stmt_error",
        session_factory=session_factory,
        copy_wait=copy_wait,
    )


async def get_cashflow_view(
    ticker: str,
    *,
    quarterly: bool = False,
    session_factory: SessionFactory = async_session_factory,
    copy_wait: float | None = None,
) -> dict[str, Any]:
    """``/fundamentals/{t}/cashflow``."""
    ticker = ticker.strip().upper()

    def build(
        kap: dict[str, Any] | None, isy: dict[str, Any] | None, reference: Mapping[str, float], cpi: Mapping[str, float]
    ) -> dict[str, Any]:
        return fs.build_cashflow_view(ticker, kap, isy, quarterly=quarterly, reference=reference, cpi_factors=cpi)

    return await _store_first_view(
        ticker,
        build=build,
        isy_wait=fs._ISY_WAIT_RATIOS,
        message=_MSG_CASHFLOW,
        event="fundamentals_cashflow_error",
        session_factory=session_factory,
        copy_wait=copy_wait,
    )


def _facts_sources_label(sources: Mapping[str, Mapping[str, Any]]) -> list[str]:
    used: set[str] = set()
    for summary in sources.values():
        for key, value in summary.items():
            if key in ("balance", "income", "cashflow") and isinstance(value, str):
                used.update(value.split("+"))
    return [label for code, label in ((SOURCE_KAP, fs._SOURCE_KAP), (SOURCE_ISYATIRIM, fs._SOURCE_ISY)) if code in used]


async def _market_snapshot(ticker: str, company: Company | None, session_factory: SessionFactory) -> dict[str, Any]:
    """Live price snapshot; the stored quote when the live one fails (shares then come from the capital)."""
    snapshot = await fs.live_market_snapshot(ticker)
    if snapshot.get("last_price") is not None or company is None:
        return snapshot
    try:
        async with session_factory() as session:
            quote = (await FundamentalsRepository(session).quotes([ticker])).get(ticker)
    except Exception:
        return snapshot
    last = to_number(getattr(quote, "last", None)) if quote is not None else None
    return {"last_price": last} if last is not None else snapshot


async def get_live_ratios_view(
    ticker: str, *, session_factory: SessionFactory = async_session_factory, copy_wait: float | None = None
) -> dict[str, Any]:
    """``/fundamentals/{t}/live-ratios``: stored facts (fresh) + live price; live statements otherwise."""
    ticker = ticker.strip().upper()
    now = utcnow()
    max_age = timedelta(hours=settings.fundamentals_max_age_statements_hours)
    try:
        store = await load_store(ticker, with_facts=True, session_factory=session_factory)
    except Exception as e:
        logger.warning("fundamentals_store_unavailable", ticker=ticker, error=_error_text(e))
        store = StoreState(ticker=ticker)

    async def from_store(served_from: ServedFrom, stale: bool, notes: Sequence[str] = ()) -> dict[str, Any]:
        assert store.company is not None
        items, sources = facts_by_period(store.facts)
        fy = int(store.facts[0].fiscal_year_end_month or 12)
        template = store.facts[0].template or store.company.statement_template or "industrial"
        snapshot = await _market_snapshot(ticker, store.company, session_factory)
        payload = fs.build_live_ratios_view(
            ticker, items, template=template, fiscal_year_end_month=fy, snapshot=snapshot,
            sources=_facts_sources_label(sources) or [fs._SOURCE_KAP],
            quarter_factors=fs.ias29_quarter_factors(fs.applies_ias29_sources(sources, fy), store.cpi_factors),
            sources_by_period=sources,
        )
        return with_meta(payload, store.meta(served_from, stale=stale, notes=notes, as_of=payload.get("as_of")))

    if store.facts and store.is_fresh(max_age, now):
        return await from_store("store", False)
    if store.facts and store.recently_attempted(now):
        return await from_store("stale", True, [_STALE_NOTE])
    try:
        if store.tracked:
            start_background_refresh(ticker, session_factory)
        kap, isy = await _live_sources(ticker, fs._ISY_WAIT_RATIOS, copy_wait if store.facts else None)
        facts = fs.facts_from_sources(kap, isy, reference=store.reference)
        snapshot = await fs.live_market_snapshot(ticker)
        payload = fs.build_live_ratios_view(
            ticker, facts.items, template=facts.template, fiscal_year_end_month=facts.fiscal_year_end_month,
            snapshot=snapshot,
            sources=[s for s, present in ((fs._SOURCE_KAP, kap), (fs._SOURCE_ISY, isy)) if present],
            quarter_factors=fs.ias29_quarter_factors(
                fs.applies_ias29(facts.columns, facts.fiscal_year_end_month), store.cpi_factors
            ),
            sources_by_period=facts.sources,
        )
        return with_meta(payload, _live_meta(ticker, kap, isy, payload.get("as_of")))
    except Exception as e:
        if store.facts:
            logger.info("fundamentals_ratios_served_stale", ticker=ticker, error=_error_text(e))
            return await from_store("stale", True, [_stale_reason(e)])
        return _failure(e, _MSG_RATIOS, "live_ratios_error", ticker, ratios=None)


# ---------------------------------------------------------------------------
# /financials and /financials/ratios (store-first lists)
# ---------------------------------------------------------------------------


async def _release_read_tx(session: AsyncSession) -> None:
    """Release an idle read-only transaction before waiting on slow upstream I/O.

    Never commits the caller's session and leaves dirty sessions untouched.
    """
    if (
        hasattr(session, "in_transaction")
        and session.in_transaction()
        and not (session.new or session.dirty or session.deleted)
    ):
        await session.rollback()


async def _rehydrate_company(repo: FundamentalsRepository, company: Company, ticker: str) -> None:
    """Re-hydrate ``company`` if rolling back the read transaction expired its attributes."""
    try:
        if sa_inspect(company).expired:
            await repo.company_by_ticker(ticker, populate_existing=True)
    except Exception:
        pass


def _start_recompute_task(ticker: str, *, session_factory: SessionFactory) -> asyncio.Task[None]:
    """Single-flight tracked ratio-recompute task (never orphaned on ``wait_for`` timeout)."""
    ticker = ticker.strip().upper()
    state = _state.bind()
    task = state.recompute_tasks.get(ticker)
    if task is None or task.done():
        async def _recompute() -> None:
            result = await refresh_company_statements(
                ticker,
                max_age=timedelta(hours=settings.fundamentals_max_age_statements_hours),
                session_factory=session_factory,
            )
            if result.skipped == "fresh" or not result.ok:
                await recompute_ratios([ticker], session_factory=session_factory)

        task = asyncio.get_running_loop().create_task(_recompute(), name=f"fundamentals-recompute:{ticker}")
        state.recompute_tasks[ticker] = task
        _track_background_task(task, f"fundamentals-recompute:{ticker}")

        def _forget_recompute(done: asyncio.Task[None]) -> None:
            if state.recompute_tasks.get(ticker) is done:
                del state.recompute_tasks[ticker]

        task.add_done_callback(_forget_recompute)
    return task


async def statements_for_api(
    session: AsyncSession,
    company: Company,
    *,
    statement_type: str | None = None,
    source: str | None = None,
    session_factory: SessionFactory = async_session_factory,
) -> tuple[list[FinancialStatement], DataMeta]:
    """Stored statement rows, refreshed first when stale (bounded wait; stale rows on failure)."""
    ticker, company_id = company.ticker, company.id
    repo = FundamentalsRepository(session)
    manifest = Manifest.from_row(ticker, (await repo.manifests([ticker])).get(ticker))
    rows = await repo.statement_rows(company_id)
    state = StoreState(ticker=ticker, company=company, manifest=manifest, rows=rows)
    now = utcnow()
    served_from: ServedFrom = "store"
    stale, notes = False, list[str]()
    if not state.is_fresh(timedelta(hours=settings.fundamentals_max_age_statements_hours), now):
        if rows and state.recently_attempted(now):
            served_from, stale, notes = "stale", True, [_STALE_NOTE]
        else:
            await _release_read_tx(session)  # end idle read tx: no connection held while waiting
            try:
                result = await asyncio.wait_for(
                    refresh_company_statements(ticker, session_factory=session_factory),
                    timeout=COPY_WAIT_SECONDS if rows else settings.fundamentals_live_timeout_seconds,
                )
                if not result.ok:
                    raise MarketDataError(_MSG_STATEMENTS, status_code=503)
                served_from = "live"
            except Exception as e:
                logger.info("fundamentals_financials_stale", ticker=ticker, error=_error_text(e))
                slow = bool(rows) and isinstance(e, TimeoutError)
                served_from, stale, notes = "stale", True, [REFRESHING_NOTE if slow else _STALE_NOTE]
            state.manifest = Manifest.from_row(
                ticker, (await repo.manifests([ticker], populate_existing=True)).get(ticker)
            )
            state.rows = await repo.statement_rows(company_id, populate_existing=True)
            await _rehydrate_company(repo, company, ticker)
    selected = [
        r for r in state.rows
        if (statement_type is None or r.statement_type == statement_type) and (source is None or r.source == source)
    ]
    return selected, state.meta(served_from, stale=stale, notes=notes)


async def ratios_for_api(
    session: AsyncSession,
    company: Company,
    *,
    basis: str | None = None,
    session_factory: SessionFactory = async_session_factory,
) -> tuple[list[FinancialRatio], DataMeta]:
    """Stored ratio rows; recomputed (statements refreshed if needed) when older than the ratio max age."""
    ticker, company_id = company.ticker, company.id
    repo = FundamentalsRepository(session)
    rows = await repo.ratio_rows(company_id)
    manifest = Manifest.from_row(ticker, (await repo.manifests([ticker])).get(ticker))
    now = utcnow()
    calculated = max((_aware_utc(r.calculated_at) for r in rows), default=None)
    served_from: ServedFrom = "store"
    stale, notes = False, list[str]()
    if calculated is None or now - calculated > timedelta(hours=settings.fundamentals_max_age_ratios_hours):
        await _release_read_tx(session)  # end idle read tx: no connection held while waiting
        try:
            task = _start_recompute_task(ticker, session_factory=session_factory)
            wait = COPY_WAIT_SECONDS if rows else settings.fundamentals_live_timeout_seconds
            await asyncio.wait_for(asyncio.shield(task), timeout=wait)
            rows = await repo.ratio_rows(company_id, populate_existing=True)
            manifest = Manifest.from_row(
                ticker, (await repo.manifests([ticker], populate_existing=True)).get(ticker)
            )
            served_from = "live"
            if not rows:
                served_from, stale, notes = "stale", True, [_STALE_NOTE]
        except Exception as e:
            slow = bool(rows) and isinstance(e, TimeoutError)
            logger.info("fundamentals_ratios_stale", ticker=ticker, error=_error_text(e))
            rows = await repo.ratio_rows(company_id, populate_existing=True)
            manifest = Manifest.from_row(
                ticker, (await repo.manifests([ticker], populate_existing=True)).get(ticker)
            )
            served_from, stale, notes = "stale", True, [REFRESHING_NOTE if slow else _STALE_NOTE]
        await _rehydrate_company(repo, company, ticker)
    selected = [r for r in rows if basis is None or r.basis == basis]
    latest_calc = max((_aware_utc(r.calculated_at) for r in selected), default=None)
    meta = DataMeta(
        source="kap+isyatirim",
        fetched_at=latest_calc or now,
        source_url=manifest.source(SOURCE_KAP).get("source_url") or ISYATIRIM_COMPANY_CARD_URL.format(ticker=ticker),
        as_of=next(iter(sort_periods_desc({r.period for r in selected})), None),
        served_from=served_from,
        stale=stale,
        notes=notes,
        refreshing=REFRESHING_NOTE in notes,
    )
    return selected, meta


# ---------------------------------------------------------------------------
# Batch refresh (worker / admin)
# ---------------------------------------------------------------------------

async def due_companies(
    *,
    now: datetime | None = None,
    limit: int | None = None,
    tickers: Sequence[str] | None = None,
    force: bool = False,
    session_factory: SessionFactory = async_session_factory,
) -> list[Company]:
    """Companies whose statements should be refreshed now (core first, oldest refresh first)."""
    now = now or utcnow()
    async with session_factory() as session:
        repo = FundamentalsRepository(session)
        companies = await repo.companies(tickers=tickers, active_only=tickers is None)
        manifests = await repo.manifests([c.ticker for c in companies])
    retry = timedelta(hours=settings.fundamentals_retry_failed_hours)
    due: list[tuple[int, datetime, Company]] = []
    for company in companies:
        manifest = Manifest.from_row(company.ticker, manifests.get(company.ticker))
        cadence = timedelta(
            hours=settings.fundamentals_refresh_core_hours
            if company.tracking_tier == "core"
            else settings.fundamentals_refresh_universe_hours
        )
        if force or refresh_due(manifest, now, cadence, retry):
            oldest = manifest.refreshed_at or datetime.min.replace(tzinfo=now.tzinfo)
            due.append((0 if company.tracking_tier == "core" else 1, oldest, company))
    due.sort(key=lambda item: (item[0], item[1], item[2].ticker))
    selected = [company for _, _, company in due]
    return selected[:limit] if limit is not None else selected


#: Companies refreshed between re-reads of the batch's IAS 29 reference.
_REFERENCE_REFRESH_EVERY = 10


async def refresh_many(
    companies: Sequence[Company],
    *,
    force: bool = False,
    compute_ratios: bool = True,
    stop: asyncio.Event | None = None,
    session_factory: SessionFactory = async_session_factory,
) -> list[RefreshResult]:
    """Refresh ``companies`` (KAP serialised by the gate, İş Yatırım ≤ FUNDAMENTALS_ISY_CONCURRENCY).

    Computes the cross-company IAS 29 reference (and CPI quarter factors when computing ratios)
    up front instead of per company. The reference is built from the İş Yatırım evidence the
    batch itself writes, so it is re-read every ``_REFERENCE_REFRESH_EVERY`` companies, and
    after every company while it is still empty (fresh store / new interim period).
    """
    reference: dict[str, float] | None = None
    cpi: dict[str, float] | None = None
    if companies:
        try:
            async with session_factory() as session:
                reference = await restatement_reference(session)
                if compute_ratios:
                    cpi = await cpi_factors(session)
        except Exception as e:
            logger.warning("fundamentals_batch_reference_failed", error=_error_text(e))
    market = await load_market_inputs([c.ticker for c in companies]) if compute_ratios and companies else {}
    workers = max(1, settings.fundamentals_isy_concurrency)
    queue: asyncio.Queue[Company] = asyncio.Queue()
    for company in companies:
        queue.put_nowait(company)
    results: list[RefreshResult] = []
    done_since_reference = 0

    async def refresh_reference() -> None:
        nonlocal reference, done_since_reference
        done_since_reference += 1
        if reference and done_since_reference < _REFERENCE_REFRESH_EVERY:
            return
        done_since_reference = 0
        try:
            async with session_factory() as session:
                reference = await restatement_reference(session)
        except Exception as e:
            logger.warning("fundamentals_batch_reference_failed", error=_error_text(e))

    async def worker() -> None:
        while not queue.empty():
            if stop is not None and stop.is_set():
                return
            company = queue.get_nowait()
            try:
                results.append(
                    await refresh_company_statements(
                        company.ticker,
                        compute_ratios=compute_ratios,
                        market=market.get(company.ticker),
                        session_factory=session_factory,
                        reference=reference,
                        cpi=cpi,
                    )
                )
            except Exception as e:
                logger.warning("fundamentals_refresh_error", ticker=company.ticker, error=_error_text(e))
                results.append(RefreshResult(ticker=company.ticker, kap_error=_error_text(e)))
            if not queue.empty():
                await refresh_reference()

    await asyncio.gather(*(worker() for _ in range(min(workers, len(companies)) or 1)))
    return results


def kap_requests_made() -> int:
    """KAP page requests sent by this process (the gate's counter; for run details)."""
    return kap_gate.requests


__all__ = [
    "DATA_META_HEADER",
    "Manifest",
    "MarketInputs",
    "RefreshResult",
    "StoreState",
    "cancel_background_tasks",
    "compute_company_ratios",
    "due_companies",
    "fetch_sources",
    "get_cashflow_view",
    "get_live_ratios_view",
    "get_statement_view",
    "kap_vs_isy_checks",
    "load_market_inputs",
    "load_store",
    "meta_header",
    "persist_refresh",
    "published_dates",
    "accuracy_checks",
    "derived_quarter_check",
    "ratio_checks",
    "ratios_for_api",
    "rebuild_all_from_store",
    "rebuild_from_store",
    "restatement_reference",
    "ttm_checks",
    "recompute_ratios",
    "refresh_company_statements",
    "refresh_due",
    "refresh_many",
    "shares_check",
    "statements_for_api",
]
