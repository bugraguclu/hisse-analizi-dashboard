"""Daily archive: compact, dated copies of data the site otherwise overwrites.

Most of what the site shows is either live-only (screener fields, macro market
quotes) or stored as a "latest" row that the next refresh replaces (analyst
targets, shareholders, index constituents). This module keeps one compressed
copy per dataset and day in ``daily_archive`` so the history is there when an
analysis needs it (news vs. price, valuation over time, target revisions...).

Space: rows are turned into column-oriented JSON (each column name once, values of
one kind next to each other), numbers are rounded to six significant digits, and
the result is LZMA-compressed. A day whose content equals the last stored day's
(weekends, holidays, unchanged ownership lists) is not stored at all — when
reading, a missing day means "same as the previous stored day". A day whose data
could not be collected gets a marker row instead: it reads as a day without rows,
so the previous day's values are not taken for it.

Reading: ``load`` returns the rows as plain dicts; ``scripts/export_archive.py``
writes them to CSV.
"""

from __future__ import annotations

import hashlib
import json
import lzma
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import delete, desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.utils import MarketDataError, upstream_failure
from src.db.models import AnalystTarget, Company, DailyArchive, IndexMembership, Shareholder

logger = structlog.get_logger(__name__)

FORMAT_VERSION = 1
MISSING_HASH = "missing"  # content_hash of a day that could not be collected (real hashes are MD5)
_SIGNIFICANT_DIGITS = 6

Row = dict[str, Any]
Collector = Callable[[AsyncSession], Awaitable[list[Row]]]


def _scalar(value: Any) -> Any:
    """A JSON scalar: numbers rounded to six significant digits, lists joined, dates as ISO text."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        rounded = float(f"{value:.{_SIGNIFICANT_DIGITS}g}")
        return int(rounded) if rounded.is_integer() and abs(rounded) < 1e15 else rounded
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple, set, frozenset)):
        return ",".join(str(v) for v in value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def pack(rows: Sequence[Row]) -> tuple[bytes, str, int]:
    """``rows`` → (compressed payload, content hash, uncompressed size)."""
    columns: dict[str, list[Any]] = {}
    for index, row in enumerate(rows):
        for key, value in row.items():
            columns.setdefault(key, [None] * index).append(_scalar(value))
        for values in columns.values():
            if len(values) <= index:
                values.append(None)
    raw = json.dumps(
        {"v": FORMAT_VERSION, "n": len(rows), "columns": columns}, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
    return lzma.compress(raw, preset=9 | lzma.PRESET_EXTREME), digest, len(raw)


def unpack(payload: bytes) -> list[Row]:
    """Inverse of ``pack`` (missing values come back as ``None``)."""
    data = json.loads(lzma.decompress(payload))
    columns: dict[str, list[Any]] = data["columns"]
    return [{key: values[i] for key, values in columns.items()} for i in range(int(data["n"]))]


async def store(session: AsyncSession, dataset: str, day: date, rows: Sequence[Row]) -> str:
    """Archive ``rows`` as ``dataset`` for ``day``: ``stored`` | ``unchanged`` | ``empty``. Does not commit."""
    if not rows:
        return "empty"
    payload, digest, raw_bytes = pack(rows)
    previous = (
        await session.execute(
            select(DailyArchive.content_hash)
            .where(DailyArchive.dataset == dataset, DailyArchive.day < day)
            .order_by(desc(DailyArchive.day))
            .limit(1)
        )
    ).scalar_one_or_none()
    if previous == digest:
        await session.execute(
            delete(DailyArchive).where(
                DailyArchive.dataset == dataset, DailyArchive.day == day, DailyArchive.content_hash == MISSING_HASH
            )
        )
        return "unchanged"
    values = {"payload": payload, "content_hash": digest, "row_count": len(rows), "raw_bytes": raw_bytes}
    await session.execute(
        pg_insert(DailyArchive)
        .values(dataset=dataset, day=day, **values)
        .on_conflict_do_update(index_elements=["dataset", "day"], set_=values)
    )
    return "stored"


async def mark_missing(session: AsyncSession, dataset: str, day: date) -> None:
    """Record that ``dataset`` has no data for ``day``; a copy stored earlier that day is kept. Does not commit."""
    payload, _, raw_bytes = pack([])
    await session.execute(
        pg_insert(DailyArchive)
        .values(dataset=dataset, day=day, payload=payload, content_hash=MISSING_HASH, row_count=0, raw_bytes=raw_bytes)
        .on_conflict_do_nothing(index_elements=["dataset", "day"])
    )


async def load(
    session: AsyncSession, dataset: str, start: date | None = None, end: date | None = None
) -> list[tuple[date, list[Row]]]:
    """Stored days of ``dataset`` in ``[start, end]``, oldest first, as ``(day, rows)``.

    A day that could not be collected comes back with no rows.
    """
    query = select(DailyArchive.day, DailyArchive.payload).where(DailyArchive.dataset == dataset)
    if start is not None:
        query = query.where(DailyArchive.day >= start)
    if end is not None:
        query = query.where(DailyArchive.day <= end)
    result = await session.execute(query.order_by(DailyArchive.day))
    return [(day, unpack(payload)) for day, payload in result.all()]


async def summary(session: AsyncSession) -> list[Row]:
    """Per dataset: stored days, first/last day, compressed and uncompressed bytes."""
    result = await session.execute(
        select(
            DailyArchive.dataset,
            func.count(),
            func.min(DailyArchive.day),
            func.max(DailyArchive.day),
            func.sum(func.octet_length(DailyArchive.payload)),
            func.sum(DailyArchive.raw_bytes),
        )
        .where(DailyArchive.content_hash != MISSING_HASH)
        .group_by(DailyArchive.dataset)
        .order_by(DailyArchive.dataset)
    )
    return [
        {"dataset": name, "days": days, "first": first, "last": last, "bytes": int(size), "raw_bytes": int(raw)}
        for name, days, first, last, size, raw in result.all()
    ]


# ---------------------------------------------------------------------------
# Datasets
# ---------------------------------------------------------------------------

_SCREENER_SKIP = {"name", "sector_tr", "industry_tr"}  # labels: kept in `companies`, not per day
_MACRO_SKIP = {"updated_at", "name", "label", "label_tr", "unit", "group", "description"}


def _plain(rows: Iterable[Row], skip: set[str], sort_key: str) -> list[Row]:
    cleaned = [{k: v for k, v in row.items() if k not in skip and v is not None} for row in rows]
    return sorted(cleaned, key=lambda row: str(row.get(sort_key, "")))


def _provider_rows(payload: Row, key: str) -> list[Row]:
    """Rows of a live payload; an error payload or an empty answer is a failure, not an empty day."""
    failure = upstream_failure(payload)
    rows = payload.get(key)
    if failure is not None or not rows:
        raise MarketDataError(failure[1] if failure else "Sağlayıcıdan boş yanıt alındı")
    return list(rows)


async def _screener(_: AsyncSession) -> list[Row]:
    """Every BIST stock's screener row: price, valuation, profitability, technicals, analyst fields."""
    from src.adapters.screener_universe import get_screener_universe

    payload = await get_screener_universe()
    return _plain(_provider_rows(payload, "rows"), _SCREENER_SKIP, "symbol")


