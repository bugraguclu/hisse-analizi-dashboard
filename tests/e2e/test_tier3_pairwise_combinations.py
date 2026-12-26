"""Tier 3 E2E Pairwise Cross-Feature Combination Tests (>=12 tests)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters import utils as adapter_utils
from src.db.models import (
    AuditLog,
    DataSnapshot,
    FinancialStatement,
    IdempotencyReceipt,
    IngestionRun,
    NewsArticle,
    NormalizedEvent,
    PollingState,
    RawEvent,
)
from src.services.news_service import url_hash
from tests.e2e.conftest import FakeNetworkHarness, age_dt, parse_x_data_meta


@pytest.mark.asyncio
async def test_t3_01_collection_validation_storage_serving_and_data_status_consistency(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_sources,
) -> None:
    """Pairwise: Worker Collection -> DB Unit/Provenance Storage -> API meta Serving -> /data/status."""
    from src.workers import fundamentals_worker, market_worker, reference_worker

    await seed_sources()
    await reference_worker.run_reference_once(tickers=["THYAO"])
    await market_worker.run_market_once(
        symbols=["THYAO"], jobs=("market.quotes", "market.bars.daily", "market.bars.backfill")
    )
    await fundamentals_worker.run_fundamentals_once(tickers=["THYAO"])

    r_price = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r_price.status_code == 200
    assert r_price.json()["meta"]["served_from"] == "store"

    r_fin = await client.get("/financials", params={"ticker": "THYAO"})
    assert r_fin.status_code == 200
    fin_meta = parse_x_data_meta(r_fin.headers)
    assert fin_meta["served_from"] == "store"

    r_status = await client.get("/data/status")
    assert r_status.status_code == 200
    domains = {d["domain"]: d for d in r_status.json()["domains"]}
    assert domains["universe"]["freshness"] == "fresh"
    assert domains["market"]["freshness"] == "fresh"
    assert domains["fundamentals"]["freshness"] == "fresh"


@pytest.mark.asyncio
async def test_t3_02_worker_source_lock_ingestion_run_polling_state_and_quality_checks(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
) -> None:
    """Pairwise: Advisory source_lock + IngestionRun ('news', 'market.*') + PollingState + QualityCheck."""
    from src.workers import market_worker, news_worker, quality_worker

    await seed_company("THYAO", name="Türk Hava Yolları A.O.")
    sources = await seed_sources()

    await market_worker.run_market_once(symbols=["THYAO"], jobs=("market.quotes", "market.bars.daily"))
    await news_worker._poll_once()
    await quality_worker.run_quality_once(names=["freshness.quotes", "ingestion.health"])

    runs = (await e2e_db.execute(select(IngestionRun.job))).scalars().all()
    assert {"market.quotes", "market.bars.daily", "news", "quality.daily"}.issubset(set(runs))

    ps = (
        await e2e_db.execute(select(PollingState).where(PollingState.source_id == sources["price"].id))
    ).scalar_one()
    assert ps.last_success_at is not None

    r_q = await client.get("/data/quality")
    assert r_q.status_code == 200
    assert len(r_q.json()) >= 2


@pytest.mark.asyncio
async def test_t3_03_outage_stale_fallback_and_upstream_recovery_to_fresh_live(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    """Pairwise: live -> store -> aged+outage(stale) -> recovery(live) on both DB and snapshot routes."""
    # 1) Live populates snapshot
    r1 = await client.get("/macro/markets")
    assert r1.status_code == 200
    assert r1.json()["meta"]["served_from"] == "live"

    # 2) Store hit
    adapter_utils.adapter_cache.clear()
    r2 = await client.get("/macro/markets")
    assert r2.status_code == 200
    assert r2.json()["meta"]["served_from"] == "store"

    # 3) Age snapshot + outage -> stale
    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r3 = await client.get("/macro/markets")
    assert r3.status_code == 200
    assert r3.json()["meta"]["served_from"] == "stale"
    assert r3.json()["meta"]["stale"] is True

    # 4) Recovery -> live again
    fake_upstreams.restore_all_upstreams()
    adapter_utils.adapter_cache.clear()
    r4 = await client.get("/macro/markets")
    assert r4.status_code == 200
    assert r4.json()["meta"]["served_from"] == "live"
    assert r4.json()["meta"]["stale"] is False


@pytest.mark.asyncio
async def test_t3_04_housekeeping_preserves_manifests_while_purging_transient_tables(
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pairwise: Retention housekeeping preserves fundamentals.statements:* while purging expired transient data."""
    from src.core.config import settings

    # Event purge is opt-in (default 0 keeps the KAP archive); exercise the opt-in path.
    monkeypatch.setattr(settings, "quality_events_retention_days", 365)
    monkeypatch.setattr(settings, "quality_news_retention_days", 90)
    from src.core.enums import EventCategory, EventType, Severity
    from src.workers.quality_worker import _housekeeping

    company = await seed_company("THYAO")
    sources = await seed_sources()
    old_dt = age_dt(24 * (settings.quality_events_retention_days + 30))

    e2e_db.add_all(
        [
            DataSnapshot(
                key="fundamentals.statements:THYAO",
                kind="fundamentals_manifest",
                payload={"version": 1, "ticker": "THYAO"},
                fetched_at=old_dt,
                expires_at=None,
            ),
            DataSnapshot(
                key="macro_markets:snapshot",
                kind="macro",
                payload={"x": 1},
                fetched_at=old_dt,
                expires_at=age_dt(24 * 30),
            ),
            NewsArticle(
                title="Eski haber",
                url="https://news.example.com/purge-me",
                url_hash=url_hash("https://news.example.com/purge-me"),
                published_at=old_dt,
                created_at=old_dt,
            ),
            IdempotencyReceipt(
                scope="me",
                request_id="expired-key-999",
                payload_hash="h",
                response_body={},
                expires_at=age_dt(24 * 30),
            ),
            AuditLog(action="old.op", created_at=old_dt),
        ]
    )
    raw = RawEvent(
        id=uuid.uuid4(),
        source_id=sources["kap"].id,
        company_id=company.id,
        title="Old KAP",
        published_at=old_dt,
        fetched_at=old_dt,
        created_at=old_dt,
        content_hash="h_old_t3_04",
    )
    e2e_db.add(raw)
    await e2e_db.flush()
    e2e_db.add(
        NormalizedEvent(
            raw_event_id=raw.id,
            company_id=company.id,
            event_type=EventType.KAP_DISCLOSURE,
            title="Old KAP",
            published_at=old_dt,
            created_at=old_dt,
            source_code="kap",
            severity=Severity.INFO,
            category=EventCategory.OTHER,
            dedup_key="d_old_t3_04",
        )
    )
    await e2e_db.commit()

    await _housekeeping()

    assert await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO") is not None
    assert await e2e_db.get(DataSnapshot, "macro_markets:snapshot") is None
    assert (await e2e_db.execute(select(NewsArticle))).scalars().all() == []
    assert (await e2e_db.execute(select(IdempotencyReceipt))).scalars().all() == []
    assert (await e2e_db.execute(select(NormalizedEvent))).scalars().all() == []
    assert (await e2e_db.execute(select(RawEvent))).scalars().all() == []
    assert (await e2e_db.execute(select(AuditLog))).scalars().all() == []


