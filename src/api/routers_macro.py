"""Makro ekonomik veri API endpoint'leri.

Hata sözleşmesi: geçersiz döviz kodu / periyot → 400, TCMB bülteninde olmayan
kod ya da bilinmeyen piyasa göstergesi → 404, kaynağa ulaşılamıyor → 503, kaynak
verisi kullanılamaz → 502 (kısa Türkçe ``detail``). Ekonomik takvim kaynağı
boşsa hata değil ``available: false``.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.economic_calendar import get_economic_calendar
from src.adapters.macro import get_fx_bulletin, get_tcmb_calendar
from src.adapters.macro_markets import get_macro_indicators, get_market_history, get_market_snapshot
from src.adapters.utils import upstream_failure
from src.core.latency import COPY_WAIT_SECONDS
from src.db.session import get_db
from src.services import macro_service

macro_router = APIRouter(prefix="/macro", tags=["macro"])
DB = Annotated[AsyncSession, Depends(get_db)]


def _respond(payload: Any) -> Any:
    failure = upstream_failure(payload)
    if failure is not None:
        status_code, detail = failure
        raise HTTPException(status_code=status_code, detail=detail)
    return payload


@macro_router.get("/tcmb")
async def tcmb_rates(db: DB):
    """Güncel politika faizi ve faiz koridoru (gecelik, geç likidite); depo öncelikli (+``meta``)."""
    return _respond(await macro_service.get_tcmb_store_first(db))


@macro_router.get("/policy-rate")
async def policy_rate(db: DB):
    """TCMB politika faizi (tarihe göre en son karar) + son 24 karar; depo öncelikli."""
    return _respond(await macro_service.get_policy_rate_store_first(db))


@macro_router.get("/tcmb-calendar")
async def tcmb_calendar(db: DB):
    """TCMB PPK toplantıları / özetleri, Enflasyon Raporu ve FİR tarihleri; türe göre sıradaki ve son olay (depo öncelikli)."""
    return _respond(
        await macro_service.get_tcmb_calendar_store_first(
            db, fetch=get_tcmb_calendar, copy_wait=COPY_WAIT_SECONDS
        )
    )


@macro_router.get("/inflation")
async def inflation(db: DB):
    """TÜFE ve ÜFE: en son dönem (yıllık / aylık ayrı) + geçmiş; depo öncelikli."""
    return _respond(await macro_service.get_inflation_store_first(db))


@macro_router.get("/fx-bulletin")
async def fx_bulletin(db: DB):
    """TCMB gösterge niteliğindeki günlük kur bülteni: tüm dövizler + önceki bültene göre değişim; depo öncelikli."""
    return _respond(await macro_service.get_fx_bulletin_store_first(db, fetch=get_fx_bulletin))


@macro_router.get("/fx/{currency}")
async def fx_rates(db: DB, currency: str = "USD"):
    """TCMB döviz kuru (1 birim). currency: USD, EUR, GBP, JPY, CHF, vb.; depo öncelikli."""
    return _respond(await macro_service.get_fx_store_first(db, currency.strip().upper()))


@macro_router.get("/markets")
async def market_snapshot(db: DB):
    """Tahvil getirileri (basit yıllık), döviz, altın/gümüş, Brent, DXY — son değer ve günlük değişim; depo öncelikli."""
    return _respond(await macro_service.get_market_snapshot_store_first(db, fetch=get_market_snapshot))


@macro_router.get("/markets/{key}/history")
async def market_history(
    db: DB,
    key: Annotated[str, Path(min_length=2, max_length=20, pattern=r"^[A-Za-z0-9_]+$")],
    period: Annotated[str, Query(max_length=5, description="1ay, 3ay, 6ay, ytd, 1y, 2y, 5y")] = "1y",
):
    """Piyasa göstergesinin kapanış geçmişi (gerçek takvim penceresi) ve dönem değişimi; depo öncelikli."""
    return _respond(
        await macro_service.get_market_history_store_first(
            key, period, session=db, fetch=lambda: get_market_history(key, period)
        )
    )


@macro_router.get("/indicators")
async def macro_indicators(db: DB):
    """Büyüme, istihdam, dış denge, rezerv ve maliye göstergeleri (son iki gözlem, referans dönemi); depo öncelikli."""
    return _respond(
        await macro_service.get_macro_indicators_store_first(
            db, fetch=get_macro_indicators, copy_wait=COPY_WAIT_SECONDS
        )
    )


@macro_router.get("/calendar")
async def economic_calendar(
    db: DB,
    countries: Annotated[
        str | None,
        Query(max_length=100, description="Ülke kodları, virgülle (TR,US,EU,DE,GB,...) ya da 'all'. Varsayılan: TR,US"),
    ] = None,
    start: Annotated[
        str | None, Query(max_length=10, description="Pencere başı (dahil), YYYY-AA-GG. Varsayılan: geçen ayın 1'i")
    ] = None,
    end: Annotated[
        str | None, Query(max_length=10, description="Pencere sonu (dahil), YYYY-AA-GG. Varsayılan: gelecek ayın sonu")
    ] = None,
    importance: Annotated[
        str | None, Query(max_length=20, description="Önem: low, mid, high (virgülle birden fazla)")
    ] = None,
    tags: Annotated[
        str | None,
        Query(max_length=200, description="Konu etiketleri, virgülle: rates, inflation, labor, growth, surveys, ..."),
    ] = None,
    q: Annotated[
        str | None, Query(min_length=2, max_length=100, description="Olay / ülke adında arama (Türkçe karakter duyarsız)")
    ] = None,
):
    """Ekonomik takvim (TradingView; Türkçe adlar doviz.com'dan), zamana göre sıralı; depo öncelikli."""
    return _respond(
        await macro_service.get_economic_calendar_store_first(
            countries,
            start=start,
            end=end,
            importance=importance,
            tags=tags,
            q=q,
            session=db,
            fetch=lambda: get_economic_calendar(
                countries, start=start, end=end, importance=importance, tags=tags, q=q
            ),
            copy_wait=COPY_WAIT_SECONDS,
        )
    )
