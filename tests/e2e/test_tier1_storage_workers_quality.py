"""Tier 1 E2E Feature Coverage: F4 (DB/Units/TZ), F5 (Workers/Locks), F6 (Quality/Status), F7 (Retention)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import (
    AuditLog,
    DataQualityCheck,
    DataSnapshot,
    FinancialFact,
    FinancialRatio,
    FinancialStatement,
    FxBulletin,
    IdempotencyReceipt,
    IngestionRun,
    MacroObservation,
    NewsArticle,
    NewsMention,
    NormalizedEvent,
    PollingState,
    PriceBar,
    Quote,
    RawEvent,
)
from src.services.news_service import url_hash
from tests.e2e.conftest import age_dt

ISTANBUL_TZ = ZoneInfo("Europe/Istanbul")


# ===========================================================================
# F4 — DB Persistence, Provenance, Units, Timezones & Batched Repos (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f4_financial_statements_full_tl_units_and_provenance(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    company = await seed_company("THYAO")
    r = await client.get("/financials", params={"ticker": "THYAO"})
    assert r.status_code == 200
    items = r.json()
    assert len(items) > 0

    stmt_rows = (
        await e2e_db.execute(select(FinancialStatement).where(FinancialStatement.company_id == company.id))
    ).scalars().all()
    assert len(stmt_rows) > 0
    for row in stmt_rows:
        assert row.source in ("kap", "isyatirim")
        assert row.fetched_at is not None
        assert row.fetched_at.tzinfo is not None

    facts = (
        await e2e_db.execute(select(FinancialFact).where(FinancialFact.company_id == company.id))
    ).scalars().all()
    assert len(facts) > 0
    # Fake KAP HTML reports 240,000 in 1000000TL => 240,000,000,000 full TL
    latest_fact = max(facts, key=lambda f: f.period)
    assert float(latest_fact.total_assets) == pytest.approx(240_000_000_000.0)


@pytest.mark.asyncio
async def test_t1_f4_financial_ratios_percentage_points_and_basis(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    company = await seed_company("THYAO")
    r = await client.get("/financials/ratios", params={"ticker": "THYAO"})
    assert r.status_code == 200
    ratios_out = r.json()
    assert len(ratios_out) > 0

    db_ratios = (
        await e2e_db.execute(select(FinancialRatio).where(FinancialRatio.company_id == company.id))
    ).scalars().all()
    assert {r.basis for r in db_ratios}.issubset({"ttm", "annual"})
    assert any(r.gross_margin is not None and float(r.gross_margin) > 1.0 for r in db_ratios)


@pytest.mark.asyncio
async def test_t1_f4_price_bars_and_quotes_provenance_and_timezone(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r_bar = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r_bar.status_code == 200
    r_snap = await client.get("/market/snapshot", params={"symbols": "THYAO"})
    assert r_snap.status_code == 200

    bar = (await e2e_db.execute(select(PriceBar).where(PriceBar.symbol == "THYAO"))).scalars().first()
    assert bar is not None
    assert bar.source in ("tradingview", "isyatirim")
    assert bar.fetched_at.tzinfo is not None

    quote = (await e2e_db.execute(select(Quote).where(Quote.symbol == "THYAO"))).scalar_one_or_none()
    assert quote is not None
    assert quote.fetched_at.tzinfo is not None


@pytest.mark.asyncio
async def test_t1_f4_tcmb_jpy_100_to_1_normalization_and_nonpositive_rate_drop(
    e2e_db: AsyncSession,
) -> None:
    from src.services import macro_service

    await macro_service.ingest_rates(e2e_db)
    await macro_service.ingest_fx(e2e_db, backfill_days=2)

    # Late liquidity borrowing is 0.00 in TCMB -> must NOT be stored as 0
    ll_borrow = (
        await e2e_db.execute(
            select(MacroObservation).where(MacroObservation.series_code == "tcmb.late_liquidity.borrowing")
        )
    ).scalars().all()
    assert ll_borrow == []

    # JPY Unit=100 in fake XML (22.50 per 100 JPY) -> normalized to 0.2250 per 1 JPY
    jpy_rows = (
        await e2e_db.execute(select(FxBulletin).where(FxBulletin.currency == "JPY"))
    ).scalars().all()
    assert len(jpy_rows) >= 1
    latest_jpy = max(jpy_rows, key=lambda r: r.bulletin_date)
    assert float(latest_jpy.forex_selling) == pytest.approx(0.225, rel=1e-3)


@pytest.mark.asyncio
async def test_t1_f4_batched_macro_latest_many_and_market_series_many(
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    # Contract (PROJECT.md F4 & M1↔M2/M3): MacroRepository.latest_many & MarketBarRepository.series_many
    from src.db.repositories.macro import MacroRepository
    from src.db.repositories.market import MarketBarRepository

    c1 = await seed_company("THYAO")
    c2 = await seed_company("GARAN")
    now = datetime.now(timezone.utc)
    e2e_db.add_all(
        [
            MacroObservation(
                series_code="tcmb.policy_rate",
                observation_date=date(2026, 10, 1),
                value=Decimal("42.5"),
                source="tcmb",
                fetched_at=now,
            ),
            MacroObservation(
                series_code="tcmb.policy_rate",
                observation_date=date(2026, 11, 20),
                value=Decimal("40.0"),
                source="tcmb",
                fetched_at=now,
            ),
            MacroObservation(
                series_code="tuik.cpi.yoy",
                observation_date=date(2026, 10, 1),
                value=Decimal("41.2"),
                source="tuik",
                fetched_at=now,
            ),
        ]
    )
    e2e_db.add_all(
        [
            PriceBar(
                symbol="THYAO",
                company_id=c1.id,
                interval="1d",
                bar_date=date(2026, 11, 19),
                close=Decimal("305.0"),
                source="tradingview",
                fetched_at=now,
            ),
            PriceBar(
                symbol="GARAN",
                company_id=c2.id,
                interval="1d",
                bar_date=date(2026, 11, 19),
                close=Decimal("120.0"),
                source="tradingview",
                fetched_at=now,
            ),
        ]
    )
    await e2e_db.commit()

    latest = await MacroRepository(e2e_db).latest_many(["tcmb.policy_rate", "tuik.cpi.yoy"])
    assert set(latest.keys()) == {"tcmb.policy_rate", "tuik.cpi.yoy"}
    assert float(latest["tcmb.policy_rate"].value) == pytest.approx(40.0)

    series = await MarketBarRepository(e2e_db).series_many(
        ["THYAO", "GARAN"], interval="1d", since=date(2026, 11, 1)
    )
    assert set(series.keys()) == {"THYAO", "GARAN"}
    assert len(series["THYAO"]) == 1
    assert len(series["GARAN"]) == 1


@pytest.mark.asyncio
async def test_t1_f4_enrich_bars_updates_fetched_at(
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    # Contract (PROJECT.md M1↔M2/M3): MarketBarRepository.enrich_bars updates turnover, vwap, and fetched_at
    from src.db.repositories.market import MarketBarRepository

    company = await seed_company("THYAO")
    old_ts = age_dt(72)
    bar_day = date(2026, 11, 19)
    e2e_db.add(
        PriceBar(
            symbol="THYAO",
            company_id=company.id,
            interval="1d",
            bar_date=bar_day,
            close=Decimal("305.0"),
            source="tradingview",
            fetched_at=old_ts,
        )
    )
    await e2e_db.commit()

    repo = MarketBarRepository(e2e_db)
    await repo.enrich_bars(
        [
            {
                "symbol": "THYAO",
                "interval": "1d",
                "bar_date": bar_day,
                "turnover": Decimal("1500000000.00"),
                "vwap": Decimal("306.50"),
                "volume": Decimal("4900000"),
            }
        ]
    )
    await e2e_db.commit()

    refreshed = (await e2e_db.execute(select(PriceBar).where(PriceBar.symbol == "THYAO"))).scalar_one()
    assert float(refreshed.turnover) == pytest.approx(1_500_000_000.0)
    assert refreshed.fetched_at > old_ts


# ===========================================================================
# F5 — Worker Sync, Advisory Locks & IngestionRun Tracking (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f5_market_worker_run_once_updates_runs_and_polling_state(
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
) -> None:
    from src.workers import market_worker

    await seed_company("THYAO")
    sources = await seed_sources()

    res = await market_worker.run_market_once(symbols=["THYAO"], jobs=("market.quotes", "market.bars.daily"))
    assert "market.quotes" in res
    assert "market.bars.daily" in res

    runs = (
        await e2e_db.execute(select(IngestionRun).where(IngestionRun.job == "market.bars.daily"))
    ).scalars().all()
    assert len(runs) == 1
    assert runs[0].status == "ok"
    assert runs[0].finished_at is not None

    ps = (
        await e2e_db.execute(select(PollingState).where(PollingState.source_id == sources["price"].id))
    ).scalar_one_or_none()
    assert ps is not None
    assert ps.last_success_at is not None


@pytest.mark.asyncio
async def test_t1_f5_fundamentals_worker_run_once_tracks_statements_and_ratios(
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
) -> None:
    from src.workers import fundamentals_worker

    await seed_company("THYAO")
    sources = await seed_sources()

    res = await fundamentals_worker.run_fundamentals_once(tickers=["THYAO"])
    assert res["fundamentals.statements"]["status"] in ("ok", "partial")
    assert res["fundamentals.ratios"]["status"] in ("ok", "partial")

    ps = (
        await e2e_db.execute(select(PollingState).where(PollingState.source_id == sources["financials"].id))
    ).scalar_one_or_none()
    assert ps is not None
    assert ps.last_success_at is not None


@pytest.mark.asyncio
async def test_t1_f5_macro_worker_run_once_records_ingestion_runs(
    e2e_db: AsyncSession,
) -> None:
    from src.workers import macro_worker

    res = await macro_worker.run_macro_once(jobs=("macro.rates", "macro.inflation"))
    assert res["macro.rates"]["rows_upserted"] > 0
    assert res["macro.inflation"]["rows_upserted"] > 0

    jobs = (await e2e_db.execute(select(IngestionRun.job))).scalars().all()
    assert "macro.rates" in jobs
    assert "macro.inflation" in jobs


@pytest.mark.asyncio
async def test_t1_f5_reference_worker_syncs_universe_and_reference(
    e2e_db: AsyncSession,
) -> None:
    from src.db.models import Company, IndexMembership
    from src.workers import reference_worker

    res = await reference_worker.run_reference_once(tickers=["THYAO"])
    assert "universe" in res
    assert sum(res["counts"]["companies"].values()) >= 1

    thyao = (await e2e_db.execute(select(Company).where(Company.ticker == "THYAO"))).scalar_one_or_none()
    assert thyao is not None
    memberships = (
        await e2e_db.execute(select(IndexMembership).where(IndexMembership.ticker == "THYAO"))
    ).scalars().all()
    assert len(memberships) >= 1


@pytest.mark.asyncio
async def test_t1_f5_news_worker_integrates_run_job_and_bulk_upsert(
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    # Contract (PROJECT.md F9 & M1↔M2/M3): news_worker uses run_job("news") + source_lock("news")
    from src.workers import news_worker

    company = await seed_company("THYAO", name="Türk Hava Yolları A.O.")
    added = await news_worker._poll_once()
    assert added >= 1

    items = (await e2e_db.execute(select(NewsMention).where(NewsMention.company_id == company.id))).scalars().all()
    assert len(items) == added

    runs = (await e2e_db.execute(select(IngestionRun).where(IngestionRun.job == "news"))).scalars().all()
    assert len(runs) == 1
    assert runs[0].status == "ok"


@pytest.mark.asyncio
async def test_t1_f5_advisory_source_lock_prevents_concurrent_overlap(
    e2e_db: AsyncSession,
) -> None:
    from src.workers.polling_worker import source_lock

    async with source_lock("e2e_lock_test") as first_acquired:
        assert first_acquired is True
        async with source_lock("e2e_lock_test") as second_acquired:
            assert second_acquired is False

    # After release, lock can be acquired again
    async with source_lock("e2e_lock_test") as reacquired:
        assert reacquired is True


# ===========================================================================
# F6 — Quality Checks, /data/status & Admin Trigger (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f6_data_status_reports_domains_jobs_and_table_counts(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    from src.services.ingestion import run_job

    await seed_company("THYAO")
    async with run_job("news") as run:
        run.items_total = 1
        run.items_ok = 1

    r = await client.get("/data/status")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"generated_at", "status", "domains", "polling_state"}
    assert body["status"] in ("ok", "degraded", "down")
    domains = {d["domain"]: d for d in body["domains"]}
    assert set(domains.keys()) == {"universe", "market", "fundamentals", "macro", "quality"}
    # Contract (PROJECT.md F5): companies & financial_ratios report enriched latest timestamps
    uni_tables = {t["table"]: t for t in domains["universe"]["tables"]}
    assert uni_tables["companies"]["row_count"] == 1
    assert uni_tables["companies"]["latest"] is not None
    # Contract (PROJECT.md F5): market domain jobs include all 6 market.* jobs & KNOWN_JOBS includes "news"
    from src.services.quality_service import KNOWN_JOBS

    assert "news" in KNOWN_JOBS


@pytest.mark.asyncio
async def test_t1_f6_admin_quality_run_supports_cross_source_price_tv_vs_isyatirim(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    admin_auth,
    seed_company,
) -> None:
    # Contract (PROJECT.md M1↔M2/M3): quality_service._CHECKS accepts "cross_source.price_tv_vs_isyatirim"
    company = await seed_company("THYAO")
    base = date(2026, 11, 20)
    for i in range(12):
        e2e_db.add(
            PriceBar(
                symbol="THYAO",
                company_id=company.id,
                interval="1d",
                bar_date=base - timedelta(days=i),
                close=Decimal(str(310.0 - i * 0.5)),
                source="tradingview",
                fetched_at=datetime.now(timezone.utc),
            )
        )
    await e2e_db.commit()

    with admin_auth() as headers:
        r = await client.post(
            "/admin/data/quality/run",
            json={"names": ["cross_source.price_tv_vs_isyatirim"]},
            headers=headers,
        )
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["total"] >= 1
    assert body["results"][0]["check_name"] == "cross_source.price_tv_vs_isyatirim"


@pytest.mark.asyncio
async def test_t1_f6_data_quality_latest_distinct_on_and_filters(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
) -> None:
    older = age_dt(24)
    newer = datetime.now(timezone.utc)
    e2e_db.add_all(
        [
            DataQualityCheck(
                check_name="freshness.quotes",
                subject="all",
                status="fail",
                checked_at=older,
            ),
            DataQualityCheck(
                check_name="freshness.quotes",
                subject="all",
                status="pass",
                checked_at=newer,
            ),
            DataQualityCheck(
                check_name="integrity.price_bars",
                subject="THYAO",
                status="warn",
                checked_at=newer,
            ),
        ]
    )
    await e2e_db.commit()

    r_all = await client.get("/data/quality")
    assert r_all.status_code == 200
    rows = r_all.json()
    assert len(rows) == 2
    by_key = {(x["check_name"], x["subject"]): x for x in rows}
    assert by_key[("freshness.quotes", "all")]["status"] == "pass"

    r_warn = await client.get("/data/quality", params={"status": "warn"})
    assert r_warn.status_code == 200
    assert len(r_warn.json()) == 1
    assert r_warn.json()[0]["check_name"] == "integrity.price_bars"


@pytest.mark.asyncio
async def test_t1_f6_data_quality_history_returns_all_runs(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
) -> None:
    e2e_db.add_all(
        [
            DataQualityCheck(check_name="freshness.quotes", subject="all", status="fail", checked_at=age_dt(48)),
            DataQualityCheck(check_name="freshness.quotes", subject="all", status="pass", checked_at=age_dt(1)),
        ]
    )
    await e2e_db.commit()

    r = await client.get("/data/quality/history", params={"check": "freshness.quotes", "days": 7})
    assert r.status_code == 200
    assert len(r.json()) == 2


@pytest.mark.asyncio
async def test_t1_f6_admin_data_refresh_dispatches_domain_worker(
    client: httpx.AsyncClient,
    admin_auth,
) -> None:
    with admin_auth() as headers:
        r = await client.post(
            "/admin/data/refresh",
            json={"domain": "macro", "jobs": ["macro.rates"]},
            headers=headers,
        )
    assert r.status_code == 200
    body = r.json()
    assert body["domain"] == "macro"
    assert "macro.rates" in body["result"]


@pytest.mark.asyncio
async def test_t1_f6_health_and_health_ready_verify_postgres_connection(
    client: httpx.AsyncClient,
) -> None:
    r1 = await client.get("/health")
    assert r1.status_code == 200
    assert r1.json()["database"] == "ok"

    r2 = await client.get("/health/ready")
    assert r2.status_code == 200
    assert r2.json()["status"] == "ok"


# ===========================================================================
# F7 — Retention Housekeeping & Bounded Purge (5 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f7_housekeeping_purges_expired_transient_snapshots_only(
    e2e_db: AsyncSession,
) -> None:
    from src.workers.quality_worker import _housekeeping

    e2e_db.add_all(
        [
            DataSnapshot(
                key="transient:expired",
                kind="test",
                payload={"ok": True},
                fetched_at=age_dt(24 * 60),
                expires_at=age_dt(24 * 30),
            ),
            DataSnapshot(
                key="transient:active",
                kind="test",
                payload={"ok": True},
                fetched_at=datetime.now(timezone.utc),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            ),
            DataSnapshot(
                key="permanent:null_expiry",
                kind="test",
                payload={"ok": True},
                fetched_at=age_dt(24 * 90),
                expires_at=None,
            ),
        ]
    )
    await e2e_db.commit()

    stats = await _housekeeping()
    assert stats["snapshots"] >= 1
    keys = set((await e2e_db.execute(select(DataSnapshot.key))).scalars().all())
    assert "transient:expired" not in keys
    assert "transient:active" in keys
    assert "permanent:null_expiry" in keys


@pytest.mark.asyncio
async def test_t1_f7_housekeeping_preserves_fundamentals_manifests_even_with_old_fetched_at(
    e2e_db: AsyncSession,
) -> None:
    # Contract (PROJECT.md M1↔M2/M3): SnapshotRepository.purge_expired MUST preserve fundamentals.statements:*
    from src.db.repositories.platform import SnapshotRepository

    e2e_db.add(
        DataSnapshot(
            key="fundamentals.statements:THYAO",
            kind="fundamentals_manifest",
            payload={"version": 1, "ticker": "THYAO"},
            fetched_at=age_dt(24 * 120),
            expires_at=age_dt(24 * 100),  # even if legacy row had non-null expires_at
        )
    )
    await e2e_db.commit()

    deleted = await SnapshotRepository(e2e_db).purge_expired(before=datetime.now(timezone.utc))
    await e2e_db.commit()
    assert deleted == 0
    row = await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO")
    assert row is not None


@pytest.mark.asyncio
async def test_t1_f7_housekeeping_purges_old_quality_checks_and_ingestion_runs(
    e2e_db: AsyncSession,
) -> None:
    from src.workers.quality_worker import _housekeeping

    e2e_db.add_all(
        [
            DataQualityCheck(check_name="freshness.quotes", subject="all", status="pass", checked_at=age_dt(24 * 120)),
            DataQualityCheck(check_name="freshness.quotes", subject="all", status="pass", checked_at=age_dt(1)),
            IngestionRun(job="macro.rates", status="ok", started_at=age_dt(24 * 60)),
            IngestionRun(job="macro.rates", status="ok", started_at=age_dt(1)),
        ]
    )
    await e2e_db.commit()

    stats = await _housekeeping()
    assert stats["quality_checks"] >= 1
    assert stats["ingestion_runs"] >= 1
    assert (await e2e_db.execute(select(func.count()).select_from(DataQualityCheck))).scalar() == 1
    assert (await e2e_db.execute(select(func.count()).select_from(IngestionRun))).scalar() == 1


@pytest.mark.asyncio
async def test_t1_f7_housekeeping_purges_old_news_items_and_expired_idempotency_receipts(
    e2e_db: AsyncSession,
    seed_company,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Contract (PROJECT.md F3): bounded retention purge for news and idempotency_receipts.
    # News is kept by default (QUALITY_NEWS_RETENTION_DAYS=0); the purge is opt-in.
    from src.core.config import settings
    from src.workers.quality_worker import _housekeeping

    monkeypatch.setattr(settings, "quality_news_retention_days", 90)

    await seed_company("THYAO")
    e2e_db.add_all(
        [
            NewsArticle(
                title="Eski haber",
                url="https://news.example.com/old-1",
                url_hash=url_hash("https://news.example.com/old-1"),
                published_at=age_dt(24 * 120),
                created_at=age_dt(24 * 120),
            ),
            NewsArticle(
                title="Yeni haber",
                url="https://news.example.com/new-1",
                url_hash=url_hash("https://news.example.com/new-1"),
                published_at=age_dt(2),
                created_at=age_dt(2),
            ),
            IdempotencyReceipt(
                scope="test",
                request_id="old-key-1234",
                payload_hash="abc",
                response_body={"ok": True},
                expires_at=age_dt(24 * 45),
            ),
            IdempotencyReceipt(
                scope="test",
                request_id="fresh-key-1234",
                payload_hash="def",
                response_body={"ok": True},
                expires_at=datetime.now(timezone.utc) + timedelta(days=1),
            ),
        ]
    )
    await e2e_db.commit()

    await _housekeeping()
    urls = set((await e2e_db.execute(select(NewsArticle.url))).scalars().all())
    assert "https://news.example.com/old-1" not in urls
    assert "https://news.example.com/new-1" in urls

    receipt_ids = set((await e2e_db.execute(select(IdempotencyReceipt.request_id))).scalars().all())
    assert "old-key-1234" not in receipt_ids
    assert "fresh-key-1234" in receipt_ids


@pytest.mark.asyncio
async def test_t1_f7_housekeeping_purges_old_events_and_audit_log(
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Contract (PROJECT.md F3): bounded retention purge for raw_events, normalized_events, audit_log
    from src.core.config import settings

    # Event purge is opt-in (default 0 keeps the KAP archive); exercise the opt-in path.
    monkeypatch.setattr(settings, "quality_events_retention_days", 365)
    from src.core.enums import EventCategory, EventType, Severity
    from src.workers.quality_worker import _housekeeping

    company = await seed_company("THYAO")
    sources = await seed_sources()
    old_dt = age_dt(24 * (settings.quality_events_retention_days + 30))
    recent_dt = age_dt(2)

    raw_old = RawEvent(
        id=uuid.uuid4(),
        source_id=sources["kap"].id,
        company_id=company.id,
        title="Old raw",
        published_at=old_dt,
        fetched_at=old_dt,
        created_at=old_dt,
        content_hash="old_hash_1",
    )
    raw_new = RawEvent(
        id=uuid.uuid4(),
        source_id=sources["kap"].id,
        company_id=company.id,
        title="New raw",
        published_at=recent_dt,
        fetched_at=recent_dt,
        created_at=recent_dt,
        content_hash="new_hash_1",
    )
    e2e_db.add_all([raw_old, raw_new])
    await e2e_db.flush()
    e2e_db.add_all(
        [
            NormalizedEvent(
                raw_event_id=raw_old.id,
                company_id=company.id,
                event_type=EventType.KAP_DISCLOSURE,
                title="Old norm",
                published_at=old_dt,
                created_at=old_dt,
                source_code="kap",
                severity=Severity.INFO,
                category=EventCategory.OTHER,
                dedup_key="old_dedup_1",
            ),
            NormalizedEvent(
                raw_event_id=raw_new.id,
                company_id=company.id,
                event_type=EventType.KAP_DISCLOSURE,
                title="New norm",
                published_at=recent_dt,
                created_at=recent_dt,
                source_code="kap",
                severity=Severity.INFO,
                category=EventCategory.OTHER,
                dedup_key="new_dedup_1",
            ),
            AuditLog(action="old.action", created_at=old_dt),
            AuditLog(action="new.action", created_at=recent_dt),
        ]
    )
    await e2e_db.commit()

    await _housekeeping()
    assert (await e2e_db.execute(select(func.count()).select_from(NormalizedEvent))).scalar() == 1
    assert (await e2e_db.execute(select(func.count()).select_from(RawEvent))).scalar() == 1
    assert (await e2e_db.execute(select(func.count()).select_from(AuditLog))).scalar() == 1
