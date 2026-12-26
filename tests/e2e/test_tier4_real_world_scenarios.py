"""Tier 4 E2E Real-World Application Scenarios (6 comprehensive multi-step workloads)."""

from __future__ import annotations

import json
import subprocess
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters import utils as adapter_utils
from src.db.models import (
    AuditLog,
    DataSnapshot,
    IdempotencyReceipt,
    NewsArticle,
    NormalizedEvent,
    Quote,
    RawEvent,
)
from src.services.news_service import url_hash
from tests.e2e.conftest import FakeNetworkHarness, age_dt, find_node_binary, parse_x_data_meta

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_SRC = REPO_ROOT / "dashboard" / "src"


@pytest.mark.asyncio
async def test_t4_scenario_1_bist_stock_inspection_lifecycle(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_sources,
) -> None:
    """Scenario 1: Universe sync -> bars/quotes -> financials/ratios -> quality -> full stock page APIs."""
    from src.workers import fundamentals_worker, market_worker, quality_worker, reference_worker

    await seed_sources()
    # Step 1: Sync universe & core company reference
    ref_res = await reference_worker.run_reference_once(tickers=["THYAO", "GARAN", "BIMAS"])
    assert sum(ref_res["counts"]["companies"].values()) >= 3

    # Step 2: Populate quotes, daily bars, and full history backfill
    mkt_res = await market_worker.run_market_once(
        symbols=["THYAO", "GARAN", "BIMAS"],
        jobs=("market.quotes", "market.bars.daily", "market.bars.backfill"),
    )
    assert "error" not in mkt_res["market.bars.daily"]
    assert mkt_res["market.bars.daily"]["items_total"] >= 3
    assert sum(mkt_res["market.bars.daily"]["bars"].values()) >= 3

    # Step 3: Populate fundamentals statements, facts & ratios
    fund_res = await fundamentals_worker.run_fundamentals_once(tickers=["THYAO", "GARAN", "BIMAS"])
    assert fund_res["fundamentals.statements"]["status"] in ("ok", "partial")
    assert fund_res["fundamentals.ratios"]["status"] in ("ok", "partial")

    # Step 4: Run quality audit
    q_res = await quality_worker.run_quality_once(
        names=["freshness.quotes", "freshness.price_bars", "freshness.financial_statements", "cross_source.price_tv_vs_isyatirim"]
    )
    assert q_res["summary"]["total"] >= 4

    # Step 5: Inspect full stock page via real ASGI endpoints
    assert (await client.get("/companies/THYAO")).status_code == 200

    r_prices = await client.get("/prices", params={"ticker": "THYAO"})
    assert r_prices.status_code == 200 and len(r_prices.json()) > 0
    assert r_prices.headers.get("x-data-served-from") == "store"

    r_latest = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r_latest.status_code == 200 and r_latest.json()["meta"]["served_from"] == "store"

    r_fin = await client.get("/financials", params={"ticker": "THYAO"})
    assert r_fin.status_code == 200 and len(r_fin.json()) > 0
    assert parse_x_data_meta(r_fin.headers)["served_from"] == "store"

    r_ratios = await client.get("/financials/ratios", params={"ticker": "THYAO"})
    assert r_ratios.status_code == 200 and len(r_ratios.json()) > 0
    assert parse_x_data_meta(r_ratios.headers)["served_from"] == "store"

    for path in (
        "/fundamentals/THYAO/balance-sheet",
        "/fundamentals/THYAO/income-statement",
        "/fundamentals/THYAO/cashflow",
        "/fundamentals/THYAO/live-ratios",
        "/fundamentals/THYAO/sector",
        "/fundamentals/THYAO/peers",
        "/technical/THYAO/rsi",
    ):
        resp = await client.get(path)
        assert resp.status_code == 200, f"{path} failed with {resp.status_code}"
        assert "meta" in resp.json(), f"{path} missing meta"

    r_status = await client.get("/data/status")
    assert r_status.status_code == 200
    assert len(await (await client.get("/data/quality")).aread()) > 0


