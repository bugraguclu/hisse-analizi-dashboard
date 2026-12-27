"""Piyasa verileri API endpoint'leri — tarama, endeks, arama ve snapshot."""

import hashlib
import json
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.chart_currency import Currency
from src.adapters.index_adapter import get_index_data, get_index_info, get_ticker_history, list_indices
from src.adapters.price import MAX_CHART_WARMUP_BARS
from src.adapters.scanner_adapter import resolve_condition, scan_signals
from src.adapters.screener_adapter import (
    EXCLUDED_SYMBOLS,
    get_screener_templates,
    normalize_filters,
    screen_stocks,
)
from src.adapters.screener_universe import get_screener_universe
from src.adapters.search_adapter import TTL_SEARCH, list_companies, normalize_query, search_symbol
from src.adapters.stream_adapter import get_snapshot
from src.adapters.utils import (
    TTL_COMPANY_LIST,
    TTL_MARKET,
    MarketDataError,
    normalize_symbol,
    resolve_period,
    upstream_failure,
)
from src.api.limiter import limiter
from src.core.latency import COPY_WAIT_SECONDS
from src.core.meta import DataMeta, with_meta
from src.core.time import utcnow
from src.db.repository import CompanyRepository
from src.db.session import get_db
from src.services import market_calendar_service, market_service, snapshots
from src.services.sector_service import annotate_universe

market_router = APIRouter(prefix="/market", tags=["market"])
DB = Annotated[AsyncSession, Depends(get_db)]

MAX_SNAPSHOT_SYMBOLS = 50
# Every new filter set costs two upstream requests and one stored row.
SCREENER_FILTER_RATE_LIMIT = "20/minute;300/day"
_FOLD_TR = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiuCGIOSUAIU")
_DB_FALLBACK_NOTE = "Sağlayıcıya ulaşılamadı; veritabanındaki şirket kayıtları gösteriliyor."
_DB_NO_LIVE_MATCH_NOTE = "Sağlayıcıdan sonuç gelmedi; veritabanındaki şirket kayıtları gösteriliyor."


def _ok(payload: dict) -> dict:
    """Turn an adapter error payload into an HTTP error with a short Turkish detail."""
    failure = upstream_failure(payload)
    if failure is not None:
        raise HTTPException(status_code=failure[0], detail=failure[1])
    return payload


@market_router.get("/session")
async def get_session() -> dict[str, Any]:
    """Borsanın şu anki durumu: açık/kapalı, tatil, yarım gün, devre kesici ve yaklaşan özel günler.

    Resmî tatil tablosundan ve Borsa İstanbul'un KAP bildirimlerinden; veritabanına gitmez.
    """
    return market_calendar_service.session_payload()


@market_router.get("/calendar")
async def get_calendar(year: int | None = Query(None, ge=2016, le=2100)) -> dict[str, Any]:
    """Borsanın ana takvim kaydı: yılın her günü (çalışma günü, yarım gün, tatil, hafta sonu),
    kaydı kimin doğruladığı, geçmiş değişiklikler ve doğrulama bekleyenler."""
    record = market_calendar_service.record_payload(year)
    if record is None:
        raise HTTPException(status_code=404, detail="Bu yılın borsa takvimi henüz yayımlanmadı.")
    return record


def _symbol(raw: str) -> str:
    try:
        return normalize_symbol(raw)
    except MarketDataError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e


def _period(raw: str) -> str:
    try:
        resolve_period(raw)
    except MarketDataError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    return raw.strip().lower()


def _chart_options(warmup: int, currency: Currency) -> dict[str, Any]:
    """Only non-default options reach the adapter: default calls (and their cache keys) stay as they were."""
    options: dict[str, Any] = {}
    if warmup:
        options["warmup"] = warmup
    if currency != "TRY":
        options["currency"] = currency
    return options


def _filters_key(normalized_filters: dict[str, Any]) -> str:
    if not normalized_filters:
        return "default"
    canonical = json.dumps(normalized_filters, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]


def _fold_text(value: str) -> str:
    return value.translate(_FOLD_TR).casefold()


