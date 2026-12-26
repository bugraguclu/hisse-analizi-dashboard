"""Haber API endpoint'leri (Faz 2): hisse bazlı haberler ve piyasa geneli akış."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.utils import InvalidInputError, normalize_symbol
from src.db.models import Company
from src.db.session import get_db
from src.services import news_service
from src.services.news_service import NewsRow

news_router = APIRouter(prefix="/news", tags=["news"])

DB = Annotated[AsyncSession, Depends(get_db)]


def _item(row: NewsRow) -> dict[str, Any]:
    return {
        "title": row.title,
        "url": row.url,
        "snippet": row.snippet,
        "source": row.source_name,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        # Every tracked company the story concerns, and other outlets' copies of it.
        "tickers": row.tickers,
        "also": [
            {"title": o.title, "url": o.url, "source": o.source_name, "published_at": o.published_at.isoformat()}
            for o in row.also
        ],
    }


@news_router.get("/latest")
async def get_latest_news(
    db: DB,
    hours: int = Query(default=24, ge=1, le=168),
    limit: int = Query(default=60, ge=1, le=200),
):
    """Takip edilen tüm şirketlerin son X saatteki haberleri (yeniden eskiye).

    ``truncated``: süre içinde listeye sığmayan daha eski haberler var.
    """
    items, truncated = await news_service.get_latest(db, hours=hours, limit=limit)
    return {"hours": hours, "count": len(items), "truncated": truncated, "news": [_item(n) for n in items]}


@news_router.get("/{ticker}")
async def get_ticker_news(
    ticker: str,
    db: DB,
    hours: int = Query(default=48, ge=1, le=720),
):
    """Son X saatteki haberler (yeniden eskiye); aynı olayın kopyaları ``also`` altında."""
    try:
        t = normalize_symbol(ticker)
    except InvalidInputError as e:
        raise HTTPException(status_code=400, detail=e.message) from e
    company = (
        await db.execute(select(Company).where(Company.ticker == t))
    ).scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail=f"{t} takip edilen şirketler arasında bulunamadı")

    items = await news_service.get_news(db, company, hours=hours)
    return {"ticker": t, "hours": hours, "count": len(items), "news": [_item(n) for n in items]}