@pytest.mark.asyncio
async def test_t4_scenario_2_macro_outage_resilience_and_recovery(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    """Scenario 2: Macro worker ingest -> store serve -> total upstream outage -> stale serve -> live recovery."""
    from src.db.models import FxBulletin, MacroObservation
    from src.workers import macro_worker

    await macro_worker.run_macro_once(jobs=("macro.rates", "macro.inflation", "macro.fx"))

    # Warm snapshot-backed macro endpoints too
    for path in ("/macro/markets", "/macro/calendar", "/macro/tcmb-calendar", "/macro/indicators"):
        r = await client.get(path)
        assert r.status_code == 200
        assert "meta" in r.json()

    # Age DB rows & snapshots + simulate complete upstream outage
    await e2e_db.execute(update(MacroObservation).values(fetched_at=age_dt(48)))
    await e2e_db.execute(update(FxBulletin).values(fetched_at=age_dt(48)))
    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    # All macro views degrade gracefully to HTTP 200 with stale=True
    for path in (
        "/macro/tcmb",
        "/macro/policy-rate",
        "/macro/inflation",
        "/macro/fx/USD",
        "/macro/fx-bulletin",
        "/macro/markets",
        "/macro/calendar",
    ):
        r = await client.get(path)
        assert r.status_code == 200, f"Macro route {path} failed during outage: {r.status_code}"
        assert r.json()["meta"]["stale"] is True, f"Macro route {path} should report stale=True"

    # Upstream recovers -> subsequent reads refresh to live
    fake_upstreams.restore_all_upstreams()
    adapter_utils.adapter_cache.clear()
    r_rec = await client.get("/macro/markets")
    assert r_rec.status_code == 200
    assert r_rec.json()["meta"]["served_from"] == "live"
    assert r_rec.json()["meta"]["stale"] is False


@pytest.mark.asyncio
async def test_t4_scenario_3_kap_news_alerts_idempotency_and_push_pipeline(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    monkeypatch: pytest.MonkeyPatch,
    admin_auth,
    make_device_key,
    seed_company,
    seed_sources,
) -> None:
    """Scenario 3: KAP poll + News RSS + Idempotent rules + Optimistic update + Outbox/Email + WebPush."""
    from src.core.config import settings
    from src.services.alert_service import evaluate_quote_rules
    from src.workers import news_worker, notification_worker, polling_worker, push_worker

    monkeypatch.setattr(settings, "vapid_public_key", "B" * 87)
    monkeypatch.setattr(settings, "vapid_private_key", "A" * 43)

    company = await seed_company("THYAO", name="Türk Hava Yolları A.O.")
    await seed_sources()

    # 1) Admin creates email notification rule idempotently
    with admin_auth() as headers:
        admin_idem = "admin-rule-idem-1001"
        r_admin1 = await client.post(
            "/admin/notification-rules",
            headers={**headers, "Idempotency-Key": admin_idem},
            json={"company_ticker": "THYAO", "email": "desk@example.com", "min_severity": "INFO"},
        )
        r_admin2 = await client.post(
            "/admin/notification-rules",
            headers={**headers, "Idempotency-Key": admin_idem},
            json={"company_ticker": "THYAO", "email": "desk@example.com", "min_severity": "INFO"},
        )
        assert r_admin1.status_code == 201 and r_admin2.status_code == 201
        assert r_admin2.headers.get("x-idempotent-replayed") == "true"

    # 2) Device registers push subscription + KAP/price alert rules + updates version
    dev_key = make_device_key()
    r_sub = await client.put(
        "/me/push/subscription",
        headers={"X-Device-Key": dev_key},
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/scen3-device",
            "keys": {"p256dh": "p256dh_scen3_key_1234567890", "auth": "auth-scen3-1234"},
        },
    )
    assert r_sub.status_code == 200

    r_alert = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key, "Idempotency-Key": "dev-alert-idem-1001"},
        json={"ticker": "THYAO", "kind": "price_above", "threshold": 300.0},
    )
    assert r_alert.status_code == 201
    rule_id = r_alert.json()["id"]

    r_upd = await client.put(
        f"/me/alerts/{rule_id}",
        headers={"X-Device-Key": dev_key},
        json={"ticker": "THYAO", "kind": "price_above", "threshold": 305.0, "version": 1},
    )
    assert r_upd.status_code == 200 and r_upd.json()["version"] == 2

    # 3) Run KAP poll + News poll + Notification outbox + Price crossing push
    await polling_worker.run_source_cycle("kap")
    await news_worker._poll_once()
    await notification_worker.process_notifications_once()

    from zoneinfo import ZoneInfo

    ist = ZoneInfo("Europe/Istanbul")
    now_ist = datetime(2026, 11, 20, 14, 0, tzinfo=ist)
    now_utc = now_ist.astimezone(timezone.utc)
    q = Quote(
        symbol="THYAO",
        company_id=company.id,
        last=Decimal("295.0"),
        change_pct=Decimal("0.4"),
        source="tradingview",
        session_date=now_ist.date(),
        fetched_at=now_utc,
    )
    e2e_db.add(q)
    await e2e_db.commit()
    await evaluate_quote_rules(e2e_db, now_ist)
    q.last = Decimal("312.0")
    q.fetched_at = now_utc
    await e2e_db.commit()
    await evaluate_quote_rules(e2e_db, now_ist)
    await push_worker.process_push_once()

    # 4) Verify user-visible API surfaces
    r_events = await client.get("/events", params={"ticker": "THYAO"})
    assert r_events.status_code == 200 and len(r_events.json()) >= 1
    ev_id = r_events.json()[0]["id"]
    r_content = await client.get(f"/events/{ev_id}/content")
    assert r_content.status_code == 200 and len(r_content.json()["blocks"]) > 0

    r_news = await client.get("/news/THYAO")
    assert r_news.status_code == 200 and r_news.json()["count"] >= 1

    with admin_auth() as headers:
        r_notif = await client.get("/notifications", headers=headers)
        assert r_notif.status_code == 200 and "***@example.com" in r_notif.json()[0]["email"]

    r_del = await client.get("/me/alerts/deliveries", headers={"X-Device-Key": dev_key})
    assert r_del.status_code == 200 and r_del.json()[0]["status"] == "sent"
    assert len(fake_upstreams.push_sent) == 1


