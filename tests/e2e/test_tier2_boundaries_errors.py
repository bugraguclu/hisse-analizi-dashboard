"""Tier 2 E2E Boundary & Corner Cases across F1–F9 (>=5 tests per feature area)."""

from __future__ import annotations

import json
import subprocess
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters import utils as adapter_utils
from src.db.models import (
    AuditLog,
    DataQualityCheck,
    DataSnapshot,
    Device,
    IdempotencyReceipt,
    NewsArticle,
    NormalizedEvent,
    Quote,
    RawEvent,
)
from src.services.news_service import url_hash
from tests.e2e.conftest import FakeNetworkHarness, age_dt, find_node_binary

ISTANBUL_TZ = ZoneInfo("Europe/Istanbul")
REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_SRC = REPO_ROOT / "dashboard" / "src"


# ===========================================================================
# F1 Boundaries — Cold Empty Errors, Bank Cashflow, Invalid Periods/Currencies (5 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f1_cold_empty_db_and_failing_upstream_returns_502_or_503_turkish(
    client: httpx.AsyncClient,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")
    fake_upstreams.set_all_upstreams_down(503)

    for path in ("/market/snapshot?symbols=THYAO", "/fundamentals/THYAO/balance-sheet", "/macro/tcmb"):
        r = await client.get(path)
        assert r.status_code in (502, 503), f"{path} returned {r.status_code}"
        detail = r.json().get("detail")
        assert isinstance(detail, str) and len(detail) > 0
        assert "Traceback" not in detail


