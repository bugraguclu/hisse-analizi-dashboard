"""Haber toplama servisi (Faz 2).

Yazma:
1. Google News RSS'ten hisse bazlı, ilgililik süzgecinden geçmiş haberler çekilir (adapters/news.py).
2. Her haber ``news_articles`` tablosunda bir kez tutulur (URL'nin MD5'i tekil); hangi şirketlerle
   ilgili olduğu ``news_mentions`` tablosundadır. Aynı şirket için son 35 günde aynı başlıkla
   gelen başka URL (aynı ajans haberinin kopyası) yeniden yazılmaz.

Okuma: aynı olayı anlatan başlıklar (``cluster``) tek satırda toplanır; ilk yayımlanan haber
gösterilir, diğerleri ``also`` listesinde kaynak olarak kalır.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.news import PRESS_NAMES, fetch_news, fold
from src.db.models import Company, NewsArticle, NewsMention, NewsSource

logger = structlog.get_logger(__name__)

_TITLE_DEDUP_WINDOW = timedelta(days=35)
_CLUSTER_WINDOW = timedelta(hours=72)
_CLUSTER_MIN_SHARED = 3
_CLUSTER_MIN_RATIO = 0.6
_STEM = 5  # Turkish suffixes vary ("yolları", "yollarından"): compare word beginnings
_STOPWORDS = frozenset(
    "ve ile icin bir bu da de mi mu ne den dan ise gibi daha en cok son yeni olarak oldu olan "
    "hisse hisseleri hisselerinde borsa bist kap the of and".split()
)
_YEAR_RE = re.compile(r"(?:19|20)\d\d")
MAX_ITEMS = 300
LATEST_MAX_ARTICLES = 2000  # a week of every tracked company's news


@dataclass
class NewsRow:
    """One article as served; ``also`` holds other outlets' copies of the same story."""

    title: str
    url: str
    source_name: str | None
    published_at: datetime
    tickers: list[str] = field(default_factory=list)
    also: list[NewsRow] = field(default_factory=list)
    snippet: str | None = None  # kept for API compatibility: the feed carries no summary


def title_key(title: str) -> str:
    """Normalized headline used to spot the same story under another URL."""
    return re.sub(r"[^a-z0-9]+", " ", fold(title or "")).strip()


def url_hash(url: str) -> uuid.UUID:
    return uuid.UUID(bytes=hashlib.md5(url.encode("utf-8"), usedforsecurity=False).digest())


def story_stems(title: str, ignore: Iterable[str] = ()) -> frozenset[str]:
    """Word beginnings that carry a headline's story; ``ignore`` holds company names and codes."""
    skip = {word[:_STEM] for name in ignore for word in title_key(name).split()}
    return frozenset(
        word[:_STEM]
        for word in title_key(title).split()
        if (len(word) >= 3 or word.isdigit()) and word not in _STOPWORDS and word[:_STEM] not in skip
    )


def _same_story(a: frozenset[str], b: frozenset[str]) -> bool:
    shared = len(a & b)
    return shared >= _CLUSTER_MIN_SHARED and shared >= _CLUSTER_MIN_RATIO * min(len(a), len(b))


def _numbers_conflict(a: frozenset[str], b: frozenset[str]) -> bool:
    """Each headline has a figure the other lacks ("450 lira" / "520 lira"); years do not count."""
    first, second = ({s for s in stems if s.isdigit() and not _YEAR_RE.fullmatch(s)} for stems in (a, b))
    return bool(first - second and second - first)


def cluster(rows: Sequence[NewsRow], ignore: Iterable[str] = ()) -> list[NewsRow]:
    """Fold copies of one story into its earliest article (``also``); newest story first.

    A headline joins a story that began at most 72 hours earlier when it shares at least
    three story words, covering 60% of the shorter headline, with any article of that story.
    Different companies' results are worded alike, so headlines about other companies than
    the earliest article's, or with conflicting figures, stay apart.
    """
    ignore = list(ignore)
    # (earliest article, its own tickers, stems of every copy)
    stories: list[tuple[NewsRow, frozenset[str], list[frozenset[str]]]] = []
    for row in sorted(rows, key=lambda r: r.published_at):
        stems = story_stems(row.title, ignore)
        home: NewsRow | None = None
        for lead, tickers, copies in reversed(stories):
            if row.published_at - lead.published_at > _CLUSTER_WINDOW:
                break
            if row.tickers and tickers and tickers.isdisjoint(row.tickers):
                continue
            if any(_same_story(stems, other) and not _numbers_conflict(stems, other) for other in copies):
                home = lead
                copies.append(stems)
                break
        if home is None:
            stories.append((row, frozenset(row.tickers), [stems]))
            continue
        home.also.append(row)
        for ticker in row.tickers:
            if ticker not in home.tickers:
                home.tickers.append(ticker)
    return sorted((lead for lead, _, _ in stories), key=lambda lead: lead.published_at, reverse=True)


def company_names(company: Company) -> list[str]:
    """Every name and code a headline may use for the company (for ``story_stems``)."""
    ticker = str(company.ticker)
    return [ticker, str(company.display_name or ""), *PRESS_NAMES.get(ticker, ()), *(company.aliases or [])]


async def _recent_title_keys(session: AsyncSession, company_id: Any) -> set[str]:
    since = datetime.now(timezone.utc) - _TITLE_DEDUP_WINDOW
    rows = await session.execute(
        select(NewsArticle.title)
        .join(NewsMention, NewsMention.article_id == NewsArticle.id)
        .where(NewsMention.company_id == company_id, NewsMention.published_at >= since)
    )
    return {title_key(str(title)) for (title,) in rows.all()}


