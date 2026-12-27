"""Temel analiz API endpoint'leri.

Hata sözleşmesi: geçersiz sembol → 400, bilinmeyen sembol → 404, veri
sağlayıcısına ulaşılamıyor → 503, sağlayıcı verisi kullanılamaz → 502; ``detail``
her zaman kısa bir Türkçe mesajdır. Boş kaynaklar (ör. bankalarda nakit akışı,
KAP takvimi boş) hata değildir: boş liste + ``available: false`` döner.
"""

import asyncio
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.fundamentals import (
    ISTANBUL_TZ,
    TTL_DISCLOSURES,
    TTL_SNAPSHOT,
    fetch_live_news_strict,
    get_company_info,
    get_fast_info,
    get_live_news,
)
from src.adapters.utils import InvalidInputError, MarketDataError, finite_float, normalize_symbol, upstream_failure
from src.core.latency import COPY_WAIT_SECONDS
from src.core.meta import DataMeta, as_of_label, with_meta
from src.core.time import utcnow
from src.db.models import Company
from src.db.repositories.market import QuoteRepository
from src.db.repositories.platform import SnapshotRepository
from src.db.repository import CompanyRepository, EventFilters, NormalizedEventRepository
from src.db.session import get_db
from src.services import fundamentals_service, market_service, reference_service, snapshots

fundamentals_router = APIRouter(prefix="/fundamentals", tags=["fundamentals"])
_DEFAULT_GET_LIVE_NEWS = get_live_news
_LIVE_NEWS_STALE_NOTE = "Sağlayıcıya ulaşılamadı; son kayıtlı veri gösteriliyor."


def _symbol(raw: str) -> str:
    """Normalize ``thyao`` / ``THYAO.IS`` → ``THYAO``; invalid input → 400."""
    try:
        return normalize_symbol(raw)
    except InvalidInputError as e:
        raise HTTPException(status_code=400, detail=e.message) from e


def _respond(payload: Any) -> Any:
    """Map adapter error payloads to HTTP errors; pass successful payloads through."""
    failure = upstream_failure(payload)
    if failure is not None:
        status_code, detail = failure
        raise HTTPException(status_code=status_code, detail=detail)
    return payload


def _latest_news_date(payload: dict[str, Any]) -> str | None:
    items = payload.get("news")
    if not isinstance(items, list):
        return None
    for item in items:
        if isinstance(item, dict) and item.get("published_at"):
            return as_of_label(item["published_at"])
    return None


async def _live_news_db_fallback(db: AsyncSession, symbol: str, limit: int = 10) -> dict[str, Any] | None:
    """Fallback to stored KAP ``normalized_events`` when both live KAP and snapshot miss."""
    try:
        events = await NormalizedEventRepository(db).get_page(
            EventFilters(source_code="kap", tickers=[symbol]), limit=limit
        )
    except (SQLAlchemyError, OSError, TimeoutError):
        return None
    if not events:
        return None
    items: list[dict[str, Any]] = []
    for event in events:
        published = event.published_at
        local_date = published.astimezone(ISTANBUL_TZ).strftime("%d.%m.%Y %H:%M:%S") if published else None
        items.append(
            {
                "Date": local_date,
                "Title": event.title,
                "URL": event.event_url,
                "published_at": published.isoformat() if published else None,
            }
        )
    latest_created = max((e.created_at for e in events if e.created_at is not None), default=None)
    latest_published = max((e.published_at for e in events if e.published_at is not None), default=None)
    return with_meta(
        {"ticker": symbol, "source": "KAP (depo)", "news": items, "available": True},
        DataMeta(
            source="kap",
            as_of=as_of_label(latest_published.astimezone(ISTANBUL_TZ)) if latest_published else None,
            fetched_at=latest_created or utcnow(),
            served_from="stale",
            stale=True,
            notes=[_LIVE_NEWS_STALE_NOTE],
        ),
    )


def _company_profile_fields(company: Company) -> dict[str, Any]:
    """Profile fields of ``info`` that the ``companies`` row holds."""
    fields = {
        "sector": company.sector,
        "industry": company.industry or company.sector,
        "market": company.market_segment,
        "website": company.website,
    }
    return {key: value for key, value in fields.items() if value}