def _search_key(query: str) -> str:
    folded = _fold_text(query)
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()[:20]


async def _search_companies_db(db: AsyncSession, query: str, note: str = _DB_FALLBACK_NOTE) -> dict[str, Any] | None:
    """Fallback symbol search from tracked ``companies`` when live provider & snapshot both miss."""
    try:
        companies = await CompanyRepository(db).get_all(tier=None, include_inactive=False)
    except (SQLAlchemyError, OSError, TimeoutError):
        return None
    active = [c for c in companies if c.ticker not in EXCLUDED_SYMBOLS]
    if not active:
        return None
    needle = _fold_text(query)
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for c in active:
        ticker_folded = _fold_text(c.ticker)
        name = c.display_name or c.legal_name or ""
        name_folded = _fold_text(name)
        legal_folded = _fold_text(c.legal_name or "")
        if ticker_folded == needle:
            rank = 0
        elif ticker_folded.startswith(needle):
            rank = 1
        elif needle in ticker_folded:
            rank = 2
        elif needle in name_folded or needle in legal_folded:
            rank = 3
        else:
            continue
        ranked.append(
            (
                rank,
                c.ticker,
                {
                    "symbol": c.ticker,
                    "ticker": c.ticker,
                    "name": name,
                    "description": name,
                    "sector": c.sector,
                    "exchange": c.exchange,
                },
            )
        )
    ranked.sort(key=lambda item: (item[0], item[1]))
    results = [row for _, _, row in ranked[:20]]
    latest_seen = max((c.last_seen_at for c in active if c.last_seen_at is not None), default=None)
    return with_meta(
        {"query": query, "source": "store", "results": results},
        DataMeta(
            source="store",
            fetched_at=latest_seen or utcnow(),
            served_from="stale",
            stale=True,
            notes=[note],
        ),
    )


async def _list_companies_db(db: AsyncSession) -> dict[str, Any] | None:
    """Fallback company universe from tracked ``companies`` when live provider & snapshot both miss."""
    try:
        companies = await CompanyRepository(db).get_all(tier=None, include_inactive=False)
    except (SQLAlchemyError, OSError, TimeoutError):
        return None
    active = [c for c in companies if c.ticker not in EXCLUDED_SYMBOLS]
    if not active:
        return None
    rows = [
        {
            "symbol": c.ticker,
            "name": c.display_name or c.legal_name,
            "sector": c.sector,
            "market": c.market_segment,
        }
        for c in active
    ]
    latest_seen = max((c.last_seen_at for c in active if c.last_seen_at is not None), default=None)
    return with_meta(
        {"count": len(rows), "source": "store", "companies": rows},
        DataMeta(
            source="store",
            fetched_at=latest_seen or utcnow(),
            served_from="stale",
            stale=True,
            notes=[_DB_FALLBACK_NOTE],
        ),
    )


# --- Screener ---

@market_router.get("/screener")
async def screener(db: DB):
    """Varsayilan filtrelerle hisse taramasi (depo oncelikli, fiyat, gunluk degisim, hacim, piyasa degeri, sektor)."""
    return _ok(
        await snapshots.read_through(
            "market.screener:default",
            lambda: screen_stocks(),
            kind="market.screener",
            source="isyatirim+tradingview",
            max_age=timedelta(seconds=TTL_MARKET),
            ttl=timedelta(days=7),
            session=db,
            delay_seconds=market_service.TV_DELAY_SECONDS,
            is_valid=lambda p: bool(p.get("results")),
            copy_wait=COPY_WAIT_SECONDS,
        )
    )