async def _source_id(session: AsyncSession, name: str, cache: dict[str, int]) -> int | None:
    name = name.strip()[:200]
    if not name:
        return None
    if name not in cache:
        await session.execute(pg_insert(NewsSource).values(name=name).on_conflict_do_nothing(index_elements=["name"]))
        cache[name] = (await session.execute(select(NewsSource.id).where(NewsSource.name == name))).scalar_one()
    return cache[name]


async def store_items(session: AsyncSession, company: Company, items: Sequence[dict]) -> int:
    """Write fetched items for ``company``; returns how many were new for it. Does not commit."""
    if not items:
        return 0
    seen_titles = await _recent_title_keys(session, company.id)
    sources: dict[str, int] = {}
    added = 0
    for item in items:
        key = title_key(item["title"])
        if not key or key in seen_titles:
            continue
        seen_titles.add(key)
        digest = url_hash(item["url"])
        article_id = (
            await session.execute(
                pg_insert(NewsArticle)
                .values(
                    url_hash=digest,
                    url=item["url"],
                    title=item["title"][:512],
                    source_id=await _source_id(session, item.get("source_name") or "", sources),
                    published_at=item["published_at"],
                )
                .on_conflict_do_nothing(index_elements=["url_hash"])
                .returning(NewsArticle.id)
            )
        ).scalar_one_or_none()
        published_at = item["published_at"]
        if article_id is None:  # already stored for another company
            article_id, published_at = (
                await session.execute(
                    select(NewsArticle.id, NewsArticle.published_at).where(NewsArticle.url_hash == digest)
                )
            ).one()
        inserted = (
            await session.execute(
                pg_insert(NewsMention)
                .values(company_id=company.id, article_id=article_id, published_at=published_at)
                .on_conflict_do_nothing(index_elements=["company_id", "article_id"])
                .returning(NewsMention.article_id)
            )
        ).scalar_one_or_none()
        added += inserted is not None
    return added


async def ingest_for_company(
    session: AsyncSession,
    company: Company,
    exclude_names: Sequence[str] = (),
    days: int = 30,
) -> int:
    """Bir şirketin son ``days`` günlük haberlerini çeker ve dedup ile kaydeder.

    ``exclude_names``: adı bu şirketin adını içeren diğer şirketler (ör. AKSA için
    "Aksa Enerji") — onların haberleri bu şirkete yazılmaz.
    Dönen değer: yeni eklenen haber sayısı.
    """
    ticker = str(company.ticker)
    name = str(company.display_name or company.legal_name or ticker)
    aliases = [str(a) for a in (company.aliases or [])]
    items = await fetch_news(ticker, name, exclude_names=exclude_names, aliases=aliases, days=days)
    added = await store_items(session, company, items)
    await session.commit()
    logger.info("news_ingested", ticker=ticker, new=added, fetched=len(items), days=days)
    return added


async def _rows(session: AsyncSession, article_filter: Any, limit: int) -> list[NewsRow]:
    """Newest articles matching ``article_filter`` with every company they mention."""
    articles = (
        await session.execute(
            select(NewsArticle.id, NewsArticle.title, NewsArticle.url, NewsSource.name, NewsArticle.published_at)
            .outerjoin(NewsSource, NewsSource.id == NewsArticle.source_id)
            .where(article_filter)
            .order_by(desc(NewsArticle.published_at))
            .limit(limit)
        )
    ).all()
    if not articles:
        return []
    tickers: dict[int, list[str]] = {}
    mentions = await session.execute(
        select(NewsMention.article_id, Company.ticker)
        .join(Company, Company.id == NewsMention.company_id)
        .where(NewsMention.article_id.in_([a.id for a in articles]))
        .order_by(Company.ticker)
    )
    for article_id, ticker in mentions.all():
        tickers.setdefault(article_id, []).append(str(ticker))
    return [
        NewsRow(title=a.title, url=a.url, source_name=a.name, published_at=a.published_at, tickers=tickers.get(a.id, []))
        for a in articles
    ]


async def get_news(session: AsyncSession, company: Company, hours: int = 48, limit: int = MAX_ITEMS) -> list[NewsRow]:
    """Bir şirketin son ``hours`` saatteki haberleri: aynı olayın kopyaları tek satırda, yeniden eskiye."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    mentioned = (
        select(NewsMention.article_id)
        .where(NewsMention.company_id == company.id, NewsMention.published_at >= since)
        .order_by(desc(NewsMention.published_at))
        .limit(limit)
    )
    rows = await _rows(session, NewsArticle.id.in_(mentioned), limit)
    return cluster(rows, company_names(company))


async def get_latest(session: AsyncSession, hours: int = 24, limit: int = 60) -> tuple[list[NewsRow], bool]:
    """Takip edilen tüm şirketlerin son haberleri (piyasa akışı), aynı olayın kopyaları tek satırda.

    İkinci değer: süre içinde listeye sığmayan daha eski haber kaldı mı.
    """
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = await _rows(session, NewsArticle.published_at >= since, LATEST_MAX_ARTICLES + 1)
    stories = await asyncio.to_thread(cluster, rows[:LATEST_MAX_ARTICLES])  # ~0.2 s for a full week
    return stories[:limit], len(rows) > LATEST_MAX_ARTICLES or len(stories) > limit