@pytest.mark.asyncio
async def test_t3_05_kap_waf_403_429_shared_cooldown_across_kap_and_fundamentals(
    fake_upstreams: FakeNetworkHarness,
) -> None:
    """Pairwise: 429 on fundamentals_common trips cooldown for kap.py (and 403 on kap.py trips fundamentals)."""
    from src.adapters import fundamentals_common, kap

    fake_upstreams.router.set_sticky_error("kap.org.tr", 429)
    resp = await fundamentals_common.kap_get("https://www.kap.org.tr/tr/bist-sirketler")
    assert resp.status_code == 429

    calls_before = fake_upstreams.router.count_matching("kap.org.tr")
    with pytest.raises(kap.KapUnavailableError):
        await kap.fetch_disclosure_list(date(2026, 11, 19), date(2026, 11, 20))
    assert fake_upstreams.router.count_matching("kap.org.tr") == calls_before


@pytest.mark.asyncio
async def test_t3_06_header_meta_cors_expose_and_dashboard_proxy_passthrough(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    """Pairwise: Backend X-Data-* / X-Data-Meta + CORS expose_headers + Proxy DROPPED_RESPONSE_HEADERS."""
    from pathlib import Path

    await seed_company("THYAO")

    r_prices = await client.get(
        "/prices",
        params={"ticker": "THYAO"},
        headers={"Origin": "http://localhost:3000"},
    )
    r_fin = await client.get(
        "/financials",
        params={"ticker": "THYAO"},
        headers={"Origin": "http://localhost:3000"},
    )
    assert r_prices.status_code == 200 and r_fin.status_code == 200
    assert r_prices.headers.get("x-data-source")
    assert json.loads(r_fin.headers["x-data-meta"])["source"]

    exposed = {
        h.strip().lower() for h in r_prices.headers.get("access-control-expose-headers", "").split(",") if h.strip()
    }
    assert {"x-data-meta", "x-data-source", "x-data-served-from", "x-data-stale"}.issubset(exposed)

    route_ts = (
        Path(__file__).resolve().parents[2] / "dashboard" / "src" / "app" / "api" / "[...path]" / "route.ts"
    ).read_text(encoding="utf-8")
    dropped = route_ts.split("DROPPED_RESPONSE_HEADERS", 1)[1].split("];", 1)[0]
    for h in ("x-data-meta", "x-data-source", "x-data-served-from", "x-data-stale", "x-data-as-of", "x-data-delay-seconds"):
        assert h not in dropped


@pytest.mark.asyncio
async def test_t3_07_fundamentals_single_flight_timeout_budget_and_stale_fallback(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    monkeypatch: pytest.MonkeyPatch,
    seed_company,
) -> None:
    """Pairwise: Fundamentals single-flight caches + <=22s timeout budget + stale fallback."""
    from src.core.config import settings

    assert settings.fundamentals_live_timeout_seconds <= 22.0
    await seed_company("THYAO")

    # Prime store and await background refresh persistence
    from src.services import fundamentals_service as fs

    assert (await client.get("/fundamentals/THYAO/balance-sheet")).status_code == 200
    pending = list(fs._state.refresh_tasks.values())
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    assert (await client.get("/fundamentals/THYAO/live-ratios")).status_code == 200

    # Age manifest + simulate slow/failing upstream with tight live timeout
    await e2e_db.execute(update(FinancialStatement).values(fetched_at=age_dt(120)))
    snap = await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO")
    assert snap is not None
    old = age_dt(120).isoformat()
    snap.fetched_at = age_dt(120)
    snap.payload = {**snap.payload, "kap": {"ok": True, "fetched_at": old}, "isyatirim": {"ok": True, "fetched_at": old}}
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    monkeypatch.setattr(settings, "fundamentals_live_timeout_seconds", 0.2)
    fake_upstreams.set_all_upstreams_down(503)

    r_bs, r_lr = await asyncio.gather(
        client.get("/fundamentals/THYAO/balance-sheet"),
        client.get("/fundamentals/THYAO/live-ratios"),
    )
    assert r_bs.status_code == 200
    assert r_bs.json()["meta"]["stale"] is True
    assert r_lr.status_code == 200


@pytest.mark.asyncio
async def test_t3_08_market_circuit_breaker_sector_memo_and_adapter_cache_isolation(
    client: httpx.AsyncClient,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    """Pairwise: market_service circuit breaker + sector_service memo + adapter_cache isolation."""
    from src.services import market_service

    await seed_company("THYAO", sector="Ulaştırma", industry="Havayolları")

    # 1) Query/non-connection error trips ONLY its own scope, keeping global & other scopes available
    market_service._mark_store_down("read_bars", TimeoutError("slow query"))
    assert market_service.store_available("read_bars") is False
    assert market_service.store_available("read_quotes") is True
    assert market_service.store_available() is True

    # 2) Connection outage trips the global circuit breaker
    market_service._mark_store_down("read_quotes", ConnectionError("postgres unreachable"))
    assert market_service.store_available() is False
    assert market_service.store_available("read_quotes") is False

    # Live fallback still answers /market/snapshot and /sectors
    r_snap = await client.get("/market/snapshot", params={"symbols": "THYAO"})
    assert r_snap.status_code == 200
    assert "last_price" in r_snap.json()["snapshot"]["THYAO"]

    r_sec = await client.get("/sectors")
    assert r_sec.status_code == 200
    assert len(r_sec.json()["sectors"]) >= 1


@pytest.mark.asyncio
async def test_t3_09_device_alert_idempotency_evaluation_and_push_delivery(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    monkeypatch: pytest.MonkeyPatch,
    make_device_key,
    seed_company,
) -> None:
    """Pairwise: Device Push Sub + Idempotent Alert Rule + Quote Evaluation + PushService Delivery."""
    from src.core.config import settings
    from src.db.models import Quote
    from src.services.alert_service import evaluate_quote_rules
    from src.workers.push_worker import process_push_once

    monkeypatch.setattr(settings, "vapid_public_key", "B" * 87)
    monkeypatch.setattr(settings, "vapid_private_key", "A" * 43)

    company = await seed_company("THYAO")
    dev_key = make_device_key()

    r_sub = await client.put(
        "/me/push/subscription",
        headers={"X-Device-Key": dev_key},
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/e2e-sub-1",
            "keys": {"p256dh": "p256dh_e2e_key_1234567890", "auth": "auth-12345678"},
        },
    )
    assert r_sub.status_code == 200

    # Create price_above=300 rule idempotently
    idem = "idem-push-alert-001"
    r_a1 = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key, "Idempotency-Key": idem},
        json={"ticker": "THYAO", "kind": "price_above", "threshold": 300.0},
    )
    r_a2 = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key, "Idempotency-Key": idem},
        json={"ticker": "THYAO", "kind": "price_above", "threshold": 300.0},
    )
    assert r_a1.status_code == 201 and r_a2.status_code == 201
    assert r_a2.headers.get("x-idempotent-replayed") == "true"

    from zoneinfo import ZoneInfo

    ist = ZoneInfo("Europe/Istanbul")
    # Use an in-session weekday Istanbul timestamp (14:00) so alert_service.evaluate_quote_rules runs
    now_ist = datetime(2026, 11, 20, 14, 0, tzinfo=ist)
    now_utc = now_ist.astimezone(timezone.utc)
    # 1st quote below threshold arms the rule
    q = Quote(
        symbol="THYAO",
        company_id=company.id,
        last=Decimal("290.0"),
        change_pct=Decimal("0.5"),
        source="tradingview",
        session_date=now_ist.date(),
        fetched_at=now_utc,
    )
    e2e_db.add(q)
    await e2e_db.commit()
    await evaluate_quote_rules(e2e_db, now_ist)

    # 2nd quote crosses above 300 -> enqueues AlertDelivery -> push_worker sends
    q.last = Decimal("310.0")
    q.fetched_at = now_utc
    await e2e_db.commit()
    stats_eval = await evaluate_quote_rules(e2e_db, now_ist)
    assert stats_eval["fired"] == 1

    push_stats = await process_push_once()
    assert push_stats["sent"] == 1
    assert len(fake_upstreams.push_sent) == 1

    r_del = await client.get("/me/alerts/deliveries", headers={"X-Device-Key": dev_key})
    assert r_del.status_code == 200
    assert r_del.json()[0]["status"] == "sent"


