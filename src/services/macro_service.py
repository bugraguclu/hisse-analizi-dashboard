"""Macro store service — ingestion (worker-facing) + store-first reads (API-facing).

Two layers:

- **Ingestion** (:func:`ingest_rates`, :func:`ingest_inflation`, :func:`ingest_fx`,
  :func:`ingest_evds`): full-history scrapes via :mod:`src.adapters.tcmb_adapter` /
  :mod:`src.adapters.evds_adapter`, upserted into ``macro_series`` / ``fx_bulletins``
  through :mod:`src.db.repositories.macro`. Driven by :mod:`src.workers.macro_worker`.
- **Store-first reads** (:func:`get_tcmb_store_first`, :func:`get_policy_rate_store_first`,
  :func:`get_inflation_store_first`, :func:`get_fx_store_first`): read-through per
  ``docs/data-platform.md`` §4.1 — serve the store when fresh, otherwise call the
  existing live adapter (:mod:`src.adapters.macro`, owned by another session, used
  here read-only) and write its result through to the store, falling back to a
  ``stale``-flagged store copy when the provider fails. Payload shapes are
  byte-compatible with the current ``src.adapters.macro`` functions plus an
  additive ``meta`` block (:mod:`src.core.meta`).

:func:`run_accuracy_checks` implements WS4 report item 5 (cross-source checks),
writing :class:`~src.db.models.DataQualityCheck` rows.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
from collections.abc import Awaitable, Callable, Sequence
from datetime import date, datetime, time as dtime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters import (
    economic_calendar as calendar_adapter,
    evds_adapter,
    macro as macro_adapter,
    macro_markets as markets_adapter,
    tcmb_adapter,
)
from src.adapters.utils import InvalidInputError, MarketDataError, df_to_records, error_payload, run_sync, upstream_failure
from src.core.config import settings
from src.core.meta import DataMeta, with_meta
from src.core.time import utcnow
from src.db.models import DataQualityCheck, FxBulletin, MacroObservation
from src.db.repositories.macro import FxBulletinRow, MacroRepository, ObservationRow
from src.db.repositories.platform import SnapshotRepository
from src.db.session import async_session_factory
from src.services import snapshots

logger = structlog.get_logger(__name__)

ISTANBUL_TZ = ZoneInfo("Europe/Istanbul")

RATE_TYPES: tuple[str, ...] = ("policy", "overnight", "late_liquidity")
RATE_SERIES: dict[str, tuple[str, ...]] = {
    "policy": ("tcmb.policy_rate",),
    "overnight": ("tcmb.overnight.borrowing", "tcmb.overnight.lending"),
    "late_liquidity": ("tcmb.late_liquidity.borrowing", "tcmb.late_liquidity.lending"),
}
TCMB_FX_PAGE_URL = "https://www.tcmb.gov.tr/kurlar/kurlar_tr.html"
_FX_HISTORY_DAYS = 31
#: The longest stretch without a bulletin (a religious holiday joined with two weekends).
_FX_MAX_BULLETIN_GAP_DAYS = 10
_FX_PEAK_START = dtime(15, 0)
_FX_PEAK_END = dtime(16, 30)
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_MSG_TCMB = "TCMB faiz verisi şu anda alınamıyor"
_MSG_INFLATION = "Enflasyon verisi şu anda alınamıyor"
_MSG_FX = "Döviz kuru şu anda alınamıyor"
_STALE_NOTE = "Sağlayıcıya ulaşılamadı; son kayıtlı veri gösteriliyor."

# FxBulletin has no display-name column (model frozen — see WS4 report İSTEK).
# Names as published in TCMB's today.xml on 2026-09-23 (all 22 currencies then listed).
_CURRENCY_NAMES: dict[str, str] = {
    "AED": "UNITED ARAB EMIRATES DIRHAM",
    "AUD": "AUSTRALIAN DOLLAR",
    "AZN": "AZERBAIJANI NEW MANAT",
    "BGN": "BULGARIAN LEV",
    "CAD": "CANADIAN DOLLAR",
    "CHF": "SWISS FRANK",
    "CNY": "CHINESE RENMINBI",
    "DKK": "DANISH KRONE",
    "EUR": "EURO",
    "GBP": "POUND STERLING",
    "IRR": "IRANIAN RIAL",
    "JPY": "JAPENESE YEN",
    "KRW": "SOUTH KOREAN WON",
    "KWD": "KUWAITI DINAR",
    "KZT": "KAZAKHSTAN TENGE",
    "NOK": "NORWEGIAN KRONE",
    "PKR": "PAKISTANI RUPEE",
    "QAR": "QATARI RIAL",
    "RON": "NEW LEU",
    "RUB": "RUSSIAN ROUBLE",
    "SAR": "SAUDI RIYAL",
    "SEK": "SWEDISH KRONA",
    "USD": "US DOLLAR",
    "XDR": "SPECIAL DRAWING RIGHT (SDR)",
}


def _decimal(value: float | Decimal) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(round(float(value), 6)))


def _decimal_or_none(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        if isinstance(value, float) and not math.isfinite(value):
            return None
    except TypeError:
        return None
    return _decimal(value)


def _parse_iso_date(text: Any) -> date | None:
    """Accepts ``"YYYY-MM-DD"`` or ``"YYYY-MM-DDT00:00:00"``."""
    if not text:
        return None
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


async def _call_live(coro: Awaitable[dict[str, Any]], default_message: str) -> dict[str, Any]:
    """Await a ``src.adapters.macro`` live call, converting an unexpected raise into
    the same ``{"error": ..., "error_status": ...}`` shape it would otherwise return
    (the documented contract is "never raises"; this is defence in depth per the
    read-through pseudocode in docs/data-platform.md §4.1)."""
    try:
        return await coro
    except Exception as e:
        logger.warning("macro_live_fetch_raised", error=f"{type(e).__name__}: {e}")
        return error_payload(e, default_message)


def _fx_max_age(now: datetime | None = None) -> timedelta:
    moment = (now or utcnow()).astimezone(ISTANBUL_TZ)
    if _FX_PEAK_START <= moment.time() <= _FX_PEAK_END:
        return timedelta(hours=settings.macro_max_age_fx_peak_hours)
    return timedelta(hours=settings.macro_max_age_fx_offpeak_hours)


# ---------------------------------------------------------------------------
# Ingestion (worker-facing) — full history via tcmb_adapter / evds_adapter
# ---------------------------------------------------------------------------

async def ingest_rates(session: AsyncSession) -> dict[str, Any]:
    """``macro.rates`` job: policy / overnight / late_liquidity, full history."""
    counts: dict[str, int] = {}
    errors: dict[str, str] = {}
    rows: list[ObservationRow] = []
    for rate_type, codes in RATE_SERIES.items():
        try:
            history = await tcmb_adapter.fetch_rate_history(rate_type)
        except Exception as e:
            errors[rate_type] = f"{type(e).__name__}: {e}"
            logger.warning("macro_ingest_rates_failed", rate_type=rate_type, error=errors[rate_type])
            continue
        if len(codes) == 1:
            (lending_code,) = codes
            new_rows = [
                ObservationRow(lending_code, o.observation_date, o.lending, "tcmb")
                for o in history
                if o.lending is not None and o.lending > 0
            ]
            rows.extend(new_rows)
            counts[lending_code] = len(new_rows)
        else:
            borrowing_code, lending_code = codes
            b_rows = [
                ObservationRow(borrowing_code, o.observation_date, o.borrowing, "tcmb")
                for o in history
                if o.borrowing is not None and o.borrowing > 0
            ]
            l_rows = [
                ObservationRow(lending_code, o.observation_date, o.lending, "tcmb")
                for o in history
                if o.lending is not None and o.lending > 0
            ]
            rows.extend(b_rows)
            rows.extend(l_rows)
            counts[borrowing_code] = len(b_rows)
            counts[lending_code] = len(l_rows)
    repo = MacroRepository(session)
    written = await repo.upsert_observations(rows)
    await session.commit()
    return {"series": counts, "rows_upserted": written, "errors": errors}


async def ingest_inflation(session: AsyncSession) -> dict[str, Any]:
    """``macro.inflation`` job: TÜFE (CPI) + ÜFE (PPI), full history."""
    counts: dict[str, int] = {}
    errors: dict[str, str] = {}
    rows: list[ObservationRow] = []
    try:
        cpi = await tcmb_adapter.fetch_cpi_history()
        yoy = [ObservationRow("tuik.cpi.yoy", o.observation_date, o.yoy, "tuik") for o in cpi if o.yoy is not None]
        mom = [ObservationRow("tuik.cpi.mom", o.observation_date, o.mom, "tuik") for o in cpi if o.mom is not None]
        rows.extend(yoy)
        rows.extend(mom)
        counts["tuik.cpi.yoy"] = len(yoy)
        counts["tuik.cpi.mom"] = len(mom)
    except Exception as e:
        errors["cpi"] = f"{type(e).__name__}: {e}"
        logger.warning("macro_ingest_cpi_failed", error=errors["cpi"])
    try:
        ppi = await tcmb_adapter.fetch_ppi_history()
        yoy = [ObservationRow("tuik.ppi.yoy", o.observation_date, o.yoy, "tuik") for o in ppi if o.yoy is not None]
        mom = [ObservationRow("tuik.ppi.mom", o.observation_date, o.mom, "tuik") for o in ppi if o.mom is not None]
        rows.extend(yoy)
        rows.extend(mom)
        counts["tuik.ppi.yoy"] = len(yoy)
        counts["tuik.ppi.mom"] = len(mom)
    except Exception as e:
        errors["ppi"] = f"{type(e).__name__}: {e}"
        logger.warning("macro_ingest_ppi_failed", error=errors["ppi"])
    repo = MacroRepository(session)
    written = await repo.upsert_observations(rows)
    await session.commit()
    return {"series": counts, "rows_upserted": written, "errors": errors}


_FX_INCREMENTAL_LOOKBACK_DAYS = 7
_FX_BACKFILL_HEAD_TOLERANCE_DAYS = 10
# The adapter counts days back from the latest *bulletin* date (a weekend/holiday earlier than
# today), so the stored-date lookup reaches this much further back to cover the same days.
_FX_ANCHOR_BUFFER_DAYS = 14
# Older missing weekdays retried per run (public holidays stay missing; real gaps fill over time).
_FX_GAP_RETRIES_PER_RUN = 10


def _fx_gap_sample(start: date, end: date, existing: set[date], today: date) -> list[date]:
    """Up to ``_FX_GAP_RETRIES_PER_RUN`` missing weekdays in ``[start, end)``, rotating daily.

    Holidays never get a bulletin and stay missing, so the slice rotates with the date to
    reach every gap over successive days instead of retrying the same holidays forever.
    """
    gaps: list[date] = []
    day = start
    while day < end:
        if day.weekday() < 5 and day not in existing:
            gaps.append(day)
        day += timedelta(days=1)
    if len(gaps) <= _FX_GAP_RETRIES_PER_RUN:
        return gaps
    offset = (today.toordinal() * _FX_GAP_RETRIES_PER_RUN) % len(gaps)
    rotated = gaps[offset:] + gaps[:offset]
    return rotated[:_FX_GAP_RETRIES_PER_RUN]


async def ingest_fx(session: AsyncSession, *, backfill_days: int | None = None) -> dict[str, Any]:
    """``macro.fx`` job: incremental TCMB daily FX bulletin ingestion.

    Queries already-stored dates via :meth:`MacroRepository.existing_fx_dates` so
    daily runs and pre-publication hourly retries only fetch missing trailing days
    instead of re-requesting the full 730-day archive every time.
    """
    days = backfill_days if backfill_days is not None else settings.macro_fx_backfill_days
    repo = MacroRepository(session)
    today = datetime.now(ISTANBUL_TZ).date()
    window_start = today - timedelta(days=max(0, days))
    # Only days holding a (near) full bulletin count as stored: a single-currency row
    # written through by /macro/fx/<CODE> must not hide the rest of that day forever.
    existing = await repo.existing_fx_dates(
        window_start - timedelta(days=_FX_ANCHOR_BUFFER_DAYS),
        today,
        min_currencies=_BULLETIN_PARTIAL_PREV_THRESHOLD,
    )
    try:
        if not existing:
            bulletins = await tcmb_adapter.fetch_fx_backfill(
                days, concurrency=settings.macro_fx_archive_concurrency
            )
        else:
            earliest_existing = min(existing)
            latest_existing = max(existing)
            extra: list[date] = []
            if earliest_existing <= window_start + timedelta(days=_FX_BACKFILL_HEAD_TOLERANCE_DAYS):
                scan_from = max(window_start, latest_existing - timedelta(days=_FX_INCREMENTAL_LOOKBACK_DAYS))
                effective_days = max(0, (today - scan_from).days)
                extra = _fx_gap_sample(window_start, scan_from, existing, today)
            else:
                effective_days = days
            bulletins = await tcmb_adapter.fetch_fx_backfill(
                effective_days,
                concurrency=settings.macro_fx_archive_concurrency,
                existing_dates=existing,
                extra_dates=extra,
            )
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
        logger.warning("macro_ingest_fx_failed", error=error)
        return {"currencies": {}, "rows_upserted": 0, "bulletin_days": 0, "errors": {"fx": error}}

    rows: list[FxBulletinRow] = []
    currency_counts: dict[str, int] = {}
    for bulletin in bulletins:
        for code, info in bulletin.rates.items():
            if info.get("forex_selling") is None and info.get("forex_buying") is None:
                continue
            rows.append(
                FxBulletinRow(
                    bulletin_date=bulletin.bulletin_date,
                    currency=code,
                    quoted_unit=int(info.get("quoted_unit") or 1),
                    forex_buying=info.get("forex_buying"),
                    forex_selling=info.get("forex_selling"),
                    banknote_buying=info.get("banknote_buying"),
                    banknote_selling=info.get("banknote_selling"),
                    source="tcmb",
                )
            )
            currency_counts[code] = currency_counts.get(code, 0) + 1
    written = await repo.upsert_fx_bulletins(rows)
    await session.commit()
    return {"currencies": currency_counts, "rows_upserted": written, "bulletin_days": len(bulletins), "errors": {}}


async def ingest_evds(session: AsyncSession) -> dict[str, Any]:
    """Optional ``evds.*`` series (only when ``MACRO_EVDS_API_KEY`` is set)."""
    if not evds_adapter.evds_enabled():
        return {"enabled": False, "series": {}, "rows_upserted": 0, "errors": {}}
    counts: dict[str, int] = {}
    errors: dict[str, str] = {}
    rows: list[ObservationRow] = []
    for name in evds_adapter.EVDS_INDEX_SERIES:
        for formula, suffix in (("yoy_pct", "yoy"), ("pct_change", "mom")):
            series_code = f"evds.{name}.{suffix}"
            try:
                observations = await evds_adapter.fetch_evds_series(name, formula=formula)
            except Exception as e:
                errors[series_code] = f"{type(e).__name__}: {e}"
                logger.warning("macro_ingest_evds_failed", series=series_code, error=errors[series_code])
                continue
            new_rows = [ObservationRow(series_code, o.observation_date, o.value, "evds") for o in observations]
            rows.extend(new_rows)
            counts[series_code] = len(new_rows)
    repo = MacroRepository(session)
    written = await repo.upsert_observations(rows)
    await session.commit()
    return {"enabled": True, "series": counts, "rows_upserted": written, "errors": errors}


# ---------------------------------------------------------------------------
# Store-first reads (API-facing) — §4.1 read-through
# ---------------------------------------------------------------------------

async def _store_tcmb_rates(session: AsyncSession) -> tuple[dict[str, Any] | None, datetime | None]:
    """``get_tcmb_rates()``-shaped payload from the store; ``(None, None)`` when any
    rate_type has no usable row yet (forces a live call)."""
    repo = MacroRepository(session)
    data: list[dict[str, Any]] = []
    fetched_ats: list[datetime] = []
    for rate_type in RATE_TYPES:
        codes = RATE_SERIES[rate_type]
        if len(codes) == 1:
            row = await repo.latest(codes[0])
            if row is None:
                return None, None
            data.append(
                {"type": rate_type, "date": row.observation_date.isoformat(), "borrowing": None, "lending": float(row.value)}
            )
            fetched_ats.append(row.fetched_at)
        else:
            borrowing_code, lending_code = codes
            lending_row = await repo.latest(lending_code)
            if lending_row is None:
                return None, None
            day = lending_row.observation_date
            borrowing_row = await repo.at(borrowing_code, day)
            data.append(
                {
                    "type": rate_type,
                    "date": day.isoformat(),
                    "borrowing": float(borrowing_row.value) if borrowing_row is not None else None,
                    "lending": float(lending_row.value),
                }
            )
            fetched_ats.append(lending_row.fetched_at)
            if borrowing_row is not None:
                fetched_ats.append(borrowing_row.fetched_at)
    if not data:
        return None, None
    dates = [d["date"] for d in data if d.get("date")]
    payload = {
        "source": "TCMB",
        "source_url": tcmb_adapter.RATE_PAGE_URLS["policy"],
        "as_of": max(dates) if dates else None,
        "data": data,
    }
    return payload, (min(fetched_ats) if fetched_ats else None)


async def _write_through_tcmb_rates(session: AsyncSession, payload: dict[str, Any]) -> None:
    rows: list[ObservationRow] = []
    for entry in payload.get("data") or []:
        day = _parse_iso_date(entry.get("date"))
        codes = RATE_SERIES.get(entry.get("type"))
        if day is None or not codes:
            continue
        if len(codes) == 1:
            value = entry.get("lending")
            if value is not None:
                rows.append(ObservationRow(codes[0], day, _decimal(value), "tcmb"))
        else:
            borrowing_code, lending_code = codes
            if entry.get("borrowing") is not None:
                rows.append(ObservationRow(borrowing_code, day, _decimal(entry["borrowing"]), "tcmb"))
            if entry.get("lending") is not None:
                rows.append(ObservationRow(lending_code, day, _decimal(entry["lending"]), "tcmb"))
    if rows:
        await MacroRepository(session).upsert_observations(rows)
        await session.commit()


async def get_tcmb_store_first(session: AsyncSession) -> dict[str, Any]:
    """Store-first replacement for ``src.adapters.macro.get_tcmb_rates()``."""
    now = utcnow()
    store_payload, oldest_fetched_at = await _store_call(
        session, lambda: _store_tcmb_rates(session), (None, None), op="tcmb_rates.read"
    )
    max_age = timedelta(hours=settings.macro_max_age_rates_hours)
    if store_payload is not None and oldest_fetched_at is not None and (now - oldest_fetched_at) <= max_age:
        return with_meta(
            store_payload,
            DataMeta(
                source="tcmb",
                source_url=store_payload["source_url"],
                as_of=store_payload["as_of"],
                fetched_at=oldest_fetched_at,
                served_from="store",
            ),
        )
    await snapshots._release_read_tx(session)
    live = await _call_live(macro_adapter.get_tcmb_rates(), _MSG_TCMB)
    if upstream_failure(live) is None:
        await _store_call(session, lambda: _write_through_tcmb_rates(session, live), None, op="tcmb_rates.write")
        return with_meta(
            live,
            DataMeta(source="tcmb", source_url=live.get("source_url"), as_of=live.get("as_of"), fetched_at=now, served_from="live"),
        )
    if store_payload is not None and oldest_fetched_at is not None:
        return with_meta(
            store_payload,
            DataMeta(
                source="tcmb",
                source_url=store_payload["source_url"],
                as_of=store_payload["as_of"],
                fetched_at=oldest_fetched_at,
                served_from="stale",
                stale=True,
                notes=[_STALE_NOTE],
            ),
        )
    return live  # store empty and live failed: existing error contract, unchanged


def _policy_rate_changes(rows: Sequence[MacroObservation]) -> list[dict[str, Any]]:
    """Every stored policy-rate change (ascending) with the move in basis points — the
    live payload's ``changes`` (the TCMB table only lists the days the rate changed)."""
    changes: list[dict[str, Any]] = []
    previous: float | None = None
    for r in rows:
        rate = float(r.value)
        changes.append(
            {
                "date": r.observation_date.isoformat(),
                "rate": rate,
                "previous": previous,
                "change_bp": round((rate - previous) * 100) if previous is not None else None,
            }
        )
        previous = rate
    return changes


