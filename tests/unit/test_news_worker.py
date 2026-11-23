"""Tests for Feature 9: news adapter error propagation, bulk upsert, and news_worker observability."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.adapters import news, utils
from src.db.models import Company, IngestionRun, NewsItem
from src.services import ingestion, news_service
from src.workers import news_worker

NOW = datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc)


async def test_fetch_news_propagates_upstream_http_errors_and_retries_transient(monkeypatch):
    monkeypatch.setattr(utils, "_HTTP_RETRY_BASE_DELAY", 0.0)

    # 1) Persistent 429 raises HTTPStatusError (never silently returns [])
    calls = 0

    def rate_limited(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, text="too many requests", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(rate_limited))
    monkeypatch.setattr(news, "get_http_client", lambda: client)
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await news.fetch_news("THYAO", "Türk Hava Yolları")
    assert exc_info.value.response.status_code == 429
    assert calls == 2  # max_attempts=2
    await client.aclose()

    # 2) Transport error propagates
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("rss unreachable")

    offline_client = httpx.AsyncClient(transport=httpx.MockTransport(offline))
    monkeypatch.setattr(news, "get_http_client", lambda: offline_client)
    with pytest.raises(httpx.ConnectError):
        await news.fetch_news("THYAO", "Türk Hava Yolları")
    await offline_client.aclose()

    # 3) Transient 503 followed by 200 recovers cleanly
    flaky_calls = 0
    rss = (
        '<?xml version="1.0" encoding="UTF-8"?><rss><channel>'
        '<item><title>THYAO yeni uçak siparişi - BloombergHT</title>'
        '<link>https://news.google.com/rss/articles/THY1?oc=5</link>'
        f'<pubDate>{datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")}</pubDate>'
        '<source url="https://bloomberght.com">BloombergHT</source></item>'
        '</channel></rss>'
    )

    def flaky(request: httpx.Request) -> httpx.Response:
        nonlocal flaky_calls
        flaky_calls += 1
        if flaky_calls == 1:
            return httpx.Response(503, text="busy", request=request)
        return httpx.Response(200, text=rss, request=request)

    flaky_client = httpx.AsyncClient(transport=httpx.MockTransport(flaky))
    monkeypatch.setattr(news, "get_http_client", lambda: flaky_client)
    items = await news.fetch_news("THYAO", "Türk Hava Yolları")
    assert flaky_calls == 2
    assert len(items) == 1 and items[0]["url"] == "https://news.google.com/rss/articles/THY1"
    await flaky_client.aclose()


async def test_save_company_news_uses_single_bulk_insert_and_dedups(pg_session):
    company = Company(ticker="THYAO", legal_name="THY A.O.", display_name="Türk Hava Yolları", tracking_tier="core")
    pg_session.add(company)
    await pg_session.commit()

    base = datetime.now(timezone.utc) - timedelta(hours=2)
    batch = [
        {
            "title": f"THYAO yeni hat açılışı {i}",
            "url": f"https://news.example.com/thy/{i}",
            "snippet": f"Özet {i}",
            "source_name": "Kaynak",
            "published_at": base + timedelta(minutes=i),
        }
        for i in range(10)
    ]
    # Add in-batch duplicate URL and duplicate folded title
    batch.append({**batch[0], "title": "THYAO farklı başlık ama aynı URL"})
    batch.append({**batch[1], "url": "https://news.example.com/thy/dup-title", "title": "thyao yeni hat acilisi 1!"})

    query_count = 0
    sync_engine = pg_session.bind.sync_engine

    def _count(*_args, **_kwargs):
        nonlocal query_count
        query_count += 1

    event.listen(sync_engine, "before_cursor_execute", _count)
    try:
        inserted = await news_service.save_company_news(pg_session, company, batch)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _count)
    await pg_session.commit()

    # 1 SELECT for recent title keys + 1 bulk INSERT ... ON CONFLICT DO NOTHING RETURNING
    assert query_count == 2
    assert len(inserted) == 10

    # Second call with same items inserts 0 rows (URL + title dedup)
    again = await news_service.save_company_news(pg_session, company, batch)
    await pg_session.commit()
    assert again == []
    total = (await pg_session.execute(select(NewsItem))).scalars().all()
    assert len(total) == 10


async def test_save_company_news_bulk_insert_works_on_sqlite():
    import uuid

    sqlite_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with sqlite_engine.begin() as conn:
        await conn.run_sync(lambda c: NewsItem.__table__.create(c))
    factory = async_sessionmaker(sqlite_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as session:
            company = Company(id=uuid.uuid4(), ticker="GARAN", legal_name="Garanti", display_name="Garanti")
            items = [
                {
                    "title": f"GARAN haber {i}",
                    "url": f"https://news.example.com/garan/{i}",
                    "snippet": None,
                    "source_name": "AA",
                    "published_at": datetime.now(timezone.utc) - timedelta(hours=1),
                }
                for i in range(3)
            ]
            inserted = await news_service.save_company_news(session, company, items)
            await session.commit()
            assert len(inserted) == 3
            assert await news_service.save_company_news(session, company, items) == []
    finally:
        await sqlite_engine.dispose()


async def test_news_worker_records_ingestion_runs_and_backs_off_on_total_outage(pg_session, pg_url, monkeypatch):
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    monkeypatch.setattr(news_worker, "async_session_factory", factory)
    monkeypatch.setattr(ingestion, "async_session_factory", factory)

    @asynccontextmanager
    async def allow_lock(_name):
        yield True

    monkeypatch.setattr(news_worker, "source_lock", allow_lock)

    pg_session.add_all(
        [
            Company(ticker="THYAO", legal_name="THY", display_name="Türk Hava Yolları", tracking_tier="core"),
            Company(ticker="GARAN", legal_name="Garanti", display_name="Garanti BBVA", tracking_tier="core"),
        ]
    )
    await pg_session.commit()

    try:
        # 1) Partial failure: THYAO succeeds, GARAN gets 429 -> status="partial", no raise
        async def partial_fetch(ticker: str, name: str, **_kwargs):
            if ticker == "GARAN":
                req = httpx.Request("GET", "https://news.google.com/rss")
                raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, request=req))
            return [
                {
                    "title": "THYAO yolcu rekoru",
                    "url": "https://news.example.com/thy/partial",
                    "snippet": "",
                    "source_name": "AA",
                    "published_at": datetime.now(timezone.utc) - timedelta(hours=1),
                }
            ]

        monkeypatch.setattr(news_service, "fetch_news", partial_fetch)
        added = await news_worker._poll_once()
        assert added == 1

        # 2) Total outage: every company fails -> raises RuntimeError and records status="failed"
        async def outage_fetch(ticker: str, name: str, **_kwargs):
            raise httpx.ConnectError("google news blocked")

        monkeypatch.setattr(news_service, "fetch_news", outage_fetch)
        with pytest.raises(RuntimeError, match="all 2 companies failed"):
            await news_worker._poll_once()

        # 3) Locked cycle skips cleanly without adding another IngestionRun
        @asynccontextmanager
        async def busy_lock(_name):
            yield False

        monkeypatch.setattr(news_worker, "source_lock", busy_lock)
        assert await news_worker._poll_once() == 0

        async with factory() as check_session:
            runs = list(
                (
                    await check_session.execute(
                        select(IngestionRun).where(IngestionRun.job == "news").order_by(IngestionRun.started_at)
                    )
                )
                .scalars()
                .all()
            )
        assert len(runs) == 2
        assert (runs[0].status, runs[0].items_total, runs[0].items_ok, runs[0].items_failed) == ("partial", 2, 1, 1)
        assert runs[0].details_json["new_items"] == 1
        assert runs[0].details_json["failed_tickers"] == ["GARAN"]
        assert (runs[1].status, runs[1].items_total, runs[1].items_ok, runs[1].items_failed) == ("failed", 2, 0, 2)
        assert runs[1].error and "all 2 companies failed" in runs[1].error
    finally:
        await engine.dispose()
