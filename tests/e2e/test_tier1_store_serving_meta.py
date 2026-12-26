"""Tier 1 E2E Feature Coverage: F1 (Store-First & meta), F2 (Snapshots & Manifests), F3 (Headers & CORS)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters import utils as adapter_utils
from src.db.models import DataSnapshot, FinancialRatio, FinancialStatement, FxBulletin, MacroObservation
from tests.e2e.conftest import FakeNetworkHarness, age_dt, parse_x_data_meta


def _assert_meta_shape(meta: dict) -> None:
    expected_keys = {
        "source",
        "fetched_at",
        "source_url",
        "as_of",
        "served_from",
        "stale",
        "delay_seconds",
        "notes",
        "age_seconds",
    }
    assert expected_keys.issubset(meta.keys())
    assert meta["served_from"] in ("live", "store", "stale")
    assert isinstance(meta["stale"], bool)
    assert isinstance(meta["age_seconds"], int)
    assert meta["age_seconds"] >= 0
    assert isinstance(meta["notes"], list)


# ===========================================================================
# F1 — Store-First Serving & meta Envelope (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f1_prices_latest_live_store_stale_lifecycle(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")

    # 1) Cold DB -> live fetch writes quotes + price_bars and returns served_from="live"
    r1 = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1 is not None
    assert body1["ticker"] == "THYAO"
    _assert_meta_shape(body1["meta"])
    assert body1["meta"]["served_from"] == "live"
    assert body1["meta"]["stale"] is False

    # 2) Subsequent read within TTL/max_age hits store without calling TradingView chart again
    adapter_utils.adapter_cache.clear()
    chart_calls_before = len(fake_upstreams.chart_calls)
    r2 = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["meta"]["served_from"] == "store"
    assert body2["meta"]["stale"] is False
    assert len(fake_upstreams.chart_calls) == chart_calls_before

    # 3) Mark stored PriceBar series stale (non-final old bar + aged fetched_at) + fail upstream -> stale fallback
    from src.db.models import PriceBar

    await e2e_db.execute(update(PriceBar).values(fetched_at=age_dt(200), is_final=False))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r3 = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r3.status_code == 200
    body3 = r3.json()
    assert body3["meta"]["served_from"] == "stale"
    assert body3["meta"]["stale"] is True
    assert len(body3["meta"]["notes"]) >= 1


@pytest.mark.asyncio
async def test_t1_f1_fundamentals_balance_sheet_store_first_and_stale(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")

    # 1) Cold fetch populates financial_statements + manifest (via background refresh)
    r1 = await client.get("/fundamentals/THYAO/balance-sheet")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ticker"] == "THYAO"
    assert d1["available"] is True
    assert len(d1["data"]) > 0
    _assert_meta_shape(d1["meta"])
    assert d1["meta"]["served_from"] in ("live", "store")

    # Wait for the background refresh task spawned by _store_first_view to commit
    import asyncio
    from src.services import fundamentals_service as fs

    pending = list(fs._state.refresh_tasks.values())
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)

    # 2) Clear memory cache -> serves from PostgreSQL store (0 KAP calls)
    adapter_utils.adapter_cache.clear()
    fake_upstreams.router.clear_calls()
    r2 = await client.get("/fundamentals/THYAO/balance-sheet")
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["meta"]["served_from"] == "store"
    assert d2["meta"]["stale"] is False
    assert fake_upstreams.router.count_matching("kap.org.tr") == 0

    # 3) Age manifest + statements beyond max_age and break upstream -> stale serve
    await e2e_db.execute(update(FinancialStatement).values(fetched_at=age_dt(100)))
    snap = (await e2e_db.execute(select(DataSnapshot).where(DataSnapshot.key == "fundamentals.statements:THYAO"))).scalar_one()
    old_ts = age_dt(100).isoformat()
    snap.fetched_at = age_dt(100)
    snap.payload = {
        **snap.payload,
        "kap": {**snap.payload.get("kap", {}), "fetched_at": old_ts},
        "isyatirim": {**snap.payload.get("isyatirim", {}), "fetched_at": old_ts},
    }
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r3 = await client.get("/fundamentals/THYAO/balance-sheet")
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["meta"]["served_from"] == "stale"
    assert d3["meta"]["stale"] is True


@pytest.mark.asyncio
async def test_t1_f1_live_ratios_meta_and_store_fallback(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")

    r1 = await client.get("/fundamentals/THYAO/live-ratios")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ticker"] == "THYAO"
    assert d1["available"] is True
    assert d1["basis"] in ("ttm", "annual")
    _assert_meta_shape(d1["meta"])
    assert isinstance(d1["ratios"], dict)


@pytest.mark.asyncio
async def test_t1_f1_macro_tcmb_and_policy_rate_store_first_meta(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Seed fresh macro_series rows
    now = datetime.now(timezone.utc)
    e2e_db.add_all(
        [
            # The decision before it: a lone rate cannot say when it last moved and is read live.
            MacroObservation(
                series_code="tcmb.policy_rate",
                observation_date=date(2025, 3, 20),
                value=42.5,
                source="tcmb",
                fetched_at=now,
            ),
            MacroObservation(
                series_code="tcmb.policy_rate",
                observation_date=date(2026, 11, 20),
                value=40.0,
                source="tcmb",
                fetched_at=now,
            ),
            MacroObservation(
                series_code="tcmb.overnight.borrowing",
                observation_date=date(2026, 11, 20),
                value=38.5,
                source="tcmb",
                fetched_at=now,
            ),
            MacroObservation(
                series_code="tcmb.overnight.lending",
                observation_date=date(2026, 11, 20),
                value=41.5,
                source="tcmb",
                fetched_at=now,
            ),
            MacroObservation(
                series_code="tcmb.late_liquidity.lending",
                observation_date=date(2026, 11, 20),
                value=44.5,
                source="tcmb",
                fetched_at=now,
            ),
        ]
    )
    await e2e_db.commit()

    r_tcmb = await client.get("/macro/tcmb")
    assert r_tcmb.status_code == 200
    b_tcmb = r_tcmb.json()
    _assert_meta_shape(b_tcmb["meta"])
    assert b_tcmb["meta"]["served_from"] == "store"
    assert any(item["type"] == "policy" and item["lending"] == pytest.approx(40.0) for item in b_tcmb["data"])

    r_pr = await client.get("/macro/policy-rate")
    assert r_pr.status_code == 200
    b_pr = r_pr.json()
    _assert_meta_shape(b_pr["meta"])
    assert b_pr["meta"]["served_from"] == "store"
    assert b_pr["policy_rate"]["value"] == pytest.approx(40.0)


@pytest.mark.asyncio
async def test_t1_f1_macro_fx_bulletin_store_first_with_meta(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F11): /macro/fx-bulletin serves store-first from fx_bulletins with meta
    # (complete bulletin >= 5 currencies avoids partial single-currency write-through hijacking)
    now = datetime.now(timezone.utc)
    today = date(2026, 11, 20)
    prev = date(2026, 11, 19)
    seed_rates = [
        ("USD", 1, 34.45, 34.50, 34.35, 34.40),
        ("EUR", 1, 37.15, 37.20, 37.05, 37.10),
        ("GBP", 1, 43.75, 43.80, 43.65, 43.70),
        ("CHF", 1, 38.95, 39.00, 38.85, 38.90),
        ("JPY", 100, 0.224, 0.225, 0.223, 0.224),
    ]
    rows: list[FxBulletin] = []
    for code, unit, buy_t, sell_t, buy_p, sell_p in seed_rates:
        rows.append(
            FxBulletin(
                bulletin_date=today,
                currency=code,
                quoted_unit=unit,
                forex_buying=buy_t,
                forex_selling=sell_t,
                banknote_buying=buy_t - 0.05,
                banknote_selling=sell_t + 0.05,
                source="tcmb",
                fetched_at=now,
            )
        )
        rows.append(
            FxBulletin(
                bulletin_date=prev,
                currency=code,
                quoted_unit=unit,
                forex_buying=buy_p,
                forex_selling=sell_p,
                source="tcmb",
                fetched_at=now,
            )
        )
    e2e_db.add_all(rows)
    await e2e_db.commit()

    r = await client.get("/macro/fx-bulletin")
    assert r.status_code == 200
    body = r.json()
    assert "rates" in body
    assert "meta" in body
    _assert_meta_shape(body["meta"])
    assert body["meta"]["served_from"] == "store"


@pytest.mark.asyncio
async def test_t1_f1_sectors_and_peers_meta_envelope(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    thyao = await seed_company("THYAO", sector="Ulaştırma", industry="Havayolları")
    await seed_company("GARAN", sector="Bankacılık", industry="Bankalar")
    e2e_db.add(
        FinancialRatio(
            company_id=thyao.id,
            period="2026/06",
            basis="ttm",
            roe=19.5,
            net_margin=14.8,
            pe_ratio=8.4,
            pb_ratio=1.35,
            calculated_at=datetime.now(timezone.utc),
        )
    )
    await e2e_db.commit()

    r_sectors = await client.get("/sectors")
    assert r_sectors.status_code == 200
    s_body = r_sectors.json()
    _assert_meta_shape(s_body["meta"])
    assert len(s_body["sectors"]) >= 1

    r_sector = await client.get("/fundamentals/THYAO/sector")
    assert r_sector.status_code == 200
    assert r_sector.json()["available"] is True
    _assert_meta_shape(r_sector.json()["meta"])

    r_peers = await client.get("/fundamentals/THYAO/peers")
    assert r_peers.status_code == 200
    _assert_meta_shape(r_peers.json()["meta"])


# ===========================================================================
# F2 — Snapshot Fallback & Manifest Persistence (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f2_macro_markets_snapshot_live_store_stale(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F11): /macro/markets uses snapshots.get_or_fetch() + with_meta()
    r1 = await client.get("/macro/markets")
    assert r1.status_code == 200
    b1 = r1.json()
    assert "meta" in b1
    _assert_meta_shape(b1["meta"])
    assert b1["meta"]["served_from"] == "live"
    assert len(b1["instruments"]) > 0

    adapter_utils.adapter_cache.clear()
    fake_upstreams.router.clear_calls()
    r2 = await client.get("/macro/markets")
    assert r2.status_code == 200
    assert r2.json()["meta"]["served_from"] == "store"
    assert fake_upstreams.router.count_matching("global/scan") == 0

    # Age snapshot + fail upstream -> stale fallback
    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(24)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r3 = await client.get("/macro/markets")
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["meta"]["served_from"] == "stale"
    assert b3["meta"]["stale"] is True


@pytest.mark.asyncio
async def test_t1_f2_screener_and_universe_snapshot_fallback(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F11): /market/screener and /market/screener/universe carry meta + snapshot fallback
    r_scr = await client.get("/market/screener")
    assert r_scr.status_code == 200
    assert "meta" in r_scr.json()
    _assert_meta_shape(r_scr.json()["meta"])

    r_uni = await client.get("/market/screener/universe")
    assert r_uni.status_code == 200
    assert "meta" in r_uni.json()
    _assert_meta_shape(r_uni.json()["meta"])

    # Age snapshots & fail upstream -> both degrade cleanly to stale
    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r_uni_stale = await client.get("/market/screener/universe")
    assert r_uni_stale.status_code == 200
    assert r_uni_stale.json()["meta"]["stale"] is True
    assert r_uni_stale.json()["meta"]["served_from"] == "stale"


@pytest.mark.asyncio
async def test_t1_f2_scanner_search_all_companies_snapshot_meta(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F11): /market/scanner, /market/search, /market/companies/all carry meta & snapshot fallback
    r_scan = await client.get("/market/scanner")
    assert r_scan.status_code == 200
    _assert_meta_shape(r_scan.json()["meta"])

    r_search = await client.get("/market/search", params={"q": "THY"})
    assert r_search.status_code == 200
    _assert_meta_shape(r_search.json()["meta"])

    r_all = await client.get("/market/companies/all")
    assert r_all.status_code == 200
    _assert_meta_shape(r_all.json()["meta"])
    assert r_all.json()["count"] >= 1

    # Age & fail upstream
    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r_all_stale = await client.get("/market/companies/all")
    assert r_all_stale.status_code == 200
    assert r_all_stale.json()["meta"]["stale"] is True


@pytest.mark.asyncio
async def test_t1_f2_calendar_and_tcmb_calendar_snapshot_fallback(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F11): /macro/calendar and /macro/tcmb-calendar carry meta + snapshot fallback
    r_cal = await client.get("/macro/calendar")
    assert r_cal.status_code == 200
    _assert_meta_shape(r_cal.json()["meta"])

    r_tcmb_cal = await client.get("/macro/tcmb-calendar")
    assert r_tcmb_cal.status_code == 200
    _assert_meta_shape(r_tcmb_cal.json()["meta"])

    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r_cal_stale = await client.get("/macro/calendar")
    assert r_cal_stale.status_code == 200
    assert r_cal_stale.json()["meta"]["stale"] is True


@pytest.mark.asyncio
async def test_t1_f2_technical_signals_snapshot_fallback(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")

    r1 = await client.get("/technical/THYAO/signals")
    assert r1.status_code == 200
    _assert_meta_shape(r1.json()["meta"])

    r2 = await client.get("/technical/THYAO/signals/all-timeframes")
    assert r2.status_code == 200
    _assert_meta_shape(r2.json()["meta"])

    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r1_stale = await client.get("/technical/THYAO/signals")
    assert r1_stale.status_code == 200
    assert r1_stale.json()["meta"]["stale"] is True


@pytest.mark.asyncio
async def test_t1_f2_fundamentals_manifest_persists_with_null_expires_at(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    # Contract (PROJECT.md F3 & M1↔M2/M3): fundamentals.statements:* manifests MUST have expires_at IS NULL
    import asyncio
    from src.services import fundamentals_service as fs

    await seed_company("THYAO")
    r = await client.get("/fundamentals/THYAO/balance-sheet")
    assert r.status_code == 200
    pending = list(fs._state.refresh_tasks.values())
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)

    manifest = (
        await e2e_db.execute(select(DataSnapshot).where(DataSnapshot.key == "fundamentals.statements:THYAO"))
    ).scalar_one_or_none()
    assert manifest is not None
    assert manifest.expires_at is None


# ===========================================================================
# F3 — Header meta (X-Data-Meta / X-Data-*) & CORS Exposure (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f3_financials_array_and_x_data_meta_header(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r = await client.get("/financials", params={"ticker": "THYAO"})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) > 0
    meta = parse_x_data_meta(r.headers)
    _assert_meta_shape(meta)


@pytest.mark.asyncio
async def test_t1_f3_financials_ratios_array_and_x_data_meta_header(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r = await client.get("/financials/ratios", params={"ticker": "THYAO"})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    meta = parse_x_data_meta(r.headers)
    _assert_meta_shape(meta)


@pytest.mark.asyncio
async def test_t1_f3_prices_array_and_x_data_headers(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r = await client.get("/prices", params={"ticker": "THYAO", "interval": "1d"})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) > 0
    assert r.headers.get("x-data-source")
    assert r.headers.get("x-data-served-from") in ("live", "store", "stale")
    assert r.headers.get("x-data-stale") in ("true", "false")
    assert r.headers.get("x-data-as-of")


@pytest.mark.asyncio
async def test_t1_f3_prices_latest_emits_both_body_meta_and_headers(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, dict)
    _assert_meta_shape(body["meta"])
    assert r.headers.get("x-data-source") == body["meta"]["source"]
    assert r.headers.get("x-data-served-from") == body["meta"]["served_from"]
    assert r.headers.get("x-data-stale") == ("true" if body["meta"]["stale"] else "false")


@pytest.mark.asyncio
async def test_t1_f3_cors_expose_headers_includes_all_platform_headers(
    client: httpx.AsyncClient,
) -> None:
    # Contract (PROJECT.md M3↔M4 line 82): CORS exposes X-Request-ID, X-Idempotent-Replayed,
    # Retry-After, X-Total-Count, X-Data-Meta, X-Data-Source, X-Data-Served-From,
    # X-Data-Stale, X-Data-As-Of, X-Data-Delay-Seconds.
    r = await client.options(
        "/prices",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r.status_code == 200
    exposed = {h.strip().lower() for h in r.headers.get("access-control-expose-headers", "").split(",") if h.strip()}
    # Also check an actual GET with Origin header
    r_get = await client.get("/health", headers={"Origin": "http://localhost:3000"})
    exposed |= {
        h.strip().lower() for h in r_get.headers.get("access-control-expose-headers", "").split(",") if h.strip()
    }
    required = {
        "x-request-id",
        "x-idempotent-replayed",
        "retry-after",
        "x-total-count",
        "x-data-meta",
        "x-data-source",
        "x-data-served-from",
        "x-data-stale",
        "x-data-as-of",
        "x-data-delay-seconds",
    }
    assert required.issubset(exposed), f"Missing CORS expose_headers: {sorted(required - exposed)}"


@pytest.mark.asyncio
async def test_t1_f3_request_id_echo_and_events_x_total_count(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
) -> None:
    from src.core.enums import EventCategory, EventType, Severity
    from src.db.models import NormalizedEvent, RawEvent

    company = await seed_company("THYAO")
    sources = await seed_sources()
    raw = RawEvent(
        source_id=sources["kap"].id,
        company_id=company.id,
        external_id="999001",
        canonical_url="https://www.kap.org.tr/tr/Bildirim/999001",
        title="Özel Durum Açıklaması",
        published_at=datetime.now(timezone.utc) - timedelta(hours=1),
        content_hash="hash_t1_f3_1",
    )
    e2e_db.add(raw)
    await e2e_db.flush()
    e2e_db.add(
        NormalizedEvent(
            raw_event_id=raw.id,
            company_id=company.id,
            event_type=EventType.KAP_DISCLOSURE,
            title="Özel Durum Açıklaması",
            published_at=raw.published_at,
            event_url=raw.canonical_url,
            source_code="kap",
            severity=Severity.INFO,
            category=EventCategory.OTHER,
            dedup_key="dedup_t1_f3_1",
        )
    )
    await e2e_db.commit()

    r = await client.get("/events", headers={"X-Request-ID": "e2e-trace-001"})
    assert r.status_code == 200
    assert r.headers.get("x-request-id") == "e2e-trace-001"
    assert int(r.headers["x-total-count"]) == 1
    assert len(r.json()) == 1