def _policy_rate_payload_from_rows(rows: Sequence[MacroObservation]) -> dict[str, Any]:
    """``rows``: the full stored series, ascending; ``history`` keeps the last 24 like the live payload."""
    latest = rows[-1]
    history = [
        {"date": f"{r.observation_date.isoformat()}T00:00:00", "borrowing": None, "lending": float(r.value)}
        for r in rows[-24:]
    ]
    changes = _policy_rate_changes(rows)
    return {
        "source": "TCMB",
        "source_url": tcmb_adapter.RATE_PAGE_URLS["policy"],
        "as_of": latest.observation_date.isoformat(),
        "policy_rate": {"value": float(latest.value), "date": latest.observation_date.isoformat()},
        "history": history,
        "changes": changes,
        "last_change": changes[-1] if changes else None,
    }


async def _write_through_policy_rate(session: AsyncSession, payload: dict[str, Any]) -> None:
    rows: list[ObservationRow] = []
    for entry in payload.get("history") or []:
        day = _parse_iso_date(entry.get("date"))
        value = entry.get("lending")
        if day is not None and value is not None:
            rows.append(ObservationRow("tcmb.policy_rate", day, _decimal(value), "tcmb"))
    # ``changes`` carries every change day (``history`` only the last 24): keeps the stored
    # series complete, so a store-served ``changes`` matches the live one.
    for entry in payload.get("changes") or []:
        day = _parse_iso_date(entry.get("date"))
        value = entry.get("rate")
        if day is not None and value is not None:
            rows.append(ObservationRow("tcmb.policy_rate", day, _decimal(value), "tcmb"))
    current = payload.get("policy_rate") or {}
    day = _parse_iso_date(current.get("date"))
    value = current.get("value")
    if day is not None and value is not None:
        rows.append(ObservationRow("tcmb.policy_rate", day, _decimal(value), "tcmb"))
    if rows:
        await MacroRepository(session).upsert_observations(rows)
        await session.commit()