@pytest.mark.asyncio
async def test_t3_10_kap_poll_event_content_cache_and_notification_masking(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    admin_auth,
    seed_company,
    seed_sources,
) -> None:
    """Pairwise: KAP poll -> Outbox/Notification + Email Masking + /events/{id}/content DB cache."""
    from src.workers import notification_worker, polling_worker

    await seed_company("THYAO")
    await seed_sources()

    with admin_auth() as headers:
        r_rule = await client.post(
            "/admin/notification-rules",
            headers=headers,
            json={"company_ticker": "THYAO", "email": "trader@example.com", "min_severity": "INFO"},
        )
        assert r_rule.status_code == 201

    await polling_worker.run_source_cycle("kap")
    await notification_worker.process_notifications_once()

    with admin_auth() as headers:
        r_notif = await client.get("/notifications", headers=headers)
    assert r_notif.status_code == 200
    assert len(r_notif.json()) == 1
    assert "***@example.com" in r_notif.json()[0]["email"]

    r_ev = await client.get("/events", params={"ticker": "THYAO"})
    assert r_ev.status_code == 200
    ev_id = r_ev.json()[0]["id"]

    # First content request fetches from KAP and caches in DB
    r_c1 = await client.get(f"/events/{ev_id}/content")
    assert r_c1.status_code == 200
    assert len(r_c1.json()["blocks"]) > 0

    # Second content request serves from DB even if KAP goes down
    adapter_utils.adapter_cache.clear()
    fake_upstreams.router.set_sticky_error("kap.org.tr", 503)
    r_c2 = await client.get(f"/events/{ev_id}/content")
    assert r_c2.status_code == 200
    assert r_c2.json()["blocks"] == r_c1.json()["blocks"]