async def _macro_markets(_: AsyncSession) -> list[Row]:
    """Bond yields, FX, commodities and global gauges: last value and previous close."""
    from src.adapters.macro_markets import get_market_snapshot

    payload = await get_market_snapshot()
    return _plain(_provider_rows(payload, "instruments"), _MACRO_SKIP, "key")


async def _macro_indicators(_: AsyncSession) -> list[Row]:
    """Growth, employment, external balance, reserves, budget: last two observations."""
    from src.adapters.macro_markets import get_macro_indicators

    payload = await get_macro_indicators()
    return _plain(_provider_rows(payload, "indicators"), _MACRO_SKIP, "key")


async def _index_members(session: AsyncSession) -> list[Row]:
    result = await session.execute(
        select(IndexMembership.index_code, IndexMembership.ticker).order_by(
            IndexMembership.index_code, IndexMembership.ticker
        )
    )
    members: dict[str, list[str]] = {}
    for code, ticker in result.all():
        members.setdefault(str(code), []).append(str(ticker))
    return [{"index": code, "members": tickers} for code, tickers in members.items()]


async def _analyst_targets(session: AsyncSession) -> list[Row]:
    t = AnalystTarget
    result = await session.execute(
        select(
            Company.ticker, t.source, t.as_of, t.target_low, t.target_high, t.target_mean, t.target_median,
            t.analysts_count, t.recommendation, t.upside_pct,
        )
        .join(Company, Company.id == t.company_id)
        .order_by(Company.ticker, t.source)
    )
    return [{k: v for k, v in row._mapping.items() if v is not None} for row in result.all()]


async def _shareholders(session: AsyncSession) -> list[Row]:
    s = Shareholder
    result = await session.execute(
        select(Company.ticker, s.source, s.holder_name, s.share_pct, s.as_of)
        .join(Company, Company.id == s.company_id)
        .order_by(Company.ticker, s.source, desc(s.share_pct), s.holder_name)
    )
    return [{k: v for k, v in row._mapping.items() if v is not None} for row in result.all()]


async def _company_ratios(session: AsyncSession) -> list[Row]:
    """Free float and foreign ownership per company (overwritten in ``companies``)."""
    result = await session.execute(
        select(Company.ticker, Company.free_float_pct, Company.foreign_ratio_pct, Company.tracking_tier)
        .where(Company.is_active.is_(True))
        .order_by(Company.ticker)
    )
    return [{k: v for k, v in row._mapping.items() if v is not None} for row in result.all()]


DATASETS: dict[str, Collector] = {
    "screener": _screener,
    "macro_markets": _macro_markets,
    "macro_indicators": _macro_indicators,
    "index_members": _index_members,
    "analyst_targets": _analyst_targets,
    "shareholders": _shareholders,
    "company_ratios": _company_ratios,
}


async def run_daily(session: AsyncSession, day: date, names: Sequence[str] | None = None) -> dict[str, str]:
    """Archive every dataset for ``day``; one failing dataset does not stop the others."""
    outcome: dict[str, str] = {}
    for name in names or list(DATASETS):
        try:
            rows = await DATASETS[name](session)
            outcome[name] = await store(session, name, day, rows)
            await session.commit()
        except Exception as e:  # noqa: BLE001 - best effort per dataset
            await session.rollback()
            outcome[name] = f"error: {type(e).__name__}"
            logger.warning("archive_dataset_failed", dataset=name, error=f"{type(e).__name__}: {e}")
            try:
                await mark_missing(session, name, day)
                await session.commit()
            except Exception as marker_error:  # noqa: BLE001 - e.g. the database itself is down
                await session.rollback()
                logger.warning("archive_marker_not_saved", dataset=name, error=str(marker_error))
    logger.info("archive_daily_done", day=day.isoformat(), **outcome)
    return outcome


def failed_datasets(outcome: dict[str, str]) -> list[str]:
    """Datasets of a ``run_daily`` outcome that could not be archived."""
    return [name for name, result in outcome.items() if result.startswith("error")]