async def get_policy_rate_store_first(
    session: AsyncSession,
    *,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Store-first replacement for ``src.adapters.macro.get_policy_rate()``."""
    now = utcnow()
    rows = await _store_call(
        session, lambda: MacroRepository(session).history("tcmb.policy_rate", ascending=True), [], op="policy_rate.read"
    )
    max_age = timedelta(hours=settings.macro_max_age_rates_hours)
    # /macro/tcmb writes only the newest rate: the series is current when the change before it
    # was read recently too, otherwise the last move could be missing or skip a decision.
    if len(rows) > 1 and (now - min(r.fetched_at for r in rows[-2:])) <= max_age:
        payload = _policy_rate_payload_from_rows(rows)
        return with_meta(
            payload,
            DataMeta(
                source="tcmb", source_url=payload["source_url"], as_of=payload["as_of"], fetched_at=rows[-1].fetched_at, served_from="store"
            ),
        )
    await snapshots._release_read_tx(session)
    live_fetch = fetch or macro_adapter.get_policy_rate
    live = await _call_live(live_fetch(), _MSG_TCMB)
    if upstream_failure(live) is None:
        await _store_call(session, lambda: _write_through_policy_rate(session, live), None, op="policy_rate.write")
        return with_meta(
            live,
            DataMeta(source="tcmb", source_url=live.get("source_url"), as_of=live.get("as_of"), fetched_at=now, served_from="live"),
        )
    if rows:
        payload = _policy_rate_payload_from_rows(rows)
        return with_meta(
            payload,
            DataMeta(
                source="tcmb",
                source_url=payload["source_url"],
                as_of=payload["as_of"],
                fetched_at=rows[-1].fetched_at,
                served_from="stale",
                stale=True,
                notes=[_STALE_NOTE],
            ),
        )
    return live


async def _store_inflation_history(
    session: AsyncSession, series: str = "tuik.cpi"
) -> tuple[list[dict[str, Any]], datetime | None]:
    """Newest-first history of ``tuik.cpi`` (TÜFE) or ``tuik.ppi`` (ÜFE) in the live row shape."""
    repo = MacroRepository(session)
    yoy_rows = await repo.history(f"{series}.yoy", ascending=False)
    if not yoy_rows:
        return [], None
    mom_rows = await repo.history(f"{series}.mom", ascending=False)
    mom_by_date = {r.observation_date: r for r in mom_rows}
    history: list[dict[str, Any]] = []
    fetched_ats: list[datetime] = []
    for r in yoy_rows:
        mom_row = mom_by_date.get(r.observation_date)
        history.append(
            {
                "Date": f"{r.observation_date.isoformat()}T00:00:00",
                "YearMonth": f"{r.observation_date.month:02d}-{r.observation_date.year}",
                "YearlyInflation": float(r.value),
                "MonthlyInflation": float(mom_row.value) if mom_row is not None else None,
            }
        )
        fetched_ats.append(r.fetched_at)
        if mom_row is not None:
            fetched_ats.append(mom_row.fetched_at)
    return history, (min(fetched_ats) if fetched_ats else None)


def _latest_inflation(top: dict[str, Any], kind: str) -> dict[str, Any]:
    return {
        "date": top["Date"][:10],
        "year_month": top["YearMonth"],
        "yearly_inflation": top["YearlyInflation"],
        "monthly_inflation": top["MonthlyInflation"],
        "type": kind,
    }


def _inflation_payload_from_history(history: list[dict[str, Any]], ufe_history: list[dict[str, Any]]) -> dict[str, Any]:
    latest = _latest_inflation(history[0], "TUFE")
    return {
        "source": "TÜİK (TCMB veri tablosu)",
        "source_url": tcmb_adapter.CPI_PAGE_URL,
        "as_of": latest["date"],
        "latest": latest,
        "tufe_history": history,
        # ÜFE in the live payload's shape; an empty ÜFE store must not hide TÜFE
        "ufe_latest": _latest_inflation(ufe_history[0], "UFE") if ufe_history else None,
        "ufe_history": ufe_history,
    }


async def _write_through_inflation(session: AsyncSession, payload: dict[str, Any]) -> None:
    rows: list[ObservationRow] = []
    for series, key in (("tuik.cpi", "tufe_history"), ("tuik.ppi", "ufe_history")):
        for entry in payload.get(key) or []:
            day = _parse_iso_date(entry.get("Date"))
            if day is None:
                continue
            if entry.get("YearlyInflation") is not None:
                rows.append(ObservationRow(f"{series}.yoy", day, _decimal(entry["YearlyInflation"]), "tuik"))
            if entry.get("MonthlyInflation") is not None:
                rows.append(ObservationRow(f"{series}.mom", day, _decimal(entry["MonthlyInflation"]), "tuik"))
    if rows:
        await MacroRepository(session).upsert_observations(rows)
        await session.commit()


async def get_inflation_store_first(
    session: AsyncSession,
    *,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Store-first replacement for ``src.adapters.macro.get_inflation()``: TÜFE plus ÜFE
    (``ufe_latest``/``ufe_history``, both ingested by :func:`ingest_inflation`); freshness
    follows the TÜFE series."""
    now = utcnow()
    history, oldest_fetched_at = await _store_call(
        session, lambda: _store_inflation_history(session), ([], None), op="cpi.read"
    )
    ufe_history, _ = (
        await _store_call(session, lambda: _store_inflation_history(session, "tuik.ppi"), ([], None), op="ppi.read")
        if history
        else ([], None)
    )
    max_age = timedelta(hours=settings.macro_max_age_inflation_hours)
    if history and oldest_fetched_at is not None and (now - oldest_fetched_at) <= max_age:
        payload = _inflation_payload_from_history(history, ufe_history)
        return with_meta(
            payload,
            DataMeta(
                source="tuik", source_url=payload["source_url"], as_of=payload["as_of"], fetched_at=oldest_fetched_at, served_from="store"
            ),
        )
    await snapshots._release_read_tx(session)
    live_fetch = fetch or macro_adapter.get_inflation
    live = await _call_live(live_fetch(), _MSG_INFLATION)
    if upstream_failure(live) is None:
        await _store_call(session, lambda: _write_through_inflation(session, live), None, op="inflation.write")
        return with_meta(
            live,
            DataMeta(source="tuik", source_url=live.get("source_url"), as_of=live.get("as_of"), fetched_at=now, served_from="live"),
        )
    if history:
        payload = _inflation_payload_from_history(history, ufe_history)
        return with_meta(
            payload,
            DataMeta(
                source="tuik",
                source_url=payload["source_url"],
                as_of=payload["as_of"],
                fetched_at=oldest_fetched_at or now,
                served_from="stale",
                stale=True,
                notes=[_STALE_NOTE],
            ),
        )
    return live


async def _fx_payload_from_store(repo: MacroRepository, code: str, latest_row: FxBulletin) -> dict[str, Any]:
    since = latest_row.bulletin_date - timedelta(days=_FX_HISTORY_DAYS)
    rows = await repo.fx_history(code, since=since, ascending=True)
    closes: list[tuple[str, float]] = [
        (r.bulletin_date.isoformat(), float(r.forex_selling)) for r in rows if r.forex_selling is not None
    ]
    history: list[dict[str, Any]] = [{"Date": d, "Close": c} for d, c in closes]
    last = float(latest_row.forex_selling) if latest_row.forex_selling is not None else None
    previous = closes[-2][1] if len(closes) >= 2 else None
    change = round(last - previous, 6) if (last is not None and previous is not None) else None
    info = {
        "currency": code,
        "unit": 1,
        "quoted_unit": latest_row.quoted_unit,
        "name": _CURRENCY_NAMES.get(code, code),
        "forex_buying": float(latest_row.forex_buying) if latest_row.forex_buying is not None else None,
        "forex_selling": last,
        "banknote_buying": float(latest_row.banknote_buying) if latest_row.banknote_buying is not None else None,
        "banknote_selling": float(latest_row.banknote_selling) if latest_row.banknote_selling is not None else None,
        "last": last,
        "close": last,
        "update_time": latest_row.bulletin_date.isoformat(),
        "previous_close": previous,
        "change": change,
        "change_percent": round(change / previous * 100, 4) if (change is not None and previous) else None,
    }
    return {
        "currency": code,
        "source": "TCMB",
        "source_url": TCMB_FX_PAGE_URL,
        "rate_type": "forex_selling",
        "as_of": latest_row.bulletin_date.isoformat(),
        "info": info,
        "history": history,
    }


def _has_previous_bulletin(payload: dict[str, Any]) -> bool:
    """The stored closes hold the bulletin before the latest one (a write-through stores a single day)."""
    days = [date.fromisoformat(row["Date"]) for row in payload["history"][-2:]]
    return len(days) == 2 and (days[1] - days[0]).days <= _FX_MAX_BULLETIN_GAP_DAYS


async def _write_through_fx(session: AsyncSession, payload: dict[str, Any]) -> None:
    info = payload.get("info") or {}
    day = _parse_iso_date(payload.get("as_of") or info.get("update_time"))
    code = payload.get("currency")
    if day is None or not code:
        return
    row = FxBulletinRow(
        bulletin_date=day,
        currency=code,
        quoted_unit=int(info.get("quoted_unit") or 1),
        forex_buying=_decimal_or_none(info.get("forex_buying")),
        forex_selling=_decimal_or_none(info.get("forex_selling")),
        banknote_buying=_decimal_or_none(info.get("banknote_buying")),
        banknote_selling=_decimal_or_none(info.get("banknote_selling")),
        source="tcmb",
    )
    await MacroRepository(session).upsert_fx_bulletins([row])
    await session.commit()


async def get_fx_store_first(session: AsyncSession, currency: str = "USD") -> dict[str, Any]:
    """Store-first replacement for ``src.adapters.macro.get_fx_rates()``.

    When TCMB is unreachable, ``get_fx_rates()`` itself already falls back to a
    TradingView market rate (no ``rate_type``/``source=="TCMB"`` in the payload);
    that shape is passed through as ``served_from="live"`` but is never written
    into ``fx_bulletins`` (it is not an official bulletin fixing).
    """
    code = (currency or "").strip().upper()
    if not _CURRENCY_RE.fullmatch(code):
        exc = InvalidInputError("Geçersiz döviz kodu. 3 harfli ISO kodu kullanın (örn. USD, EUR).")
        return {"currency": code, "info": {}, "history": [], **error_payload(exc, _MSG_FX)}
    if code == "TRY":
        exc = InvalidInputError("TRY için kur sorgulanamaz; başka bir döviz kodu kullanın.")
        return {"currency": code, "info": {}, "history": [], **error_payload(exc, _MSG_FX)}

    now = utcnow()

    async def _load_stored() -> tuple[dict[str, Any], datetime] | None:
        repo = MacroRepository(session)
        latest_row = await repo.latest_fx(code)
        if latest_row is None:
            return None
        payload = await _fx_payload_from_store(repo, code, latest_row)
        return payload, snapshots._aware_utc(latest_row.fetched_at)

    stored = await _store_call(session, _load_stored, None, op="fx.read")
    if stored is not None and (now - stored[1]) <= _fx_max_age(now) and _has_previous_bulletin(stored[0]):
        payload, fetched_at = stored
        return with_meta(
            payload,
            DataMeta(source="tcmb", source_url=TCMB_FX_PAGE_URL, as_of=payload["as_of"], fetched_at=fetched_at, served_from="store"),
        )

    await snapshots._release_read_tx(session)
    live = await _call_live(macro_adapter.get_fx_rates(code), _MSG_FX)
    if upstream_failure(live) is None:
        is_official = live.get("rate_type") == "forex_selling" and live.get("source") == "TCMB"
        notes = []
        if is_official:
            await _store_call(session, lambda: _write_through_fx(session, live), None, op="fx.write")
            meta_source, meta_url = "tcmb", live.get("source_url")
        else:
            meta_source, meta_url = str(live.get("source") or "tradingview"), None
            notes = [str(live.get("warning"))] if live.get("warning") else []
        as_of = live.get("as_of") or (live.get("info") or {}).get("update_time")
        return with_meta(
            live, DataMeta(source=meta_source, source_url=meta_url, as_of=as_of, fetched_at=now, served_from="live", notes=notes)
        )

    if stored is not None:
        payload, fetched_at = stored
        return with_meta(
            payload,
            DataMeta(
                source="tcmb",
                source_url=TCMB_FX_PAGE_URL,
                as_of=payload["as_of"],
                fetched_at=fetched_at,
                served_from="stale",
                stale=True,
                notes=[_STALE_NOTE],
            ),
        )
    return live


async def _store_call(
    session: AsyncSession,
    fn: Callable[[], Awaitable[Any]],
    default: Any,
    *,
    op: str,
) -> Any:
    """Run one store read/write; a down or slow PostgreSQL degrades to ``default`` (live-only)."""
    try:
        return await asyncio.wait_for(fn(), timeout=settings.macro_store_timeout_seconds)
    except snapshots._DB_ERRORS as exc:
        await snapshots._safe_rollback(session)
        logger.warning("macro_store_unavailable", op=op, error=f"{type(exc).__name__}: {exc}"[:200])
        return default


_BULLETIN_PRIORITY: tuple[str, ...] = ("USD", "EUR", "GBP", "CHF", "JPY", "CNY", "RUB", "SAR", "AUD", "CAD")
_BULLETIN_RANK: dict[str, int] = {code: idx for idx, code in enumerate(_BULLETIN_PRIORITY)}
_BULLETIN_PARTIAL_PREV_THRESHOLD = 5


def _bulletin_payload_from_rows(
    current_date: date,
    current_rows: Sequence[FxBulletin],
    previous_date: date | None,
    previous_rows: Sequence[FxBulletin],
) -> dict[str, Any]:
    prev_selling_by_code: dict[str, float] = {
        r.currency: float(r.forex_selling) for r in previous_rows if r.forex_selling is not None
    }
    rates: list[dict[str, Any]] = []
    for row in current_rows:
        selling = float(row.forex_selling) if row.forex_selling is not None else None
        prev_selling = prev_selling_by_code.get(row.currency)
        change_pct = None
        if selling is not None and prev_selling:
            change_pct = round((selling - prev_selling) / prev_selling * 100, 4)
        rates.append(
            {
                "currency": row.currency,
                "unit": 1,
                "quoted_unit": row.quoted_unit,
                "name": _CURRENCY_NAMES.get(row.currency, row.currency),
                "forex_buying": float(row.forex_buying) if row.forex_buying is not None else None,
                "forex_selling": selling,
                "banknote_buying": float(row.banknote_buying) if row.banknote_buying is not None else None,
                "banknote_selling": float(row.banknote_selling) if row.banknote_selling is not None else None,
                "previous_selling": prev_selling,
                "change_percent": change_pct,
            }
        )
    rates.sort(key=lambda r: (_BULLETIN_RANK.get(r["currency"], len(_BULLETIN_RANK)), r["currency"]))
    return {
        "source": "TCMB",
        "source_url": TCMB_FX_PAGE_URL,
        "date": current_date.isoformat(),
        "previous_date": previous_date.isoformat() if previous_date is not None else None,
        "rates": rates,
    }


async def _store_fx_bulletin(
    session: AsyncSession,
) -> tuple[dict[str, Any] | None, datetime | None, bool]:
    """Build ``get_fx_bulletin()``-shaped payload from ``fx_bulletins``.

    Returns ``(payload, oldest_fetched_at, is_complete)``. If the latest stored date
    only has a single currency (e.g. a single-currency write-through from ``/macro/fx/USD``)
    while the prior date has a full bulletin, ``is_complete`` is ``False`` and the prior
    full bulletin is returned as the stale fallback candidate.
    """
    repo = MacroRepository(session)
    dates = await repo.latest_fx_bulletin_dates(limit=3)
    if not dates:
        return None, None, False
    rows = await repo.fx_bulletins_for_dates(dates)
    by_date: dict[date, list[FxBulletin]] = {}
    for row in rows:
        by_date.setdefault(row.bulletin_date, []).append(row)

    latest_date = dates[0]
    latest_rows = by_date.get(latest_date, [])
    prev_date = dates[1] if len(dates) > 1 else None
    prev_rows = by_date.get(prev_date, []) if prev_date is not None else []
    if not latest_rows:
        return None, None, False

    if len(latest_rows) < _BULLETIN_PARTIAL_PREV_THRESHOLD:
        if len(prev_rows) >= _BULLETIN_PARTIAL_PREV_THRESHOLD:
            older_date = dates[2] if len(dates) > 2 else None
            older_rows = by_date.get(older_date, []) if older_date is not None else []
            assert prev_date is not None
            fallback = _bulletin_payload_from_rows(prev_date, prev_rows, older_date, older_rows)
            return fallback, min(r.fetched_at for r in prev_rows), False
        partial = _bulletin_payload_from_rows(latest_date, latest_rows, prev_date, prev_rows)
        return partial, min(r.fetched_at for r in latest_rows), False

    payload = _bulletin_payload_from_rows(latest_date, latest_rows, prev_date, prev_rows)
    return payload, min(r.fetched_at for r in latest_rows), True


async def _write_through_fx_bulletin(session: AsyncSession, payload: dict[str, Any]) -> None:
    day = _parse_iso_date(payload.get("date"))
    if day is None:
        return
    rows: list[FxBulletinRow] = []
    for entry in payload.get("rates") or []:
        if not isinstance(entry, dict):
            continue
        code = str(entry.get("currency") or "").strip().upper()
        if not code:
            continue
        selling = _decimal_or_none(entry.get("forex_selling"))
        buying = _decimal_or_none(entry.get("forex_buying"))
        if selling is None and buying is None:
            continue
        rows.append(
            FxBulletinRow(
                bulletin_date=day,
                currency=code,
                quoted_unit=int(entry.get("quoted_unit") or 1),
                forex_buying=buying,
                forex_selling=selling,
                banknote_buying=_decimal_or_none(entry.get("banknote_buying")),
                banknote_selling=_decimal_or_none(entry.get("banknote_selling")),
                source="tcmb",
            )
        )
    if rows:
        await MacroRepository(session).upsert_fx_bulletins(rows)
        await session.commit()


async def get_fx_bulletin_store_first(
    session: AsyncSession,
    *,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Store-first replacement for ``src.adapters.macro.get_fx_bulletin()`` backed by ``fx_bulletins``."""
    now = utcnow()
    store_payload, oldest_fetched_at, is_complete = await _store_call(
        session, lambda: _store_fx_bulletin(session), (None, None, False), op="fx_bulletin.read"
    )
    aware_fetched = snapshots._aware_utc(oldest_fetched_at) if oldest_fetched_at is not None else None
    if (
        store_payload is not None
        and aware_fetched is not None
        and is_complete
        and (now - aware_fetched) <= _fx_max_age(now)
    ):
        return with_meta(
            store_payload,
            DataMeta(
                source="tcmb",
                source_url=TCMB_FX_PAGE_URL,
                as_of=store_payload["date"],
                fetched_at=aware_fetched,
                served_from="store",
            ),
        )

    await snapshots._release_read_tx(session)
    fetch_fn = fetch or macro_adapter.get_fx_bulletin
    live = await _call_live(fetch_fn(), _MSG_FX)
    if upstream_failure(live) is None and live.get("rates"):
        await _store_call(session, lambda: _write_through_fx_bulletin(session, live), None, op="fx_bulletin.write")
        return with_meta(
            live,
            DataMeta(
                source="tcmb",
                source_url=live.get("source_url") or TCMB_FX_PAGE_URL,
                as_of=live.get("date"),
                fetched_at=utcnow(),
                served_from="live",
            ),
        )

    if store_payload is not None and aware_fetched is not None:
        return with_meta(
            store_payload,
            DataMeta(
                source="tcmb",
                source_url=TCMB_FX_PAGE_URL,
                as_of=store_payload["date"],
                fetched_at=aware_fetched,
                served_from="stale",
                stale=True,
                notes=[_STALE_NOTE],
            ),
        )
    return live


# ---------------------------------------------------------------------------
# Snapshot-backed reads for live-only macro endpoints (data_snapshots)
# ---------------------------------------------------------------------------

def _refresh_tcmb_calendar_status(payload: dict[str, Any]) -> dict[str, Any]:
    """Recompute ``next`` / ``last`` against current Istanbul time when serving a cached TCMB calendar."""
    events = payload.get("events")
    if not isinstance(events, list):
        return payload
    try:
        upcoming, past = macro_adapter._calendar_status(events, datetime.now(ISTANBUL_TZ))
    except Exception:
        return payload
    return {**payload, "next": upcoming, "last": past}


async def get_tcmb_calendar_store_first(
    session: AsyncSession | None = None,
    *,
    session_factory: snapshots.SessionFactory | None = None,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
    copy_wait: float | None = None,
) -> dict[str, Any]:
    return await snapshots.read_through(
        "macro.tcmb_calendar",
        fetch or macro_adapter.get_tcmb_calendar,
        kind="macro.tcmb_calendar",
        source="tcmb",
        max_age=timedelta(seconds=macro_adapter.TTL_TCMB_CALENDAR),
        ttl=timedelta(days=30),
        session=session,
        session_factory=session_factory,
        copy_wait=copy_wait,
        source_url=macro_adapter.TCMB_CALENDAR_URL,
        is_valid=lambda p: bool(p.get("events")),
        transform_stored=_refresh_tcmb_calendar_status,
    )


async def get_market_snapshot_store_first(
    session: AsyncSession | None = None,
    *,
    session_factory: snapshots.SessionFactory | None = None,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    return await snapshots.read_through(
        "macro.markets",
        fetch or markets_adapter.get_market_snapshot,
        kind="macro.markets",
        source="tradingview",
        max_age=timedelta(seconds=markets_adapter.TTL_MARKET_SNAPSHOT),
        ttl=timedelta(days=7),
        session=session,
        session_factory=session_factory,
        as_of=lambda p: p.get("as_of"),
        is_valid=lambda p: bool(p.get("instruments")),
    )


async def get_market_history_store_first(
    key: str,
    period: str = "1y",
    *,
    session: AsyncSession | None = None,
    session_factory: snapshots.SessionFactory | None = None,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    normalized = (key or "").strip().lower()
    if normalized not in markets_adapter.INSTRUMENTS_BY_KEY:
        exc = MarketDataError(f"Bilinmeyen piyasa göstergesi: {key}", status_code=404)
        return {"key": normalized, "points": [], **error_payload(exc, markets_adapter._MSG_HISTORY)}
    try:
        spec = markets_adapter.resolve_history_period(period)
    except MarketDataError as exc:
        return {"key": normalized, "points": [], **error_payload(exc, markets_adapter._MSG_HISTORY)}

    def _last_point_date(payload: dict[str, Any]) -> str | None:
        points = payload.get("points")
        if isinstance(points, list) and points and isinstance(points[-1], dict):
            return points[-1].get("date")
        return None

    return await snapshots.read_through(
        f"macro.market_history:{normalized}:{spec.key}",
        fetch or (lambda: markets_adapter.get_market_history(normalized, spec.key)),
        kind="macro.market_history",
        source="tradingview",
        max_age=timedelta(seconds=markets_adapter.TTL_MARKET_HISTORY),
        ttl=timedelta(days=7),
        session=session,
        session_factory=session_factory,
        as_of=_last_point_date,
        is_valid=lambda p: bool(p.get("points")),
    )


async def get_macro_indicators_store_first(
    session: AsyncSession | None = None,
    *,
    session_factory: snapshots.SessionFactory | None = None,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
    copy_wait: float | None = None,
) -> dict[str, Any]:
    return await snapshots.read_through(
        "macro.indicators",
        fetch or markets_adapter.get_macro_indicators,
        kind="macro.indicators",
        source="tradingview",
        max_age=timedelta(seconds=markets_adapter.TTL_INDICATORS),
        ttl=timedelta(days=30),
        session=session,
        session_factory=session_factory,
        copy_wait=copy_wait,
        as_of=lambda p: p.get("as_of"),
        is_valid=lambda p: bool(p.get("indicators")),
    )


def _calendar_snapshot_key(
    query: calendar_adapter.CalendarQuery,
    window_start: date,
    window_end: date,
) -> str:
    canonical = json.dumps(
        {
            "countries": list(query.countries),
            "start": window_start.isoformat(),
            "end": window_end.isoformat(),
            "importance": list(query.importance),
            "tags": list(query.tags),
            "q": query.q,
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]
    return f"macro.calendar:{digest}"


_CALENDAR_STORE_YEARS = 2
# Stored calendar copies beyond which only the site's own requests are still written.
_CALENDAR_STORE_LIMIT = 200


def _is_site_calendar(query: calendar_adapter.CalendarQuery, window_start: date, window_end: date) -> bool:
    """What the calendar page asks for: whole months of the default countries, unfiltered."""
    return (
        not (query.importance or query.tags or query.q)
        and set(query.countries) <= set(calendar_adapter.DEFAULT_COUNTRIES)
        and window_start.day == 1
        and (window_end + timedelta(days=1)).day == 1
        and abs(window_start.year - calendar_adapter._today().year) <= _CALENDAR_STORE_YEARS
    )


async def _calendar_store_has_room(
    key: str, session: AsyncSession | None, factory: snapshots.SessionFactory | None
) -> bool:
    """Dates, countries and filters combine freely and each copy is large, so their number is capped.

    A key that already has a copy never adds one, so it keeps using the store.
    """

    async def check(repo: SnapshotRepository) -> bool:
        return await repo.count("macro.calendar") < _CALENDAR_STORE_LIMIT or await repo.get(key) is not None

    async def has_room() -> bool:
        if session is not None:
            return await check(SnapshotRepository(session))
        async with (factory or async_session_factory)() as own:
            return await check(SnapshotRepository(own))

    try:
        return await asyncio.wait_for(has_room(), timeout=snapshots._STORE_TIMEOUT_SECONDS)
    except snapshots._DB_ERRORS:
        if session is not None:
            await snapshots._safe_rollback(session)
        return False


def _calendar_is_valid(payload: dict[str, Any]) -> bool:
    return bool(payload.get("providers")) or not payload.get("unavailable_months")


async def get_economic_calendar_store_first(
    countries: str | Sequence[str] | None = None,
    *,
    start: str | date | None = None,
    end: str | date | None = None,
    importance: str | Sequence[str] | None = None,
    tags: str | Sequence[str] | None = None,
    q: str | None = None,
    session: AsyncSession | None = None,
    session_factory: snapshots.SessionFactory | None = None,
    fetch: Callable[[], Awaitable[dict[str, Any]]] | None = None,
    copy_wait: float | None = None,
) -> dict[str, Any]:
    try:
        query = calendar_adapter.CalendarQuery.parse(countries, start, end, importance, tags, q)
        window_start, window_end = calendar_adapter.resolve_window(query.start, query.end, calendar_adapter._today())
    except InvalidInputError as exc:
        return error_payload(exc, "Geçersiz takvim filtresi")

    live_fetch = fetch or (
        lambda: calendar_adapter.get_economic_calendar(
            countries, start=start, end=end, importance=importance, tags=tags, q=q
        )
    )
    key = _calendar_snapshot_key(query, window_start, window_end)
    stored = _is_site_calendar(query, window_start, window_end) or (
        query.q is None and await _calendar_store_has_room(key, session, session_factory)
    )
    if not stored:
        if session is not None:
            await snapshots._release_read_tx(session)
        payload = await live_fetch()
        if upstream_failure(payload) is not None:
            return payload
        meta = snapshots._live_meta(
            payload, source="tradingview", now=utcnow(), as_of=lambda p: p.get("as_of"), stale=not _calendar_is_valid(payload)
        )
        return with_meta(payload, meta)

    return await snapshots.read_through(
        key,
        live_fetch,
        kind="macro.calendar",
        source="tradingview",
        max_age=timedelta(seconds=calendar_adapter.TTL_CALENDAR),
        ttl=timedelta(days=2),
        session=session,
        session_factory=session_factory,
        copy_wait=copy_wait,
        as_of=lambda p: p.get("as_of"),
        is_valid=_calendar_is_valid,
    )


# ---------------------------------------------------------------------------
# Accuracy checks (WS4 report item 5) — writes data_quality_checks
# ---------------------------------------------------------------------------

def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return Decimal(str(round(f, 6)))


async def _check_rate_vs_borsapy(session: AsyncSession, rate_type: str, check_name: str) -> dict[str, Any]:
    try:
        ours = await tcmb_adapter.fetch_rate_history(rate_type)
        import borsapy as bp

        tcmb = await run_sync(bp.TCMB)
        their_df = await run_sync(tcmb.history, rate_type)
    except Exception as e:
        details: dict[str, Any] = {"error": f"{type(e).__name__}: {e}"}
        session.add(DataQualityCheck(check_name=check_name, subject=rate_type, status="fail", details_json=details))
        return {"check_name": check_name, "status": "fail", **details}

    ours_by_date = {o.observation_date: o for o in ours}
    their_by_date: dict[date, Any] = {}
    for ts, row in their_df.iterrows():
        d = ts.date() if hasattr(ts, "date") else ts
        their_by_date[d] = row
    common = sorted(set(ours_by_date) & set(their_by_date))

    max_dev = Decimal("0")
    mismatches = 0
    compared = 0
    for d in common:
        ours_row = ours_by_date[d]
        their_row = their_by_date[d]
        for leg, our_val in (("borrowing", ours_row.borrowing), ("lending", ours_row.lending)):
            their_val = _as_decimal(their_row.get(leg) if hasattr(their_row, "get") else None)
            compared += 1
            if our_val is None and their_val is None:
                continue
            if our_val is None or their_val is None:
                mismatches += 1
                continue
            dev = abs(our_val - their_val)
            max_dev = max(max_dev, dev)
            if dev > Decimal("0.01"):
                mismatches += 1

    status = "pass" if mismatches == 0 else ("warn" if mismatches <= 2 else "fail")
    details = {
        "dates_compared": len(common),
        "values_compared": compared,
        "mismatches": mismatches,
        "max_deviation_pp": str(max_dev),
        "our_row_count": len(ours),
        "borsapy_row_count": int(len(their_df)),
    }
    session.add(DataQualityCheck(check_name=check_name, subject=rate_type, status=status, deviation=max_dev, details_json=details))
    return {"check_name": check_name, "status": status, **details}


async def _check_cpi_vs_borsapy(session: AsyncSession) -> dict[str, Any]:
    check_name = "macro.cpi_tcmb_vs_borsapy"
    try:
        ours = await tcmb_adapter.fetch_cpi_history()
        import borsapy as bp

        inflation = await run_sync(bp.Inflation)
        their_df = await run_sync(inflation.tufe)
    except Exception as e:
        details: dict[str, Any] = {"error": f"{type(e).__name__}: {e}"}
        session.add(DataQualityCheck(check_name=check_name, subject="tuik.cpi", status="fail", details_json=details))
        return {"check_name": check_name, "status": "fail", **details}

    their_by_ym = {r.get("YearMonth"): r for r in df_to_records(their_df)}
    ours_recent = ours[:12]  # newest-first already
    max_dev = Decimal("0")
    mismatches = 0
    compared = 0
    for o in ours_recent:
        their_row = their_by_ym.get(o.year_month)
        if their_row is None:
            mismatches += 1
            continue
        for field, our_val in (("YearlyInflation", o.yoy), ("MonthlyInflation", o.mom)):
            their_val = _as_decimal(their_row.get(field))
            compared += 1
            if our_val is None and their_val is None:
                continue
            if our_val is None or their_val is None:
                mismatches += 1
                continue
            dev = abs(our_val - their_val)
            max_dev = max(max_dev, dev)
            if dev > Decimal("0.01"):
                mismatches += 1

    status = "pass" if mismatches == 0 else ("warn" if mismatches <= 2 else "fail")
    details = {"months_compared": len(ours_recent), "values_compared": compared, "mismatches": mismatches, "max_deviation_pp": str(max_dev)}
    session.add(DataQualityCheck(check_name=check_name, subject="tuik.cpi", status=status, deviation=max_dev, details_json=details))
    return {"check_name": check_name, "status": status, **details}


async def _check_usdtry_vs_tradingview(session: AsyncSession) -> dict[str, Any]:
    check_name = "macro.usdtry_bulletin_vs_tv"
    try:
        bulletins = await tcmb_adapter.fetch_fx_backfill(30, concurrency=settings.macro_fx_archive_concurrency)
        import borsapy as bp

        fx = await run_sync(lambda: bp.FX("USD"))
        tv_history = await run_sync(lambda: fx.history(period="1mo"))
    except Exception as e:
        details: dict[str, Any] = {"error": f"{type(e).__name__}: {e}"}
        session.add(DataQualityCheck(check_name=check_name, subject="USDTRY", status="fail", details_json=details))
        return {"check_name": check_name, "status": "fail", **details}

    tv_by_date: dict[str, float] = {}
    for r in df_to_records(tv_history):
        day = str(r.get("Date") or r.get("date") or r.get("index") or "")[:10]
        close = r.get("Close") if r.get("Close") is not None else r.get("close")
        if day and close is not None:
            tv_by_date[day] = float(close)

    spreads: list[float] = []
    for bulletin in bulletins[-20:]:
        usd = bulletin.rates.get("USD")
        if not usd or usd.get("forex_selling") is None:
            continue
        tv_close = tv_by_date.get(bulletin.bulletin_date.isoformat())
        if tv_close is None:
            continue
        spreads.append(float(usd["forex_selling"]) - tv_close)

    if not spreads:
        details = {"days_compared": 0, "note": "TradingView ile ortak tarih bulunamadı"}
        session.add(DataQualityCheck(check_name=check_name, subject="USDTRY", status="warn", details_json=details))
        return {"check_name": check_name, "status": "warn", **details}

    avg_spread = sum(spreads) / len(spreads)
    max_abs = max(abs(s) for s in spreads)
    status = "pass" if max_abs < 1.0 else "warn"
    details = {
        "days_compared": len(spreads),
        "avg_spread_try": round(avg_spread, 4),
        "max_abs_spread_try": round(max_abs, 4),
        "note": "TCMB ~15:30 sabit kuru ile TradingView günlük kapanışı arasında fark beklenir.",
    }
    session.add(
        DataQualityCheck(
            check_name=check_name, subject="USDTRY", status=status, deviation=Decimal(str(round(max_abs, 6))), details_json=details
        )
    )
    return {"check_name": check_name, "status": status, **details}


async def run_accuracy_checks(session: AsyncSession) -> list[dict[str, Any]]:
    """WS4 report item 5: (a) rate+corridor vs borsapy, (b) CPI vs borsapy, (c) USD/TRY
    bulletin vs TradingView. Writes one ``data_quality_checks`` row per comparison."""
    results = [
        await _check_rate_vs_borsapy(session, "policy", "macro.policy_rate_tcmb_vs_borsapy"),
        await _check_rate_vs_borsapy(session, "overnight", "macro.overnight_tcmb_vs_borsapy"),
        await _check_rate_vs_borsapy(session, "late_liquidity", "macro.late_liquidity_tcmb_vs_borsapy"),
        await _check_cpi_vs_borsapy(session),
        await _check_usdtry_vs_tradingview(session),
    ]
    await session.commit()
    return results