async def _with_stored_profile(db: AsyncSession, symbol: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Fill profile fields the live answer lacks (KAP page not read) from the last stored copy, then ``companies``."""
    info = payload.get("info")
    required = ("sector", "market", "website")
    if payload.get("error") or not isinstance(info, dict) or not info or all(info.get(k) for k in required):
        return payload
    filled = dict(info)

    def fill(stored: Any) -> None:
        for key in (*required, "industry", "longBusinessSummary"):
            if isinstance(stored, dict) and stored.get(key) and not filled.get(key):
                filled[key] = stored[key]

    async def fill_from_store() -> None:
        row = await SnapshotRepository(db).get(f"fundamentals.info:{symbol}")
        fill(row.payload.get("info") if row is not None and isinstance(row.payload, dict) else None)
        if not all(filled.get(k) for k in required):
            company = await CompanyRepository(db).get_by_ticker(symbol)
            fill(_company_profile_fields(company) if company is not None else None)

    try:
        await asyncio.wait_for(fill_from_store(), timeout=snapshots._STORE_TIMEOUT_SECONDS)
    except snapshots._DB_ERRORS:
        # The answer itself does not depend on the store.
        await snapshots._safe_rollback(db)
    return {**payload, "info": filled}


async def _company_info_db_fallback(db: AsyncSession, symbol: str) -> dict[str, Any] | None:
    """Fallback company profile from stored ``companies`` (+ ``quotes``) when live & snapshot miss."""
    try:
        company = await CompanyRepository(db).get_by_ticker(symbol)
    except (SQLAlchemyError, OSError, TimeoutError):
        return None
    if company is None:
        return None
    quote = None
    try:
        quote = (await QuoteRepository(db).get_many([symbol])).get(symbol)
    except (SQLAlchemyError, OSError, TimeoutError):
        quote = None

    info: dict[str, Any] = {
        "currency": (quote.currency if quote and quote.currency else "TRY"),
        "exchange": company.exchange or "BIST",
        "name": company.display_name or company.legal_name,
        "longName": company.legal_name or company.display_name,
    }
    info.update(_company_profile_fields(company))
    free_float = finite_float(company.free_float_pct)
    if free_float is not None:
        info["free_float"] = free_float
    foreign_ratio = finite_float(company.foreign_ratio_pct)
    if foreign_ratio is not None:
        info["foreign_ratio"] = foreign_ratio

    last_price = finite_float(quote.last) if quote is not None else None
    paid_in = finite_float(company.paid_in_capital)
    if quote is not None:
        for src_attr, dst_key in (
            ("last", "last_price"),
            ("open", "open"),
            ("high", "day_high"),
            ("low", "day_low"),
            ("prev_close", "previous_close"),
            ("change", "change"),
            ("change_pct", "change_percent"),
            ("volume", "volume"),
            ("turnover", "amount"),
            ("market_cap", "market_cap"),
        ):
            val = finite_float(getattr(quote, src_attr, None))
            if val is not None:
                info[dst_key] = val
        if quote.quote_time is not None:
            info["updated_at"] = quote.quote_time.astimezone(ISTANBUL_TZ).isoformat()
    if paid_in is not None and paid_in > 0:
        info["shares"] = int(round(paid_in))
        if last_price is not None and last_price > 0:
            info["market_cap"] = round(last_price * paid_in, 2)

    fetched_candidates = [
        ts
        for ts in (
            quote.fetched_at if quote is not None else None,
            company.reference_updated_at,
            company.last_seen_at,
            company.updated_at,
        )
        if ts is not None
    ]
    fetched_at = max(fetched_candidates) if fetched_candidates else utcnow()
    as_of = as_of_label(quote.session_date) if quote is not None and quote.session_date is not None else None
    return with_meta(
        {"ticker": symbol, "source": "KAP/BIST (depo)", "info": info},
        DataMeta(
            source="store",
            as_of=as_of,
            fetched_at=fetched_at,
            served_from="stale",
            stale=True,
            delay_seconds=market_service.TV_DELAY_SECONDS if quote is not None else None,
            notes=[_LIVE_NEWS_STALE_NOTE],
        ),
    )


@fundamentals_router.get("/{ticker}/info")
async def company_info(ticker: str, db: AsyncSession = Depends(get_db)):
    """Şirket künyesi (KAP) + canlı fiyat özeti (depo/snapshot yedekli, ``meta`` ile)."""
    symbol = _symbol(ticker)

    async def fetch() -> dict[str, Any]:
        return await _with_stored_profile(db, symbol, await get_company_info(symbol))

    payload = await snapshots.read_through(
        f"fundamentals.info:{symbol}",
        fetch,
        kind="fundamentals.info",
        source="tradingview+isyatirim+kap",
        max_age=timedelta(seconds=TTL_SNAPSHOT),
        ttl=timedelta(days=7),
        session=db,
        delay_seconds=market_service.TV_DELAY_SECONDS,
        is_valid=lambda p: bool(p.get("info")),
        copy_wait=COPY_WAIT_SECONDS,
    )
    failure = upstream_failure(payload)
    if failure is not None and failure[0] >= 500:
        fallback = await _company_info_db_fallback(db, symbol)
        if fallback is not None:
            return fallback
    return _respond(payload)


@fundamentals_router.get("/{ticker}/fast-info")
async def fast_info(ticker: str):
    """Canlı fiyat, piyasa değeri (fiyat × pay adedi), F/K, PD/DD, 52 hafta aralığı."""
    return _respond(await get_fast_info(_symbol(ticker)))


@fundamentals_router.get("/{ticker}/balance-sheet")
async def balance_sheet(ticker: str, quarterly: bool = False):
    """Bilanço (TL). ``quarterly=true`` ara dönemleri de içerir; dönemler yeniden eskiye.

    Depo öncelikli (KAP ilk açıklanan + İş Yatırım ara dönemler); ``meta`` ile.
    """
    return _respond(
        await fundamentals_service.get_statement_view(
            _symbol(ticker), section="balance", quarterly=quarterly, copy_wait=COPY_WAIT_SECONDS
        )
    )


@fundamentals_router.get("/{ticker}/income-statement")
async def income_statement(ticker: str, quarterly: bool = False):
    """Gelir tablosu (TL, mali yıl başından kümülatif; çeyreklikte ``discrete`` tek çeyrek değerleri)."""
    return _respond(
        await fundamentals_service.get_statement_view(
            _symbol(ticker), section="income", quarterly=quarterly, copy_wait=COPY_WAIT_SECONDS
        )
    )


@fundamentals_router.get("/{ticker}/cashflow")
async def cashflow(ticker: str, quarterly: bool = False):
    """Nakit akış tablosu (TL, kümülatif). Bankalarda ``available: false``. Depo öncelikli."""
    return _respond(await fundamentals_service.get_cashflow_view(_symbol(ticker), quarterly=quarterly, copy_wait=COPY_WAIT_SECONDS))


async def _reference(fetch: Any, ticker: str, db: AsyncSession) -> dict[str, Any]:
    """Store-first reference payload (+ ``meta``); provider failures keep the legacy error contract."""
    symbol = _symbol(ticker)
    try:
        payload, meta = await fetch(db, symbol, copy_wait=COPY_WAIT_SECONDS)
    except MarketDataError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    return with_meta(payload, meta)


@fundamentals_router.get("/{ticker}/dividends")
async def dividends(ticker: str, db: AsyncSession = Depends(get_db)):
    """Nakit temettü geçmişi (İş Yatırım; depo öncelikli, ``meta`` ile)."""
    return await _reference(reference_service.get_dividends, ticker, db)


@fundamentals_router.get("/{ticker}/holders")
async def holders(ticker: str, db: AsyncSession = Depends(get_db)):
    """Ortaklık yapısı (İş Yatırım şirket kartı; depo öncelikli)."""
    return await _reference(reference_service.get_holders, ticker, db)


@fundamentals_router.get("/{ticker}/recommendations")
async def recommendations(ticker: str, db: AsyncSession = Depends(get_db)):
    """İş Yatırım önerisi ve hedef fiyatı (depo öncelikli)."""
    return await _reference(reference_service.get_recommendations, ticker, db)


@fundamentals_router.get("/{ticker}/price-targets")
async def price_targets(ticker: str, db: AsyncSession = Depends(get_db)):
    """Analist hedef fiyat konsensüsü (hedeffiyat.com.tr; depo öncelikli) + güncel fiyat."""
    return await _reference(reference_service.get_price_targets, ticker, db)


@fundamentals_router.get("/{ticker}/earnings-dates")
async def earnings_dates(ticker: str, db: AsyncSession = Depends(get_db)):
    """KAP beklenen finansal rapor tarihleri (boşsa ``available: false``; depo öncelikli)."""
    return await _reference(reference_service.get_earnings_dates, ticker, db)


@fundamentals_router.get("/{ticker}/live-ratios")
async def live_ratios(ticker: str):
    """Finansal oranlar: akım kalemleri TTM, stok kalemleri son bilanço, canlı piyasa değeri.

    Tablolar depodan (KAP ilk açıklanan bazında kanonik kalemler), fiyat canlı; ``meta`` ile.
    """
    return _respond(await fundamentals_service.get_live_ratios_view(_symbol(ticker), copy_wait=COPY_WAIT_SECONDS))


@fundamentals_router.get("/{ticker}/live-news")
async def live_news(ticker: str, db: AsyncSession = Depends(get_db)):
    """Son KAP bildirimleri (boşsa ``available: false``; snapshot/depo yedekli, ``meta`` ile)."""
    symbol = _symbol(ticker)
    fetch_fn = fetch_live_news_strict if get_live_news is _DEFAULT_GET_LIVE_NEWS else get_live_news
    payload = await snapshots.read_through(
        f"fundamentals.live_news:{symbol}",
        lambda: fetch_fn(symbol),
        kind="fundamentals.live_news",
        source="kap",
        max_age=timedelta(seconds=TTL_DISCLOSURES),
        ttl=timedelta(days=7),
        session=db,
        as_of=_latest_news_date,
        copy_wait=COPY_WAIT_SECONDS,
    )
    failure = upstream_failure(payload)
    if failure is not None:
        status_code, _detail = failure
        if 400 <= status_code < 500:
            return _respond(payload)
        fallback = await _live_news_db_fallback(db, symbol)
        if fallback is not None:
            return fallback
        # Preserve graceful unavailable contract for live-news when KAP is unreachable and no copy exists.
        return with_meta(
            {"ticker": symbol, "source": "KAP (borsapy)", "news": [], "available": False},
            DataMeta(
                source="kap",
                fetched_at=utcnow(),
                served_from="stale",
                stale=True,
                notes=[_LIVE_NEWS_STALE_NOTE],
            ),
        )
    return payload