@pytest.mark.asyncio
async def test_t4_scenario_4_screener_scanner_search_and_sector_stale_recovery(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    """Scenario 4: TickerPicker (allCompanies + search) & Discovery (screener, scanner, sectors) stale recovery."""
    await seed_company("THYAO", tracking_tier="core", sector="Ulaştırma", industry="Havayolları")
    await seed_company("TST01", tracking_tier="universe", sector="Teknoloji", industry="Yazılım")

    # Populate discovery snapshots while upstreams are healthy
    r_all = await client.get("/market/companies/all")
    r_search = await client.get("/market/search", params={"q": "THY"})
    r_uni = await client.get("/market/screener/universe")
    r_scan = await client.get("/market/scanner", params={"condition": "rsi_oversold"})
    r_sec = await client.get("/sectors")

    for r in (r_all, r_search, r_uni, r_scan, r_sec):
        assert r.status_code == 200
        assert "meta" in r.json()

    # Simulate provider outage after snapshots age
    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    for path in (
        "/market/companies/all",
        "/market/search?q=THY",
        "/market/screener/universe",
        "/market/scanner?condition=rsi_oversold",
    ):
        r_stale = await client.get(path)
        assert r_stale.status_code == 200
        assert r_stale.json()["meta"]["stale"] is True


@pytest.mark.asyncio
async def test_t4_scenario_5_cold_start_quality_audit_housekeeping_and_manifest_preservation(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    admin_auth,
    seed_company,
    seed_sources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scenario 5: Cold-start /data/status -> populate -> quality audit -> housekeeping retains manifests."""
    from src.core.config import settings

    # Event purge is opt-in (default 0 keeps the KAP archive); exercise the opt-in path.
    monkeypatch.setattr(settings, "quality_events_retention_days", 365)
    monkeypatch.setattr(settings, "quality_news_retention_days", 90)
    from src.core.enums import EventCategory, EventType, Severity
    from src.workers import fundamentals_worker, market_worker, quality_worker

    # 1) Cold-start check
    r_cold = await client.get("/data/status")
    assert r_cold.status_code == 200
    assert r_cold.json()["status"] == "down"
    assert all(d["freshness"] == "empty" for d in r_cold.json()["domains"])

    # 2) Populate domain data + aged transient records
    company = await seed_company("THYAO")
    sources = await seed_sources()
    await market_worker.run_market_once(symbols=["THYAO"], jobs=("market.quotes", "market.bars.daily"))
    await fundamentals_worker.run_fundamentals_once(tickers=["THYAO"])

    old_dt = age_dt(24 * (settings.quality_events_retention_days + 30))
    e2e_db.add_all(
        [
            DataSnapshot(
                key="transient:stale_purge",
                kind="test",
                payload={"p": 1},
                fetched_at=old_dt,
                expires_at=age_dt(24 * 30),
            ),
            NewsArticle(
                title="Old news",
                url="https://news.example.com/scen5-old",
                url_hash=url_hash("https://news.example.com/scen5-old"),
                published_at=old_dt,
                created_at=old_dt,
            ),
            IdempotencyReceipt(
                scope="scen5",
                request_id="old-receipt-1",
                payload_hash="h",
                response_body={},
                expires_at=age_dt(24 * 30),
            ),
            AuditLog(action="scen5.old", created_at=old_dt),
        ]
    )
    raw = RawEvent(
        id=uuid.uuid4(),
        source_id=sources["kap"].id,
        company_id=company.id,
        title="Old raw",
        published_at=old_dt,
        fetched_at=old_dt,
        created_at=old_dt,
        content_hash="scen5_hash",
    )
    e2e_db.add(raw)
    await e2e_db.flush()
    e2e_db.add(
        NormalizedEvent(
            raw_event_id=raw.id,
            company_id=company.id,
            event_type=EventType.KAP_DISCLOSURE,
            title="Old norm",
            published_at=old_dt,
            created_at=old_dt,
            source_code="kap",
            severity=Severity.INFO,
            category=EventCategory.OTHER,
            dedup_key="scen5_dedup",
        )
    )
    await e2e_db.commit()

    # 3) Run quality audit via admin API + full quality worker housekeeping
    with admin_auth() as headers:
        r_run = await client.post(
            "/admin/data/quality/run",
            headers=headers,
            json={"names": ["freshness.quotes", "freshness.price_bars", "cross_source.price_tv_vs_isyatirim"]},
        )
        assert r_run.status_code == 200

    await quality_worker.run_quality_once(names=["freshness.quotes"])

    # 4) Verify /data/status improved, manifest survived, aged transient rows purged
    r_warm = await client.get("/data/status")
    assert r_warm.status_code == 200
    domains = {d["domain"]: d for d in r_warm.json()["domains"]}
    assert domains["market"]["freshness"] == "fresh"
    assert domains["fundamentals"]["freshness"] == "fresh"
    assert domains["quality"]["freshness"] == "fresh"

    assert await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO") is not None
    assert await e2e_db.get(DataSnapshot, "transient:stale_purge") is None
    assert (await e2e_db.execute(select(func.count()).select_from(NewsArticle))).scalar() == 0
    assert (await e2e_db.execute(select(func.count()).select_from(IdempotencyReceipt))).scalar() == 0
    assert (await e2e_db.execute(select(func.count()).select_from(NormalizedEvent))).scalar() == 0


@pytest.mark.asyncio
async def test_t4_scenario_6_dashboard_proxy_and_client_contract_parity(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    """Scenario 6: Verify end-to-end dashboard proxy/client/CORS/header/timeout parity with live ASGI responses."""
    from src.core.config import settings

    await seed_company("THYAO")
    r_prices = await client.get("/prices", params={"ticker": "THYAO"}, headers={"Origin": "http://localhost:3000"})
    r_fin = await client.get("/financials", params={"ticker": "THYAO"}, headers={"Origin": "http://localhost:3000"})
    assert r_prices.status_code == 200 and r_fin.status_code == 200

    # Verify ASGI emits headers that dashboard proxy passes through and CORS exposes
    assert r_prices.headers.get("x-data-source")
    assert json.loads(r_fin.headers["x-data-meta"])["served_from"] in ("live", "store", "stale")
    exposed = {
        h.strip().lower() for h in r_prices.headers.get("access-control-expose-headers", "").split(",") if h.strip()
    }
    assert {"x-data-meta", "x-data-source", "x-data-served-from", "x-data-stale", "x-total-count"}.issubset(exposed)

    # Verify timeout ordering invariant + route.ts + api.ts + data-meta.ts + live header parsing in Node.js
    route_path = DASHBOARD_SRC / "app" / "api" / "[...path]" / "route.ts"
    api_path = DASHBOARD_SRC / "lib" / "api.ts"
    prices_headers_json = json.dumps(dict(r_prices.headers))
    fin_headers_json = json.dumps(dict(r_fin.headers))

    node_check = f"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {{ clearApiMeta, latestFor, recordApiMeta }} from './src/lib/api-meta.ts';
import {{ readDataMetaFromHeaders }} from './src/lib/data-meta.ts';

const routeSrc = fs.readFileSync({json.dumps(str(route_path))}, 'utf8');
const apiSrc = fs.readFileSync({json.dumps(str(api_path))}, 'utf8');

const proxyMs = Number(routeSrc.match(/UPSTREAM_TIMEOUT_MS\\s*=\\s*([0-9_]+)/)[1].replace(/_/g, ''));
const clientMs = Number(apiSrc.match(/REQUEST_TIMEOUT_MS\\s*=\\s*([0-9_]+)/)[1].replace(/_/g, ''));
assert.ok({settings.fundamentals_live_timeout_seconds} * 1000 < proxyMs);
assert.ok(proxyMs < clientMs);

// Blocked paths & stripped auth headers
for (const blocked of ['admin', 'notifications', 'outbox', 'openapi']) {{
  assert.ok(routeSrc.includes(blocked));
}}
assert.ok(!routeSrc.includes('"x-admin-key"'));
assert.ok(apiSrc.includes('recordApiMeta(path, payload, res.headers)'));

// Runtime parity: parse actual FastAPI ASGI response headers through dashboard data-meta & api-meta modules
const pricesMeta = readDataMetaFromHeaders(new Headers({prices_headers_json}));
const finMeta = readDataMetaFromHeaders(new Headers({fin_headers_json}));
assert.ok(pricesMeta && pricesMeta.source);
assert.ok(finMeta && finMeta.source && ['live', 'store', 'stale'].includes(finMeta.servedFrom));

clearApiMeta();
recordApiMeta('/prices?ticker=THYAO', [], new Headers({prices_headers_json}));
recordApiMeta('/financials?ticker=THYAO', [], new Headers({fin_headers_json}));
assert.equal(latestFor('/prices?ticker=THYAO')?.meta?.source, pricesMeta.source);
assert.equal(latestFor('/prices?ticker=THY'), null);
assert.equal(latestFor('/financials?ticker=THYAO')?.meta?.source, finMeta.source);
"""
    proc = subprocess.run(
        [find_node_binary(), "--input-type=module", "-e", node_check],
        cwd=str(REPO_ROOT / "dashboard"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Dashboard contract check failed: {proc.stderr or proc.stdout}"