@market_router.post("/screener")
@limiter.limit(SCREENER_FILTER_RATE_LIMIT)
async def screener_with_filters(request: Request, db: DB, filters: dict[str, Any] = Body(...)):
    """Ozel filtrelerle hisse taramasi (depo oncelikli).

    Kabul edilen alanlar: template, sector, index, recommendation (AL/SAT/TUT),
    <kriter>_min/_max (market_cap milyon TL; pe, pb, dividend_yield,
    upside_potential, net_margin, roe) ve TradingView tarzi [min, max]
    araliklari (market_cap_basic TL, price_earnings_ttm, price_book_fq,
    dividend_yield_recent, return_on_equity).
    """
    try:
        normalized = normalize_filters(filters)
    except MarketDataError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    if not normalized:
        return await screener(db)
    return _ok(
        await snapshots.read_through(
            f"market.screener:{_filters_key(normalized)}",
            lambda: screen_stocks(filters=normalized),
            # One row per distinct filter set: short-lived and purged on expiry (no grace).
            kind="market.screener.filtered",
            source="isyatirim+tradingview",
            max_age=timedelta(seconds=TTL_MARKET),
            ttl=timedelta(days=1),
            session=db,
            delay_seconds=market_service.TV_DELAY_SECONDS,
            is_valid=lambda p: isinstance(p.get("results"), list),
        )
    )


@market_router.get("/screener/templates")
async def screener_templates():
    """Hazir tarama sablonlari."""
    payload = _ok(await get_screener_templates())
    return with_meta(payload, DataMeta(source="isyatirim", fetched_at=utcnow(), served_from="store"))


@market_router.get("/screener/universe")
async def screener_universe(db: DB):
    """Tarama evreni: tum BIST hisseleri icin fiyat, oran, teknik, analist ve endeks uyeligi (depo oncelikli).

    Dashboard'un /tarama sayfasi filtreleme/siralamayi bu tablo uzerinde tarayicida yapar.
    """
    payload = _ok(
        await snapshots.read_through(
            "market.screener.universe",
            lambda: get_screener_universe(),
            kind="market.screener.universe",
            source="isyatirim+tradingview",
            max_age=timedelta(seconds=TTL_MARKET),
            ttl=timedelta(days=7),
            session=db,
            as_of=lambda p: p.get("as_of"),
            delay_seconds=market_service.TV_DELAY_SECONDS,
            is_valid=lambda p: bool(p.get("rows")),
            copy_wait=COPY_WAIT_SECONDS,
        )
    )
    # Rows carry their KAP sector (``kap_sector``) for the SEKTÖR filter and sector medians.
    return await annotate_universe(payload)


# --- Scanner ---

@market_router.get("/scanner")
async def scanner(db: DB, condition: str | None = Query(default=None, max_length=40)):
    """XU100 teknik sinyal taramasi (depo oncelikli; rsi_oversold, rsi_overbought, golden_cross, death_cross)."""
    try:
        resolve_condition(condition)
    except MarketDataError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    normalized = condition.strip().lower() if condition and condition.strip() else None
    return _ok(
        await snapshots.read_through(
            f"market.scanner:{normalized or 'default'}",
            lambda: scan_signals(condition=normalized),
            kind="market.scanner",
            source="tradingview",
            max_age=timedelta(seconds=TTL_MARKET),
            ttl=timedelta(days=7),
            session=db,
            delay_seconds=market_service.TV_DELAY_SECONDS,
        )
    )


# --- Index ---

@market_router.get("/indices")
async def indices():
    """Tum BIST endekslerini listele (ana endeksler icin canli kotasyon)."""
    return _ok(await list_indices())


@market_router.get("/index/{symbol}")
async def index_data(
    symbol: str,
    period: str = Query(default="1ay", max_length=10),
    warmup: int = Query(default=0, ge=0, le=MAX_CHART_WARMUP_BARS),
    currency: Currency = Query(default="TRY"),
):
    """Endeks fiyat verisi. period: 1g, 5g, 1ay, 3ay, 6ay, ytd, 1y, 2y, 5y, max.

    warmup: pencereden onceki en fazla N bar'i "warmup" alaninda ekler (gosterge
    hesaplari ve sola kaydirma icin); 0 (varsayilan) iken alan hic donmez.
    currency: TRY (varsayilan) ya da USD; USD'de her bar kendi USD/TRY
    kapanisina bolunur ve yanit son kuru "fx" alaninda tasir.
    """
    normalized_symbol, normalized_period = _symbol(symbol), _period(period)
    return _ok(await get_index_data(normalized_symbol, period=normalized_period, **_chart_options(warmup, currency)))