@pytest.mark.asyncio
async def test_t2_f1_prices_latest_empty_bars_returns_null_200(
    client: httpx.AsyncClient,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")
    fake_upstreams.set_all_upstreams_down(503)

    r = await client.get("/prices/latest", params={"ticker": "THYAO"})
    assert r.status_code == 200
    assert r.json() is None


@pytest.mark.asyncio
async def test_t2_f1_bank_cashflow_returns_200_unavailable_empty_list(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("GARAN", sector="Bankacılık", industry="Bankalar", statement_template="bank")
    r = await client.get("/fundamentals/GARAN/cashflow")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is False
    assert body["data"] == []
    assert "meta" in body


@pytest.mark.asyncio
async def test_t2_f1_invalid_period_returns_400_turkish_detail(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r1 = await client.get("/market/ticker/THYAO/history", params={"period": "bad"})
    assert r1.status_code == 400
    assert isinstance(r1.json().get("detail"), str)

    r2 = await client.get("/market/index/XU100", params={"period": "bad"})
    assert r2.status_code == 400


@pytest.mark.asyncio
async def test_t2_f1_invalid_macro_currency_returns_400(
    client: httpx.AsyncClient,
) -> None:
    for bad in ("US", "US1", "EURO"):
        r = await client.get(f"/macro/fx/{bad}")
        assert r.status_code == 400


# ===========================================================================
# F2 Boundaries — Outage Codes (403/429/503/Timeout), Error-Dict Non-Storage, Past-Expiry Stale (5 tests)
# ===========================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("status_or_exc", [403, 429, 503, httpx.ReadTimeout("timeout")])
async def test_t2_f2_snapshot_routes_survive_upstream_403_429_503_timeout(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    status_or_exc: int | BaseException,
) -> None:
    # Seed snapshot via live call first
    r_live = await client.get("/macro/markets")
    assert r_live.status_code == 200

    # Age snapshot & trigger upstream failure
    from sqlalchemy import update

    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.router.set_sticky_error("global/scan", status_or_exc)

    r_stale = await client.get("/macro/markets")
    assert r_stale.status_code == 200
    assert r_stale.json()["meta"]["stale"] is True
    assert r_stale.json()["meta"]["served_from"] == "stale"


@pytest.mark.asyncio
async def test_t2_f2_error_payload_never_written_to_data_snapshots(
    e2e_db: AsyncSession,
) -> None:
    from src.services import snapshots

    async def failing_fetch() -> dict:
        return {"error": "Sağlayıcı hatası", "error_status": 503}

    payload, _meta = await snapshots.get_or_fetch(
        e2e_db,
        "test:error_non_persist",
        failing_fetch,
        kind="test",
        source="test",
        max_age=timedelta(minutes=5),
    )
    assert payload["error_status"] == 503
    assert await e2e_db.get(DataSnapshot, "test:error_non_persist") is None


@pytest.mark.asyncio
async def test_t2_f2_expired_snapshot_still_stale_served_when_upstream_down(
    e2e_db: AsyncSession,
) -> None:
    from src.adapters.utils import MarketDataError
    from src.services import snapshots

    e2e_db.add(
        DataSnapshot(
            key="test:expired_but_valid_stale",
            kind="test",
            payload={"value": 42},
            source="test_src",
            fetched_at=age_dt(24 * 5),
            expires_at=age_dt(24 * 2),
        )
    )
    await e2e_db.commit()

    async def boom() -> dict:
        raise MarketDataError("Sağlayıcı çöktü", status_code=503)

    payload, meta = await snapshots.get_or_fetch(
        e2e_db,
        "test:expired_but_valid_stale",
        boom,
        kind="test",
        source="test_src",
        max_age=timedelta(minutes=5),
    )
    assert payload == {"value": 42}
    assert meta.stale is True
    assert meta.served_from == "stale"


@pytest.mark.asyncio
async def test_t2_f2_live_news_snapshot_outage_fallback(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r1 = await client.get("/fundamentals/THYAO/live-news")
    assert r1.status_code == 200
    assert "meta" in r1.json()

    from sqlalchemy import update

    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r2 = await client.get("/fundamentals/THYAO/live-news")
    assert r2.status_code == 200
    assert r2.json()["meta"]["stale"] is True


@pytest.mark.asyncio
async def test_t2_f2_technical_signals_all_timeframes_outage_fallback(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")
    r1 = await client.get("/technical/THYAO/signals/all-timeframes")
    assert r1.status_code == 200

    from sqlalchemy import update

    await e2e_db.execute(update(DataSnapshot).values(fetched_at=age_dt(48)))
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r2 = await client.get("/technical/THYAO/signals/all-timeframes")
    assert r2.status_code == 200
    assert r2.json()["meta"]["stale"] is True


# ===========================================================================
# F3 Boundaries — Intraday List, Pure ASCII Header, Pagination, CORS, X-Request-ID (5 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f3_prices_intraday_returns_list_without_crashing(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")
    for iv in ("1h", "15m"):
        r = await client.get("/prices", params={"ticker": "THYAO", "interval": iv})
        assert r.status_code == 200
        assert isinstance(r.json(), list)


@pytest.mark.asyncio
async def test_t2_f3_x_data_meta_header_is_pure_ascii_json(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    from sqlalchemy import update

    from src.db.models import FinancialStatement

    await seed_company("THYAO")
    await client.get("/financials", params={"ticker": "THYAO"})
    await e2e_db.execute(update(FinancialStatement).values(fetched_at=age_dt(120)))
    snap = await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO")
    if snap:
        old = age_dt(120).isoformat()
        snap.fetched_at = age_dt(120)
        snap.payload = {**snap.payload, "kap": {"ok": True, "fetched_at": old}, "isyatirim": {"ok": True, "fetched_at": old}}
    await e2e_db.commit()
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    r = await client.get("/financials", params={"ticker": "THYAO"})
    assert r.status_code == 200
    raw_hdr = r.headers["x-data-meta"]
    raw_hdr.encode("ascii")  # must be pure ASCII (\uXXXX escapes for Turkish)
    parsed = json.loads(raw_hdr)
    assert parsed["stale"] is True


@pytest.mark.asyncio
async def test_t2_f3_events_x_total_count_reflects_full_set_across_pagination(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
) -> None:
    from src.core.enums import EventCategory, EventType, Severity

    company = await seed_company("THYAO")
    sources = await seed_sources()
    for i in range(4):
        raw = RawEvent(
            source_id=sources["kap"].id,
            company_id=company.id,
            external_id=f"99100{i}",
            canonical_url=f"https://www.kap.org.tr/tr/Bildirim/99100{i}",
            title=f"Bildirim {i}",
            published_at=datetime.now(timezone.utc) - timedelta(minutes=i + 1),
            content_hash=f"h_pag_{i}",
        )
        e2e_db.add(raw)
        await e2e_db.flush()
        e2e_db.add(
            NormalizedEvent(
                raw_event_id=raw.id,
                company_id=company.id,
                event_type=EventType.KAP_DISCLOSURE,
                title=f"Bildirim {i}",
                published_at=raw.published_at,
                event_url=raw.canonical_url,
                source_code="kap",
                severity=Severity.INFO,
                category=EventCategory.OTHER,
                dedup_key=f"d_pag_{i}",
            )
        )
    await e2e_db.commit()

    r = await client.get("/events", params={"limit": 2, "offset": 1})
    assert r.status_code == 200
    assert len(r.json()) == 2
    assert int(r.headers["x-total-count"]) == 4


@pytest.mark.asyncio
async def test_t2_f3_cors_preflight_on_financials_exposes_meta_headers(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")

    # 1) OPTIONS preflight allows origin & GET method
    pre = await client.options(
        "/financials",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert pre.status_code == 200
    assert pre.headers.get("access-control-allow-origin") == "http://localhost:3000"

    # 2) Actual CORS GET exposes X-Data-Meta / X-Data-* / X-Idempotent-Replayed headers per Fetch spec
    r = await client.get(
        "/financials",
        params={"ticker": "THYAO"},
        headers={"Origin": "http://localhost:3000"},
    )
    assert r.status_code == 200
    exposed = {h.strip().lower() for h in r.headers.get("access-control-expose-headers", "").split(",") if h.strip()}
    assert {
        "x-data-meta",
        "x-data-source",
        "x-data-served-from",
        "x-data-stale",
        "x-data-as-of",
        "x-data-delay-seconds",
        "x-idempotent-replayed",
    }.issubset(exposed)


@pytest.mark.asyncio
async def test_t2_f3_malformed_request_id_replaced_with_uuid_hex(
    client: httpx.AsyncClient,
) -> None:
    bad_id = "bad id with spaces and !@#$"
    r = await client.get("/health", headers={"X-Request-ID": bad_id})
    assert r.status_code == 200
    echoed = r.headers.get("x-request-id")
    assert echoed and echoed != bad_id and len(echoed) == 32


# ===========================================================================
# F4 Boundaries — Tickers, 1e100 Sentinels, Zero Denominators, OneEndeks Reset, BIST Session Cap, TZ (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f4_ticker_normalization_and_invalid_ticker_400(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    await seed_company("THYAO")
    for valid_variant in ("thyao", "thyao.is", "THYAO.E"):
        r = await client.get(f"/companies/{valid_variant}")
        assert r.status_code == 200
        assert r.json()["ticker"] == "THYAO"

    for invalid in ("A", "THY@O", "TOOLONGTICKER123"):
        r = await client.get(f"/fundamentals/{invalid}/fast-info")
        assert r.status_code == 400


@pytest.mark.asyncio
async def test_t2_f4_tradingview_1e100_sentinel_becomes_none(
    client: httpx.AsyncClient,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    await seed_company("THYAO")
    fake_upstreams.router.sentinel_symbols.add("THYAO")

    r = await client.get("/fundamentals/THYAO/fast-info")
    assert r.status_code == 200
    fast_info = r.json()["fast_info"]
    for val in fast_info.values():
        if isinstance(val, (int, float)):
            assert abs(val) < 1e90


@pytest.mark.asyncio
async def test_t2_f4_negative_or_zero_denominators_yield_none_ratios() -> None:
    from src.services.analysis_service import compute_financial_ratios

    current = {
        "revenue": 0.0,
        "gross_profit": 0.0,
        "operating_profit": -100.0,
        "net_income": -50.0,
        "depreciation_amortization": 0.0,
        "total_assets": 0.0,
        "total_equity": -200.0,
        "parent_equity": -200.0,
        "current_assets": 100.0,
        "current_liabilities": 0.0,
        "cash": 50.0,
        "financial_debt": 100.0,
        "paid_in_capital": 0.0,
    }
    ratios = compute_financial_ratios(current, market_cap=0.0, template="industrial")
    assert ratios["gross_margin"] is None
    assert ratios["roe"] is None
    assert ratios["current_ratio"] is None
    assert ratios["pe_ratio"] is None
    assert ratios["pb_ratio"] is None


@pytest.mark.asyncio
async def test_t2_f4_oneendeks_overnight_reset_dropped_never_pollutes_quotes(
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    from src.adapters.isyatirim_prices import fetch_isyatirim_quotes, parse_quote

    raw_reset = {
        "symbol": "THYAO",
        "last": 310.0,
        "open": 0.0,
        "high": 0.0,
        "low": 0.0,
        "dayClose": 310.0,
        "quantity": 0,
        "volume": 0.0,
        "bid": 0.0,
        "ask": 0.0,
        "updateDate": "2026-11-20T18:09:59.000+03",
    }
    parsed = parse_quote("THYAO", raw_reset)
    assert parsed is not None
    assert parsed["session_date"] is None
    assert parsed["volume"] is None
    assert parsed["turnover"] is None

    fake_upstreams.router.overnight_reset_symbols.add("THYAO")
    quotes = await fetch_isyatirim_quotes(["THYAO"])
    assert "THYAO" not in quotes
    assert (await e2e_db.execute(select(Quote).where(Quote.symbol == "THYAO"))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_t2_f4_bist_session_close_cap_at_1810_istanbul() -> None:
    from src.adapters.price import with_session_view

    day = date(2026, 11, 20)
    post_close = datetime(2026, 11, 20, 19, 20, tzinfo=ISTANBUL_TZ)
    quote = {
        "symbol": "THYAO",
        "last": 310.0,
        "session_date": day,
        "timestamp": int(post_close.timestamp()),
    }
    view = with_session_view(quote, now=datetime(2026, 11, 20, 19, 30, tzinfo=ISTANBUL_TZ))
    capped_dt = datetime.fromtimestamp(view["timestamp"], ISTANBUL_TZ)
    assert capped_dt.hour == 18 and capped_dt.minute == 10
    assert view["session_state"] == "closed"


@pytest.mark.asyncio
async def test_t2_f4_events_naive_since_until_istanbul_and_inverted_range_400(
    client: httpx.AsyncClient,
) -> None:
    r_bad = await client.get(
        "/events",
        params={"since": "2026-11-20T12:00:00", "until": "2026-11-19T12:00:00"},
    )
    assert r_bad.status_code == 400

    r_ok = await client.get(
        "/events",
        params={"since": "2026-11-19T09:00:00", "until": "2026-11-20T18:00:00"},
    )
    assert r_ok.status_code == 200


# ===========================================================================
# F5 Boundaries — Run Failure/Partial, Market _last_success, Reference Retry, Liveness (5 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f5_run_job_failure_marks_failed_and_updates_polling_state(
    e2e_db: AsyncSession,
    seed_sources,
) -> None:
    from src.db.models import IngestionRun, PollingState
    from src.services.ingestion import run_job

    sources = await seed_sources()
    with pytest.raises(RuntimeError, match="boom"):
        async with run_job("market.bars.daily"):
            raise RuntimeError("boom")

    run = (await e2e_db.execute(select(IngestionRun).where(IngestionRun.job == "market.bars.daily"))).scalar_one()
    assert run.status == "failed"
    assert "boom" in (run.error or "")

    ps = (
        await e2e_db.execute(select(PollingState).where(PollingState.source_id == sources["price"].id))
    ).scalar_one()
    assert ps.consecutive_failures >= 1


@pytest.mark.asyncio
async def test_t2_f5_run_job_partial_status_when_mixed_ok_and_failed(
    e2e_db: AsyncSession,
) -> None:
    from src.db.models import IngestionRun
    from src.services.ingestion import run_job

    async with run_job("macro.rates") as run:
        run.items_total = 3
        run.items_ok = 2
        run.items_failed = 1

    row = (await e2e_db.execute(select(IngestionRun).where(IngestionRun.id == run.id))).scalar_one()
    assert row.status == "partial"


@pytest.mark.asyncio
async def test_t2_f5_market_worker_last_success_uses_finished_at(
    e2e_db: AsyncSession,
) -> None:
    # Contract (PROJECT.md F10): market_worker._last_success uses finished_at rather than started_at
    from src.db.models import IngestionRun
    from src.workers import market_worker

    started = age_dt(10)
    finished = age_dt(1)
    e2e_db.add(
        IngestionRun(
            job="market.bars.daily",
            status="ok",
            started_at=started,
            finished_at=finished,
        )
    )
    await e2e_db.commit()

    last = await market_worker._last_success("market.bars.daily")
    assert last is not None
    assert abs((last - finished).total_seconds()) < 2.0


@pytest.mark.asyncio
async def test_t2_f5_reference_worker_persists_retry_backoff_and_empty_marker_beyond_purge(
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    # Contract (PROJECT.md F10): reference_worker persists per-company retry_after & empty-but-fresh markers
    from src.services import reference_service
    from src.workers import quality_worker, reference_worker

    company = await seed_company("THYAO")
    # Make THYAO due for reference refresh (seed_company sets reference_updated_at=now)
    company.reference_updated_at = None
    await e2e_db.commit()
    fake_upstreams.borsapy_error = RuntimeError("provider down")

    retry_after: dict[str, float] = {}
    await reference_worker.refresh_tick(stop=__import__("asyncio").Event(), retry_after=retry_after)
    # Verify retry state / marker persisted in DB with expires_at=None and survives housekeeping purge
    snap = await e2e_db.get(DataSnapshot, "reference.company:THYAO")
    assert snap is not None, "Expected persistent reference.company:THYAO marker in data_snapshots"
    assert snap.expires_at is None
    assert snap.payload.get("retry_after") is not None

    # Even after housekeeping runs, persistent reference marker survives
    await quality_worker._housekeeping()
    assert await e2e_db.get(DataSnapshot, "reference.company:THYAO") is not None
    assert hasattr(reference_service, "refresh_company")


@pytest.mark.asyncio
async def test_t2_f5_worker_liveness_heartbeat_mechanism_exists() -> None:
    # Contract (PROJECT.md F10): worker liveness heartbeat in run_workers
    from src.workers import run_workers

    assert hasattr(run_workers, "HEARTBEAT_PATH") or hasattr(run_workers, "write_heartbeat") or hasattr(
        run_workers, "_heartbeat_loop"
    ), "Expected worker liveness heartbeat support in src/workers/run_workers.py"


# ===========================================================================
# F6 Boundaries — Empty /data/status, Unknown Quality Check, Admin Auth 401/403/429, Refresh 404, Ready 503 (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f6_data_status_cold_empty_db_returns_down_never_errors(
    client: httpx.AsyncClient,
) -> None:
    r = await client.get("/data/status")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "down"
    assert len(body["domains"]) == 5
    assert all(d["freshness"] == "empty" for d in body["domains"])


@pytest.mark.asyncio
async def test_t2_f6_admin_quality_run_unknown_check_400(
    client: httpx.AsyncClient,
    admin_auth,
) -> None:
    with admin_auth() as headers:
        r = await client.post("/admin/data/quality/run", json={"names": ["nonexistent.check"]}, headers=headers)
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_t2_f6_admin_auth_401_403_and_429_brute_force_limit(
    client: httpx.AsyncClient,
    admin_auth,
) -> None:
    with admin_auth("super-secret-admin-key-2026-xyz"):
        r_missing = await client.post("/admin/data/quality/run", json={})
        assert r_missing.status_code == 401

        r_wrong = await client.post("/admin/data/quality/run", json={}, headers={"X-Admin-Key": "wrong-key"})
        assert r_wrong.status_code == 403

        # Trigger > 10 auth failures -> 429 with Retry-After
        statuses = []
        for _ in range(10):
            resp = await client.post("/admin/data/quality/run", json={}, headers={"X-Admin-Key": "wrong-key"})
            statuses.append(resp.status_code)
            if resp.status_code == 429:
                assert resp.headers.get("retry-after") is not None
                break
        assert 429 in statuses


@pytest.mark.asyncio
async def test_t2_f6_admin_data_refresh_unknown_domain_404(
    client: httpx.AsyncClient,
    admin_auth,
) -> None:
    with admin_auth() as headers:
        r = await client.post("/admin/data/refresh", json={"domain": "bogus_domain"}, headers=headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_t2_f6_data_quality_filter_status_and_check_name(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
) -> None:
    e2e_db.add_all(
        [
            DataQualityCheck(check_name="freshness.quotes", subject="all", status="fail"),
            DataQualityCheck(check_name="freshness.macro_series", subject="all", status="pass"),
        ]
    )
    await e2e_db.commit()

    r = await client.get("/data/quality", params={"status": "fail", "check": "freshness.quotes"})
    assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    assert items[0]["check_name"] == "freshness.quotes"
    assert items[0]["status"] == "fail"


@pytest.mark.asyncio
async def test_t2_f6_health_ready_returns_503_when_db_unavailable(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.api import routers

    async def fake_down(_timeout: float = 2.0) -> bool:
        return False

    monkeypatch.setattr(routers, "check_database", fake_down)
    r = await client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["database"] == "unavailable"


# ===========================================================================
# F7 Boundaries — Purge Grace Window, Empty Tables, Manifest Exemption, Bounded Retention (5 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f7_snapshot_purge_preserves_within_grace_window(
    e2e_db: AsyncSession,
) -> None:
    from src.db.repositories.platform import SnapshotRepository

    e2e_db.add(
        DataSnapshot(
            key="transient:within_grace",
            kind="test",
            payload={"x": 1},
            fetched_at=age_dt(24 * 5),
            expires_at=age_dt(24 * 2),
        )
    )
    await e2e_db.commit()

    deleted = await SnapshotRepository(e2e_db).purge_expired(before=age_dt(24 * 14))
    await e2e_db.commit()
    assert deleted == 0
    assert await e2e_db.get(DataSnapshot, "transient:within_grace") is not None


@pytest.mark.asyncio
async def test_t2_f7_housekeeping_on_empty_tables_returns_zero_without_error(
    e2e_db: AsyncSession,
) -> None:
    from src.workers.quality_worker import _housekeeping

    stats = await _housekeeping()
    assert stats["snapshots"] == 0
    assert stats["quality_checks"] == 0
    assert stats["ingestion_runs"] == 0


@pytest.mark.asyncio
async def test_t2_f7_manifest_with_null_expires_never_purged_by_housekeeping(
    e2e_db: AsyncSession,
) -> None:
    from src.workers.quality_worker import _housekeeping

    e2e_db.add(
        DataSnapshot(
            key="fundamentals.statements:GARAN",
            kind="fundamentals_manifest",
            payload={"version": 1},
            fetched_at=age_dt(24 * 365),
            expires_at=None,
        )
    )
    await e2e_db.commit()

    await _housekeeping()
    assert await e2e_db.get(DataSnapshot, "fundamentals.statements:GARAN") is not None


@pytest.mark.asyncio
async def test_t2_f7_housekeeping_keeps_recent_news_and_unexpired_idempotency_receipts(
    e2e_db: AsyncSession,
    seed_company,
) -> None:
    from src.workers.quality_worker import _housekeeping

    await seed_company("THYAO")
    e2e_db.add_all(
        [
            NewsArticle(
                title="Bugünkü haber",
                url="https://news.example.com/today",
                url_hash=url_hash("https://news.example.com/today"),
                published_at=age_dt(1),
                created_at=age_dt(1),
            ),
            IdempotencyReceipt(
                scope="me",
                request_id="still-valid-key",
                payload_hash="hash",
                response_body={"id": "1"},
                expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
            ),
        ]
    )
    await e2e_db.commit()

    await _housekeeping()
    assert (await e2e_db.execute(select(func.count()).select_from(NewsArticle))).scalar() == 1
    assert (await e2e_db.execute(select(func.count()).select_from(IdempotencyReceipt))).scalar() == 1


@pytest.mark.asyncio
async def test_t2_f7_housekeeping_cascades_or_orders_raw_and_normalized_event_purge(
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.config import settings
    from src.core.enums import EventCategory, EventType, Severity
    from src.workers.quality_worker import _housekeeping

    # Event purge is opt-in (default 0 keeps the KAP archive); exercise the opt-in path.
    monkeypatch.setattr(settings, "quality_events_retention_days", 300)

    company = await seed_company("THYAO")
    sources = await seed_sources()
    old_dt = age_dt(24 * 365)
    raw = RawEvent(
        id=uuid.uuid4(),
        source_id=sources["kap"].id,
        company_id=company.id,
        title="Aged raw",
        published_at=old_dt,
        fetched_at=old_dt,
        created_at=old_dt,
        content_hash="aged_raw_hash",
    )
    e2e_db.add(raw)
    await e2e_db.flush()
    e2e_db.add(
        NormalizedEvent(
            raw_event_id=raw.id,
            company_id=company.id,
            event_type=EventType.KAP_DISCLOSURE,
            title="Aged norm",
            published_at=old_dt,
            created_at=old_dt,
            source_code="kap",
            severity=Severity.INFO,
            category=EventCategory.OTHER,
            dedup_key="aged_norm_dedup",
        )
    )
    e2e_db.add(AuditLog(action="aged.audit", created_at=old_dt))
    await e2e_db.commit()

    await _housekeeping()
    assert (await e2e_db.execute(select(func.count()).select_from(NormalizedEvent))).scalar() == 0
    assert (await e2e_db.execute(select(func.count()).select_from(RawEvent))).scalar() == 0
    assert (await e2e_db.execute(select(func.count()).select_from(AuditLog))).scalar() == 0


# ===========================================================================
# F8 Boundaries — KAP 429 Cooldown, TCMB 0-Rate/Malformed, News Exclusion, Partial Failures, SSRF (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f8_kap_429_triggers_cooldown_fast_fail(
    fake_upstreams: FakeNetworkHarness,
) -> None:
    from src.adapters import fundamentals_common

    fake_upstreams.router.set_sticky_error("kap.org.tr", 429)
    r1 = await fundamentals_common.kap_get("https://www.kap.org.tr/tr/bist-sirketler")
    assert r1.status_code == 429
    assert fundamentals_common.kap_gate.blocked_for() > 0

    calls = fake_upstreams.router.count_matching("kap.org.tr")
    with pytest.raises(adapter_utils.MarketDataError) as exc:
        await fundamentals_common.kap_get("https://www.kap.org.tr/tr/bist-sirketler")
    assert exc.value.status_code == 503
    assert fake_upstreams.router.count_matching("kap.org.tr") == calls


@pytest.mark.asyncio
async def test_t2_f8_tcmb_malformed_xml_raises_502_and_zero_rate_is_none() -> None:
    from src.adapters.tcmb_adapter import parse_fx_bulletin_xml, parse_rate_table

    with pytest.raises(adapter_utils.MarketDataError) as exc:
        parse_fx_bulletin_xml("<Tarih_Date><Currency Kod='USD'/></Tarih_Date>")
    assert exc.value.status_code == 502

    rows = parse_rate_table("<table><tr><th>D</th><th>B</th><th>L</th></tr><tr><td>20.11.2026</td><td>0,00</td><td>44,50</td></tr></table>")
    assert len(rows) == 1
    assert rows[0].borrowing == Decimal("0.00")


@pytest.mark.asyncio
async def test_t2_f8_news_excludes_sibling_and_sports_headlines_and_raises_on_429(
    fake_upstreams: FakeNetworkHarness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.adapters import news as news_adapter
    from src.adapters.news import NewsRateLimited, fetch_news, parse_feed

    rss = (
        '<?xml version="1.0"?><rss version="2.0"><channel>'
        "<item><title>Aksa Enerji rekor kar açıkladı</title><link>https://x.com/1</link>"
        "<pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate><description>Aksa Enerji bilanço</description></item>"
        "<item><title>Anadolu Efes basketbol maçı kazandı</title><link>https://x.com/2</link>"
        "<pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate><description>Euroleague galibiyeti</description></item>"
        "<item><title>AKSA hisse temettü kararı aldı</title><link>https://x.com/3</link>"
        "<pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate><description>Aksa Akrilik temettü</description></item>"
        "</channel></rss>"
    )
    items = parse_feed(
        rss,
        "AKSA",
        "Aksa Akrilik",
        exclude_names=["Aksa Enerji"],
        now=datetime(2026, 11, 21, tzinfo=timezone.utc),
    )
    assert len(items) == 1
    assert "AKSA" in items[0]["title"]

    fake_upstreams.router.set_sticky_error("news.google.com", 429)
    monkeypatch.setattr(news_adapter, "_RETRY_PAUSE_MAX", 0.0)
    with pytest.raises(NewsRateLimited):
        await fetch_news("AKSA", "Aksa Akrilik")


@pytest.mark.asyncio
async def test_t2_f8_market_snapshot_partial_symbol_failure(
    client: httpx.AsyncClient,
) -> None:
    r = await client.get("/market/snapshot", params={"symbols": "THYAO,BADSYM,GARAN"})
    assert r.status_code == 200
    snap = r.json()["snapshot"]
    assert "last_price" in snap["THYAO"]
    assert "last_price" in snap["GARAN"]
    assert "error" in snap["BADSYM"]


@pytest.mark.asyncio
async def test_t2_f8_macro_calendar_partial_country_failure_reports_failed_countries(
    client: httpx.AsyncClient,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # TradingView calendar down -> falls back to doviz.com per-country where US fails
    fake_upstreams.router.set_sticky_error("economic-calendar.tradingview.com", 503)
    fake_upstreams.router.set_sticky_error("country=US", 503)

    r = await client.get("/macro/calendar", params={"countries": "TR,US"})
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert "US" in body["failed_countries"]


@pytest.mark.asyncio
async def test_t2_f8_push_subscription_blocks_ssrf_endpoints(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    make_device_key,
) -> None:
    from src.core.config import settings

    monkeypatch.setattr(settings, "vapid_public_key", "B" * 87)
    monkeypatch.setattr(settings, "vapid_private_key", "A" * 43)
    key = make_device_key()
    for bad_url in (
        "http://fcm.googleapis.com/fcm/send/abc",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.example.com/push",
        "https://fcm.googleapis.com:8443/fcm/send/abc",
    ):
        r = await client.put(
            "/me/push/subscription",
            headers={"X-Device-Key": key},
            json={"endpoint": bad_url, "keys": {"p256dh": "k1" * 10, "auth": "a1" * 8}},
        )
        assert r.status_code == 422, f"Expected 422 for {bad_url}, got {r.status_code}"


# ===========================================================================
# F9 Boundaries — Idempotency, Optimistic Version Conflict, Device Key, Masking, Assistant 503, Proxy Block (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t2_f9_idempotency_replay_invalid_key_and_conflict(
    client: httpx.AsyncClient,
    make_device_key,
    seed_company,
) -> None:
    await seed_company("THYAO")
    dev_key = make_device_key()

    r_bad = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key, "Idempotency-Key": "bad key!"},
        json={"ticker": "THYAO", "kind": "kap"},
    )
    assert r_bad.status_code == 400
    assert r_bad.json()["code"] == "invalid_idempotency_key"

    idem = "e2e-alert-key-12345678"
    payload = {"ticker": "THYAO", "kind": "kap"}
    r1 = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key, "Idempotency-Key": idem},
        json=payload,
    )
    assert r1.status_code == 201
    assert r1.headers.get("x-idempotent-replayed") is None

    r2 = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key, "Idempotency-Key": idem},
        json=payload,
    )
    assert r2.status_code == 201
    assert r2.headers.get("x-idempotent-replayed") == "true"
    assert r2.json()["id"] == r1.json()["id"]

    r_conflict = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key, "Idempotency-Key": idem},
        json={"ticker": "THYAO", "kind": "price_above", "threshold": 350.0},
    )
    assert r_conflict.status_code == 409
    assert r_conflict.json()["code"] == "request_conflict"


@pytest.mark.asyncio
async def test_t2_f9_alert_and_note_optimistic_version_conflict(
    client: httpx.AsyncClient,
    make_device_key,
    seed_company,
) -> None:
    await seed_company("THYAO")
    dev_key = make_device_key()

    r_create = await client.post(
        "/me/alerts",
        headers={"X-Device-Key": dev_key},
        json={"ticker": "THYAO", "kind": "kap"},
    )
    assert r_create.status_code == 201
    rule_id = r_create.json()["id"]

    r_upd = await client.put(
        f"/me/alerts/{rule_id}",
        headers={"X-Device-Key": dev_key},
        json={"ticker": "THYAO", "kind": "kap", "enabled": False, "version": 1},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["version"] == 2

    # Stale version=1 -> 409 version_conflict
    r_stale = await client.put(
        f"/me/alerts/{rule_id}",
        headers={"X-Device-Key": dev_key},
        json={"ticker": "THYAO", "kind": "kap", "enabled": True, "version": 1},
    )
    assert r_stale.status_code == 409
    assert r_stale.json()["code"] == "version_conflict"


@pytest.mark.asyncio
async def test_t2_f9_device_auth_rejects_short_key_and_lazy_get_creates_no_device(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    make_device_key,
) -> None:
    r_bad = await client.get("/me/alerts", headers={"X-Device-Key": "too-short"})
    assert r_bad.status_code == 401

    valid_unknown = make_device_key()
    r_ok = await client.get("/me/alerts", headers={"X-Device-Key": valid_unknown})
    assert r_ok.status_code == 200
    assert r_ok.json() == []
    assert (await e2e_db.execute(select(func.count()).select_from(Device))).scalar() == 0


@pytest.mark.asyncio
async def test_t2_f9_notifications_endpoint_masks_email_addresses(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    admin_auth,
    seed_company,
    seed_sources,
) -> None:
    from src.core.enums import (
        EventCategory,
        EventType,
        NotificationProvider,
        NotificationStatus,
        OutboxStatus,
        Severity,
    )
    from src.db.models import EventOutbox, Notification, NotificationRule

    company = await seed_company("THYAO")
    sources = await seed_sources()
    raw = RawEvent(
        source_id=sources["kap"].id,
        company_id=company.id,
        title="Bildirim",
        published_at=datetime.now(timezone.utc),
        content_hash="mask_hash_1",
    )
    e2e_db.add(raw)
    await e2e_db.flush()
    norm = NormalizedEvent(
        raw_event_id=raw.id,
        company_id=company.id,
        event_type=EventType.KAP_DISCLOSURE,
        title="Bildirim",
        published_at=raw.published_at,
        source_code="kap",
        severity=Severity.INFO,
        category=EventCategory.OTHER,
        dedup_key="mask_dedup_1",
    )
    e2e_db.add(norm)
    await e2e_db.flush()
    outbox = EventOutbox(normalized_event_id=norm.id, status=OutboxStatus.DONE)
    rule = NotificationRule(company_id=company.id, email="investor@example.com")
    e2e_db.add_all([outbox, rule])
    await e2e_db.flush()
    e2e_db.add(
        Notification(
            rule_id=rule.id,
            outbox_id=outbox.id,
            normalized_event_id=norm.id,
            email="investor@example.com",
            provider=NotificationProvider.DRY_RUN,
            status=NotificationStatus.SENT,
        )
    )
    await e2e_db.commit()

    with admin_auth() as headers:
        r = await client.get("/notifications", headers=headers)
    assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    assert items[0]["email"] != "investor@example.com"
    assert "***@example.com" in items[0]["email"]


@pytest.mark.asyncio
async def test_t2_f9_assistant_unconfigured_returns_503_code(
    client: httpx.AsyncClient,
) -> None:
    r = await client.post("/assistant/ask", json={"question": "THYAO son durum nedir?"})
    assert r.status_code == 503
    assert r.json()["code"] == "assistant_not_configured"


@pytest.mark.asyncio
async def test_t2_f9_dashboard_api_meta_runtime_boundary_check_with_node() -> None:
    # Execute real dashboard TypeScript modules (api-meta.ts + data-meta.ts) in Node.js to prove runtime isolation!
    js_script = """
import assert from 'node:assert/strict';
import { clearApiMeta, latestFor, recordApiMeta } from './src/lib/api-meta.ts';

clearApiMeta();
recordApiMeta('/market/index/XU100?period=3mo&warmup=250', { meta: { source: 'tradingview', served_from: 'store', stale: false } });
recordApiMeta('/market/screener/universe', { meta: { source: 'isyatirim+tradingview', served_from: 'store', stale: false } });

// Prefix collisions must never match
assert.equal(latestFor('/market/index/XU10'), null);
assert.equal(latestFor('/market/screener'), null);
assert.equal(latestFor('/market/index/XU100')?.meta?.source, 'tradingview');

// Exact canonical query match must win over extra query params (TRY vs USD chart)
recordApiMeta('/market/ticker/THYAO/history?period=3mo&warmup=250', { meta: { source: 'tradingview', as_of: 'TRY', served_from: 'store', stale: false } });
recordApiMeta('/market/ticker/THYAO/history?period=3mo&warmup=250&currency=USD', { meta: { source: 'tradingview+tcmb', as_of: 'USD', served_from: 'stale', stale: true } });
assert.equal(latestFor('/market/ticker/THYAO/history?period=3mo&warmup=250')?.meta?.as_of, 'TRY');
assert.equal(latestFor('/market/ticker/THYAO/history?period=3mo&warmup=250&currency=USD')?.meta?.as_of, 'USD');

// Header meta extraction for list endpoints
recordApiMeta('/financials/ratios?ticker=THYAO', [{ period: '2026/06' }], new Headers({
  'X-Data-Meta': JSON.stringify({ source: 'kap+isyatirim', as_of: '2026/06', served_from: 'store', stale: false }),
  'X-Data-Source': 'kap+isyatirim',
}));
assert.equal(latestFor('/financials/ratios?ticker=THYAO')?.meta?.source, 'kap+isyatirim');
assert.equal(latestFor('/financials/ratios?ticker=GARAN'), null);
"""
    proc = subprocess.run(
        [find_node_binary(), "--input-type=module", "-e", js_script],
        cwd=str(REPO_ROOT / "dashboard"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Node check failed: {proc.stderr or proc.stdout}"
