"""Unit + integration tests for ``GET /data/status`` (``src.services.quality_service.get_data_status``
and ``src.db.repositories.platform.platform_counts``).

Pure building blocks (``_build_domain``, ``_to_datetime``, ``_job_out``) need no DB.
``get_data_status`` itself is tested against real PostgreSQL, both empty and populated
(aggregate SQL must never fail on an empty table), and once more through the actual
FastAPI app over ASGI with a session override, per docs/data-platform.md §7.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.api.routers_data import router as data_router
from src.core.time import utcnow
from src.db.models import (
    AnalystTarget,
    CapitalIncrease,
    Company,
    DataSnapshot,
    Dividend,
    ExpectedDisclosure,
    FinancialFact,
    FinancialRatio,
    IndexMembership,
    IngestionRun,
    MarketIndex,
    NewsArticle,
    PriceBar,
    Quote,
    Shareholder,
)
from src.db.session import get_db
from src.services import quality_service as qs
from src.services.news_service import url_hash

IST = ZoneInfo("Europe/Istanbul")


# ---------------------------------------------------------------------------
# Pure building blocks
# ---------------------------------------------------------------------------


def test_to_datetime_passes_through_datetime_and_combines_date():
    dt = datetime(2026, 9, 23, 10, 0, tzinfo=IST)
    assert qs._to_datetime(dt) is dt
    combined = qs._to_datetime(date(2026, 9, 23))
    assert combined is not None and combined.date() == date(2026, 9, 23)
    assert qs._to_datetime(None) is None


def test_build_domain_empty_table_is_down():
    now = datetime(2026, 9, 23, 19, 0, tzinfo=IST)
    domain = qs._build_domain("market", row_count=0, latest=None, now=now, jobs=[], tables=[])
    assert domain["status"] == "down"
    assert domain["freshness"] == "empty"
    assert domain["jobs"] == []


def test_build_domain_fresh_data_and_ok_job_is_ok():
    now = datetime(2026, 9, 23, 19, 0, tzinfo=IST)
    run = IngestionRun(job="market.quotes", scope="universe", status="ok", started_at=utcnow())
    domain = qs._build_domain("market", row_count=10, latest=now - timedelta(minutes=5), now=now, jobs=[run], tables=[])
    assert domain["status"] == "ok"
    assert domain["freshness"] == "fresh"
    assert domain["jobs"][0]["job"] == "market.quotes"


def test_build_domain_stale_data_is_degraded():
    now = datetime(2026, 9, 23, 19, 0, tzinfo=IST)
    domain = qs._build_domain("market", row_count=10, latest=now - timedelta(days=30), now=now, jobs=[], tables=[])
    assert domain["status"] == "degraded"
    assert domain["freshness"] == "stale"


# ---------------------------------------------------------------------------
# get_data_status against real Postgres
# ---------------------------------------------------------------------------


async def test_get_data_status_on_empty_database_never_raises(pg_session):
    result = await qs.get_data_status(pg_session)

    assert result["status"] == "down"  # every domain empty
    assert {d["domain"] for d in result["domains"]} == {"universe", "market", "fundamentals", "macro", "quality"}
    assert all(d["freshness"] == "empty" for d in result["domains"])
    assert result["polling_state"] == []
    assert isinstance(result["generated_at"], datetime)


async def test_get_data_status_reflects_seeded_rows(pg_session):
    company = Company(ticker="GARAN", legal_name="Garanti BBVA", display_name="Garanti BBVA", tracking_tier="core")
    pg_session.add(company)
    await pg_session.flush()
    pg_session.add(Quote(symbol="GARAN", company_id=company.id, last=100, source="tradingview", fetched_at=utcnow()))
    pg_session.add(
        PriceBar(symbol="GARAN", company_id=company.id, bar_date=date(2026, 9, 23), close=100, source="tradingview")
    )
    pg_session.add(
        IngestionRun(
            id=uuid.uuid4(),
            job="market.quotes",
            scope="universe",
            status="ok",
            started_at=utcnow(),
            finished_at=utcnow(),
            items_total=1,
            items_ok=1,
        )
    )
    await pg_session.commit()

    result = await qs.get_data_status(pg_session)

    market = next(d for d in result["domains"] if d["domain"] == "market")
    assert market["freshness"] == "fresh"  # a quote fetched just now is well within the fresh window
    assert market["status"] == "ok"
    quotes_table = next(t for t in market["tables"] if t["table"] == "quotes")
    assert quotes_table["row_count"] == 1
    assert market["jobs"] and market["jobs"][0]["job"] == "market.quotes" and market["jobs"][0]["status"] == "ok"


async def test_get_data_status_is_fast(pg_session):
    started = time.monotonic()
    await qs.get_data_status(pg_session)
    elapsed = time.monotonic() - started
    assert elapsed < 1.0, f"/data/status took {elapsed:.3f}s (must answer in well under 1s)"


# ---------------------------------------------------------------------------
# ASGI transport, real DB via a session override (docs/data-platform.md §7)
# ---------------------------------------------------------------------------


async def test_data_status_endpoint_over_asgi(pg_session, pg_url):
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def db():
        async with factory() as session:
            yield session

    company = Company(ticker="THYAO", legal_name="THY", display_name="THY", tracking_tier="core")
    pg_session.add(company)
    await pg_session.flush()
    pg_session.add(Quote(symbol="THYAO", company_id=company.id, last=300, source="tradingview", fetched_at=utcnow()))
    await pg_session.commit()

    app = FastAPI()
    app.include_router(data_router)
    app.dependency_overrides[get_db] = db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/data/status")
    finally:
        await engine.dispose()

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"generated_at", "status", "domains", "polling_state"}
    assert len(body["domains"]) == 5
    market = next(d for d in body["domains"] if d["domain"] == "market")
    assert any(t["row_count"] >= 1 for t in market["tables"])


async def test_quality_status_filter_applies_to_the_latest_result_only(pg_session):
    from src.db.models import DataQualityCheck
    from src.db.repositories.platform import QualityCheckRepository

    october, december = datetime(2026, 10, 5, tzinfo=UTC), datetime(2026, 12, 25, tzinfo=UTC)
    pg_session.add_all([
        DataQualityCheck(check_name="freshness.quotes", subject="fixed", status="fail", checked_at=october),
        DataQualityCheck(check_name="freshness.quotes", subject="fixed", status="pass", checked_at=december),
        DataQualityCheck(check_name="freshness.quotes", subject="broken", status="pass", checked_at=october),
        DataQualityCheck(check_name="freshness.quotes", subject="broken", status="fail", checked_at=december),
    ])
    await pg_session.commit()

    repo = QualityCheckRepository(pg_session)
    assert [row.subject for row in await repo.latest(status="fail")] == ["broken"]
    assert [row.subject for row in await repo.latest(status="pass", check_name="freshness.quotes")] == ["fixed"]


async def test_data_quality_endpoint_over_asgi_returns_persisted_checks(pg_session, pg_url):
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def db():
        async with factory() as session:
            yield session

    from src.db.repositories.platform import QualityCheckRepository

    QualityCheckRepository(pg_session).record(
        {"check_name": "freshness.quotes", "subject": "quotes", "status": "fail", "expected": None, "actual": None, "details": {}}
    )
    await pg_session.commit()

    app = FastAPI()
    app.include_router(data_router)
    app.dependency_overrides[get_db] = db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/data/quality", params={"status": "fail"})
    finally:
        await engine.dispose()

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["check_name"] == "freshness.quotes"
    assert body[0]["status"] == "fail"


async def test_get_data_status_uses_max_universe_freshness_and_surfaces_enriched_tables_and_jobs(pg_session):
    now = utcnow()
    stale_ref = now - timedelta(days=30)
    company = Company(
        ticker="ASELS",
        legal_name="ASELSAN",
        display_name="ASELSAN",
        tracking_tier="core",
        reference_updated_at=stale_ref,
        last_seen_at=now,
    )
    idx = MarketIndex(code="XU100", name_tr="BIST 100")
    pg_session.add_all([company, idx])
    await pg_session.flush()

    pg_session.add(IndexMembership(index_code="XU100", ticker="ASELS", company_id=company.id, fetched_at=now))
    pg_session.add(
        Dividend(company_id=company.id, ex_date=date(2026, 9, 1), gross_rate_pct=10, source="isyatirim", fetched_at=now)
    )
    pg_session.add(
        CapitalIncrease(
            company_id=company.id, event_date=date(2026, 9, 2), kind="bonus", source="isyatirim", fetched_at=now
        )
    )
    pg_session.add(
        Shareholder(company_id=company.id, holder_name="TSKGV", share_pct=74.2, source="isyatirim", fetched_at=now)
    )
    pg_session.add(AnalystTarget(company_id=company.id, source="isyatirim", target_mean=120.0, fetched_at=now))
    pg_session.add(
        ExpectedDisclosure(
            company_id=company.id, subject="Finansal", dedup_key="k1", source="kap", fetched_at=now
        )
    )
    pg_session.add(
        NewsArticle(
            title="Haber",
            url="https://example.com/asels",
            url_hash=url_hash("https://example.com/asels"),
            published_at=now,
            created_at=now,
        )
    )
    pg_session.add(FinancialFact(company_id=company.id, period="2026/06", computed_at=now))
    pg_session.add(FinancialRatio(company_id=company.id, period="2026/06", basis="annual", calculated_at=now))
    pg_session.add(
        DataSnapshot(key="test:status", kind="test", payload={"ok": True}, source="test", fetched_at=now)
    )
    for job_name in ("news", "market.bars.reconcile", "market.bars.reconcile.backfill", "market.accuracy"):
        pg_session.add(
            IngestionRun(
                id=uuid.uuid4(),
                job=job_name,
                scope="all",
                status="ok",
                started_at=now,
                finished_at=now,
            )
        )
    await pg_session.commit()

    result = await qs.get_data_status(pg_session)
    assert {d["domain"] for d in result["domains"]} == {"universe", "market", "fundamentals", "macro", "quality"}

    universe = next(d for d in result["domains"] if d["domain"] == "universe")
    assert universe["freshness"] == "fresh"
    assert universe["status"] == "ok"
    assert "news" in {j["job"] for j in universe["jobs"]}
    u_tables = {t["table"]: t for t in universe["tables"]}
    assert u_tables["companies"]["latest"] is not None
    for tbl in ("dividends", "capital_increases", "shareholders", "analyst_targets", "expected_disclosures", "news_items"):
        assert u_tables[tbl]["row_count"] == 1
        assert u_tables[tbl]["latest"] is not None

    market = next(d for d in result["domains"] if d["domain"] == "market")
    assert {"market.bars.reconcile", "market.bars.reconcile.backfill", "market.accuracy"} <= {
        j["job"] for j in market["jobs"]
    }

    fundamentals = next(d for d in result["domains"] if d["domain"] == "fundamentals")
    assert fundamentals["freshness"] == "fresh"
    f_tables = {t["table"]: t for t in fundamentals["tables"]}
    assert f_tables["financial_facts"]["row_count"] == 1
    assert f_tables["financial_facts"]["latest"] is not None
    assert f_tables["financial_ratios"]["latest"] is not None

    quality = next(d for d in result["domains"] if d["domain"] == "quality")
    q_tables = {t["table"]: t for t in quality["tables"]}
    assert q_tables["data_snapshots"]["latest"] is not None