@market_router.get("/index/{symbol}/info")
async def index_info(symbol: str):
    """Endeks bilgileri."""
    return _ok(await get_index_info(_symbol(symbol)))


# --- Search ---

@market_router.get("/search")
async def search(db: DB, q: str = Query(min_length=1, max_length=100)):
    """BIST hisse ara (en az 2 karakter; depo/veritabani yedekli)."""
    try:
        query = normalize_query(q)
    except MarketDataError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    payload = await snapshots.read_through(
        f"market.search:{_search_key(query)}",
        lambda: search_symbol(query),
        kind="market.search",
        source="tradingview",
        max_age=timedelta(seconds=TTL_SEARCH),
        # One row per distinct query; purged on expiry (the DB company search is the fallback).
        ttl=timedelta(days=1),
        session=db,
        # borsapy also returns an empty list when the provider is down: never store that answer.
        is_valid=lambda p: bool(p.get("results")),
    )
    if upstream_failure(payload) is not None:
        return await _search_companies_db(db, query) or _ok(payload)
    if not payload.get("results"):
        fallback = await _search_companies_db(db, query, note=_DB_NO_LIVE_MATCH_NOTE)
        if fallback is not None and fallback["results"]:
            return fallback
        # A live "no match" is not an old copy, although read_through flags it as invalid.
        payload = {**payload, "meta": {**payload["meta"], "served_from": "live", "stale": False}}
    return payload


@market_router.get("/companies/all")
async def all_companies(db: DB):
    """Tum BIST sirketlerini listele (depo/veritabani yedekli)."""
    payload = await snapshots.read_through(
        "market.companies.all",
        lambda: list_companies(),
        kind="market.companies",
        source="isyatirim",
        max_age=timedelta(seconds=TTL_COMPANY_LIST),
        ttl=timedelta(days=30),
        session=db,
        is_valid=lambda p: bool(p.get("companies")),
    )
    if upstream_failure(payload) is not None:
        fallback = await _list_companies_db(db)
        if fallback is not None:
            return fallback
    return _ok(payload)


# --- Ticker History (live) ---

@market_router.get("/ticker/{ticker}/history")
async def ticker_history(
    ticker: str,
    period: str = Query(default="1ay", max_length=10),
    warmup: int = Query(default=0, ge=0, le=MAX_CHART_WARMUP_BARS),
    currency: Currency = Query(default="TRY"),
):
    """Hisse fiyat gecmisi (depo oncelikli). period: 1g, 5g, 1ay, 3ay, 6ay, ytd, 1y, 2y, 5y, max.

    warmup: pencereden onceki en fazla N bar'i "warmup" alaninda ekler (gosterge
    hesaplari ve sola kaydirma icin); 0 (varsayilan) iken alan hic donmez.
    currency: TRY (varsayilan) ya da USD; USD'de her bar kendi USD/TRY
    kapanisina bolunur ve yanit son kuru "fx" alaninda tasir.
    """
    normalized_ticker, normalized_period = _symbol(ticker), _period(period)
    return _ok(await get_ticker_history(normalized_ticker, period=normalized_period, **_chart_options(warmup, currency)))


# --- Snapshot ---

@market_router.get("/snapshot")
async def snapshot(
    symbols: str = Query(
        max_length=1000,
        description=f"Virgul ile ayrilmis semboller (en fazla {MAX_SNAPSHOT_SYMBOLS}), orn: THYAO,GARAN,SISE",
    ),
):
    """Birden fazla hisse icin anlik fiyat snapshot'i."""
    symbol_list = list(dict.fromkeys(_symbol(s) for s in symbols.split(",") if s.strip()))
    if not symbol_list:
        raise HTTPException(status_code=400, detail="En az bir sembol belirtin")
    if len(symbol_list) > MAX_SNAPSHOT_SYMBOLS:
        raise HTTPException(status_code=400, detail=f"En fazla {MAX_SNAPSHOT_SYMBOLS} sembol sorgulanabilir")
    return _ok(await get_snapshot(symbol_list))