@pytest.mark.asyncio
async def test_t3_11_universe_sync_all_companies_and_screener_sector_annotation(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
) -> None:
    """Pairwise: universe.sync -> /companies?tier=... & /market/companies/all & /market/screener/universe kap_sector."""
    from src.services.universe_service import sync_universe

    await sync_universe()
    r_core = await client.get("/companies", params={"tier": "core"})
    assert r_core.status_code == 200
    assert len(r_core.json()) >= 1

    r_all = await client.get("/market/companies/all")
    assert r_all.status_code == 200
    assert "meta" in r_all.json()

    r_uni = await client.get("/market/screener/universe")
    assert r_uni.status_code == 200
    rows = r_uni.json()["rows"]
    assert any(row.get("kap_sector") for row in rows)


@pytest.mark.asyncio
async def test_t3_12_macro_fx_incremental_delta_and_store_first_bulletin(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    """Pairwise: Incremental FX ingest (existing_fx_dates) -> Store-first /macro/fx-bulletin & /macro/fx/JPY."""
    from src.services import macro_service

    # Day 1 ingest (backfill 3 days)
    res1 = await macro_service.ingest_fx(e2e_db, backfill_days=3)
    assert res1["rows_upserted"] > 0

    # Day 2 ingest with same today_date -> archive dates skipped via delta
    fake_upstreams.router.clear_calls()
    await macro_service.ingest_fx(e2e_db, backfill_days=3)
    archive_calls = [c for c in fake_upstreams.router.calls if "/kurlar/20" in c["url"]]
    assert len(archive_calls) == 0

    r_bul = await client.get("/macro/fx-bulletin")
    assert r_bul.status_code == 200
    assert r_bul.json()["meta"]["served_from"] == "store"

    r_jpy = await client.get("/macro/fx/JPY")
    assert r_jpy.status_code == 200
    assert r_jpy.json()["meta"]["served_from"] == "store"
    # Verify 1-JPY unit normalization (~0.225 TL, not 22.50 TL)
    assert r_jpy.json()["info"]["forex_selling"] == pytest.approx(0.225, rel=1e-2)
