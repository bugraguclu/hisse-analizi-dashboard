"""Tier 1 E2E Feature Coverage: F8 (Upstream Resilience), F9 (Dashboard Proxy & Client Contracts)."""

from __future__ import annotations

import asyncio
import re
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters import utils as adapter_utils
from src.db.models import FxBulletin
from tests.e2e.conftest import FakeNetworkHarness

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_SRC = REPO_ROOT / "dashboard" / "src"


# ===========================================================================
# F8 — Upstream Resilience (KAP WAF, TCMB Delta/Retry, News, TV/Screener) (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f8_kap_waf_unified_gate_coordinates_403_429_cooldown(
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F6 & M2↔M3): kap.py and fundamentals_common.py share get_http_client() + unified kap_gate
    from src.adapters import fundamentals_common, kap

    fake_upstreams.router.set_sticky_error("kap.org.tr", 403)
    with pytest.raises(kap.KapUnavailableError):
        await kap.fetch_disclosure_list(date(2026, 11, 19), date(2026, 11, 20))

    # Immediately calling fundamentals_common.kap_get MUST fail fast via shared gate without hitting HTTP
    calls_before = fake_upstreams.router.count_matching("kap.org.tr")
    assert fundamentals_common.kap_gate.blocked_for() > 0
    with pytest.raises(adapter_utils.MarketDataError) as exc_info:
        await fundamentals_common.kap_get("https://www.kap.org.tr/tr/bist-sirketler")
    assert exc_info.value.status_code == 503
    assert fake_upstreams.router.count_matching("kap.org.tr") == calls_before


@pytest.mark.asyncio
async def test_t1_f8_tcmb_fx_incremental_delta_fetch_and_retry(
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F7 & M1↔M2/M3): MacroRepository.existing_fx_dates skips already-stored dates
    from src.db.repositories.macro import MacroRepository
    from src.services import macro_service

    today = fake_upstreams.router.tcmb_fx_today_date
    # Pre-seed 4 prior weekday bulletins
    seeded_days: list[date] = []
    cur = today - timedelta(days=1)
    while len(seeded_days) < 4:
        if cur.weekday() < 5:
            seeded_days.append(cur)
            # A full bulletin (several currencies): single-currency days are not "stored".
            for code in ("USD", "EUR", "GBP", "CHF", "JPY"):
                e2e_db.add(
                    FxBulletin(
                        bulletin_date=cur,
                        currency=code,
                        quoted_unit=1,
                        forex_buying=34.3,
                        forex_selling=34.4,
                        source="tcmb",
                    )
                )
        cur -= timedelta(days=1)
    await e2e_db.commit()

    assert hasattr(MacroRepository, "existing_fx_dates"), "MacroRepository.existing_fx_dates contract missing"
    existing = await MacroRepository(e2e_db).existing_fx_dates(min(seeded_days), today)
    assert set(seeded_days).issubset(existing)

    # First today.xml fails once with 503 then succeeds -> verifies retry/backoff on tcmb_adapter
    from tests.e2e.fakes import build_tcmb_fx_xml

    fake_upstreams.router.push_sequence(
        "tcmb.gov.tr/kurlar/today.xml",
        [
            503,
            lambda req: httpx.Response(200, text=build_tcmb_fx_xml(today), request=req),
        ],
    )
    fake_upstreams.router.clear_calls()
    res = await macro_service.ingest_fx(e2e_db, backfill_days=5)
    assert res["errors"] == {}
    # Seeded archive dates should NOT have been re-fetched
    archive_urls = [c["url"] for c in fake_upstreams.router.calls if "/kurlar/20" in c["url"]]
    for d in seeded_days:
        assert not any(f"{d:%d%m%Y}.xml" in u for u in archive_urls)


@pytest.mark.asyncio
async def test_t1_f8_news_propagates_upstream_error_while_worker_isolates_failure(
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    seed_company,
) -> None:
    # Contract (PROJECT.md F9 & M2↔M3): news.fetch_news propagates upstream HTTP errors;
    # news_worker marks total failure as failed (raising for loop backoff) and isolates partial per-company failures.
    from src.adapters import news as news_adapter
    from src.db.models import IngestionRun, NewsArticle
    from src.workers import news_worker

    await seed_company("THYAO", name="Türk Hava Yolları A.O.")
    fake_upstreams.router.set_sticky_error("news.google.com", 503)

    with pytest.raises((httpx.HTTPError, adapter_utils.MarketDataError)):
        await news_adapter.fetch_news("THYAO", "Türk Hava Yolları A.O.")

    # Total outage across all core companies -> IngestionRun(job="news") recorded as failed & raises for backoff
    with pytest.raises(RuntimeError):
        await news_worker._poll_once()
    runs = (await e2e_db.execute(select(IngestionRun).where(IngestionRun.job == "news"))).scalars().all()
    assert len(runs) == 1
    assert runs[0].status == "failed"

    # Partial failure (THYAO 503, GARAN 200) -> worker isolates failing company and saves healthy company's news
    await seed_company("GARAN", name="Garanti BBVA")
    fake_upstreams.router.clear_sticky()
    fake_upstreams.router.set_sticky_error("THYAO", 503)
    added = await news_worker._poll_once()
    assert added > 0
    runs_after = (
        await e2e_db.execute(
            select(IngestionRun).where(IngestionRun.job == "news").order_by(IngestionRun.started_at.desc())
        )
    ).scalars().all()
    assert runs_after[0].status == "partial"
    assert (await e2e_db.execute(select(NewsArticle))).scalars().all()


@pytest.mark.asyncio
async def test_t1_f8_tradingview_scan_and_macro_markets_retry_transient_503(
    client: httpx.AsyncClient,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    # Contract (PROJECT.md F7): tradingview_scan and macro_markets._global_scan retry transient 503
    import json

    from tests.e2e.fakes import build_tv_global_scan_json

    def _ok_scan(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content or b"{}")
        tickers = (body.get("symbols") or {}).get("tickers") or []
        columns = body.get("columns") or ["close", "close[1]", "update_time"]
        return httpx.Response(200, json=build_tv_global_scan_json(tickers, columns), request=req)

    fake_upstreams.router.push_sequence("scanner.tradingview.com/global/scan", [503, _ok_scan])
    r = await client.get("/macro/markets")
    assert r.status_code == 200
    assert len(r.json()["instruments"]) > 0
    assert fake_upstreams.router.count_matching("global/scan") == 2


@pytest.mark.asyncio
async def test_t1_f8_fundamentals_single_flight_caches_and_timeout_budget(
    e2e_db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    seed_company,
) -> None:
    # Contract (PROJECT.md F12 & M3↔M4): single-flight on _cached_reference/_cached_cpi_factors + timeout <= 22s
    from src.core.config import settings
    from src.services import fundamentals_service as fs

    assert settings.fundamentals_live_timeout_seconds <= 22.0, (
        f"fundamentals_live_timeout_seconds={settings.fundamentals_live_timeout_seconds} exceeds 22.0s budget"
    )
    await seed_company("THYAO")

    ref_calls = 0
    cpi_calls = 0

    async def fake_ref(session: AsyncSession) -> dict[str, float]:
        nonlocal ref_calls
        ref_calls += 1
        await asyncio.sleep(0.05)
        return {"2025/06": 1.05}

    async def fake_cpi(session: AsyncSession) -> dict[str, float]:
        nonlocal cpi_calls
        cpi_calls += 1
        await asyncio.sleep(0.05)
        return {"2025/06": 1.10}

    monkeypatch.setattr(fs, "restatement_reference", fake_ref)
    monkeypatch.setattr(fs, "cpi_factors", fake_cpi)

    refs = await asyncio.gather(*(fs._cached_reference(e2e_db) for _ in range(5)))
    cpis = await asyncio.gather(*(fs._cached_cpi_factors(e2e_db) for _ in range(5)))
    assert all(r == {"2025/06": 1.05} for r in refs)
    assert all(c == {"2025/06": 1.10} for c in cpis)
    assert ref_calls == 1, f"Expected single-flight restatement_reference, got {ref_calls} calls"
    assert cpi_calls == 1, f"Expected single-flight cpi_factors, got {cpi_calls} calls"


@pytest.mark.asyncio
async def test_t1_f8_sector_memo_caches_when_as_of_is_none_and_meta_accurate(
    client: httpx.AsyncClient,
    fake_upstreams: FakeNetworkHarness,
    monkeypatch: pytest.MonkeyPatch,
    seed_company,
) -> None:
    # Contract (PROJECT.md F13): sector_service memoizes build_snapshot even when as_of is None,
    # reports accurate served_from/stale meta, and recovers immediately when market returns.
    from src.services import sector_service

    await seed_company("THYAO", sector="Ulaştırma", industry="Havayolları")
    fake_upstreams.router.set_sticky_error("scanner.tradingview.com/turkey/scan", 503)

    build_calls = 0
    orig_build = sector_service.build_snapshot

    def spy_build(*args, **kwargs):
        nonlocal build_calls
        build_calls += 1
        return orig_build(*args, **kwargs)

    monkeypatch.setattr(sector_service, "build_snapshot", spy_build)

    r1 = await client.get("/sectors")
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["meta"]["stale"] is True
    assert b1["meta"]["served_from"] == "stale"
    assert build_calls == 1

    # Second call with as_of=None reuses memoized SectorSnapshot instead of rebuilding
    r2 = await client.get("/sectors")
    assert r2.status_code == 200
    assert r2.json()["meta"]["stale"] is True
    assert build_calls == 1

    # Market recovers -> immediately rebuilds with live market metrics & stale=False
    fake_upstreams.router.clear_sticky()
    r3 = await client.get("/sectors")
    assert r3.status_code == 200
    assert r3.json()["meta"]["served_from"] == "live"
    assert r3.json()["meta"]["stale"] is False
    assert build_calls == 2


# ===========================================================================
# F9 — Dashboard Proxy, Header/Timeout Ordering, api-meta & Component Contracts (6 tests)
# ===========================================================================


@pytest.mark.asyncio
async def test_t1_f9_timeout_ordering_invariant_across_backend_proxy_and_client() -> None:
    # Contract (PROJECT.md M3↔M4 line 83):
    # fundamentals_live_timeout_seconds (<= 22.0s) < UPSTREAM_TIMEOUT_MS (30s) < REQUEST_TIMEOUT_MS (35s)
    from src.core.config import settings

    route_ts = (DASHBOARD_SRC / "app" / "api" / "[...path]" / "route.ts").read_text(encoding="utf-8")
    timing_ts = (DASHBOARD_SRC / "lib" / "timing.ts").read_text(encoding="utf-8")

    proxy_m = re.search(r"UPSTREAM_TIMEOUT_MS\s*=\s*([0-9_]+)", route_ts)
    client_m = re.search(r"requestTimeout:\s*([0-9_]+)", timing_ts)
    assert proxy_m and client_m
    proxy_ms = int(proxy_m.group(1).replace("_", ""))
    client_ms = int(client_m.group(1).replace("_", ""))

    assert settings.fundamentals_live_timeout_seconds <= 22.0
    assert settings.fundamentals_live_timeout_seconds * 1000 < proxy_ms < client_ms
    assert proxy_ms >= 30_000
    assert client_ms >= 35_000


@pytest.mark.asyncio
async def test_t1_f9_dashboard_proxy_allowlist_blocked_paths_and_headers() -> None:
    # Verify route.ts security & forwarding contracts against real backend header set
    route_ts = (DASHBOARD_SRC / "app" / "api" / "[...path]" / "route.ts").read_text(encoding="utf-8")

    # Request allowlist forwards x-device-key & idempotency-key, never x-admin-key / cookie / authorization
    assert '"x-device-key"' in route_ts
    assert '"idempotency-key"' in route_ts
    assert '"x-admin-key"' not in route_ts
    # Blocked paths include admin, notifications, outbox, docs, redoc, openapi.json
    for blocked in ("admin", "notifications", "outbox", "docs|redoc", "openapi\\.json"):
        assert blocked in route_ts
    # Dropped response headers must NOT drop X-Data-* or X-Request-ID or X-Total-Count or X-Idempotent-Replayed
    dropped_block = route_ts.split("DROPPED_RESPONSE_HEADERS", 1)[1].split("];", 1)[0]
    for keep in ("x-data-meta", "x-data-source", "x-request-id", "x-total-count", "x-idempotent-replayed"):
        assert keep not in dropped_block


@pytest.mark.asyncio
async def test_t1_f9_dashboard_api_ts_header_meta_events_page_and_seg() -> None:
    # Contract (PROJECT.md F14): api.ts forwards response headers to recordApiMeta (parsed in data-meta.ts),
    # routes eventsPage through request(), applies seg() consistently, and api-meta.ts avoids prefix collisions.
    api_ts = (DASHBOARD_SRC / "lib" / "api.ts").read_text(encoding="utf-8")
    api_meta_ts = (DASHBOARD_SRC / "lib" / "api-meta.ts").read_text(encoding="utf-8")
    data_meta_ts = (DASHBOARD_SRC / "lib" / "data-meta.ts").read_text(encoding="utf-8")

    # 1) Header meta parsing wired from api.ts -> api-meta.ts -> data-meta.ts
    assert "recordApiMeta(path, payload, res.headers)" in api_ts
    assert "x-data-meta" in data_meta_ts.lower()
    assert "x-data-served-from" in data_meta_ts.lower() and "x-data-source" in data_meta_ts.lower()

    # 2) eventsPage uses request(...) rather than raw apiFetch(...)
    events_section = api_ts.split("eventsPage:", 1)[1].split("eventFacets:", 1)[0]
    assert "request<" in events_section
    assert "apiFetch(" not in events_section

    # 3) seg(ticker) used across ticker endpoints (no bare ${ticker} path interpolation)
    assert re.search(r"/prices\?ticker=\$\{encodeURIComponent|/fundamentals/\$\{seg\(ticker\)\}", api_ts)

    # 4) api-meta.ts latestFor uses exact/parsed path matching instead of bare startsWith(prefix)
    latest_for_block = api_meta_ts.split("export function latestFor", 1)[1].split("const snapshots", 1)[0]
    assert "startsWith(prefix)" not in latest_for_block
    assert "parseApiPath" in latest_for_block and "matchesApiPath" in latest_for_block


@pytest.mark.asyncio
async def test_t1_f9_data_status_component_uses_platform_endpoints_and_matches_api_schema(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    # Contract (PROJECT.md F15): DataStatus.tsx migrates to /data/status + /data/quality
    await seed_company("THYAO")
    r_status = await client.get("/data/status")
    r_quality = await client.get("/data/quality")
    assert r_status.status_code == 200
    assert r_quality.status_code == 200

    status_body = r_status.json()
    assert "status" in status_body and "domains" in status_body
    assert isinstance(r_quality.json(), list)

    data_status_tsx = (DASHBOARD_SRC / "components" / "layout" / "DataStatus.tsx").read_text(encoding="utf-8")
    assert "dataStatus" in data_status_tsx or "/data/status" in data_status_tsx


@pytest.mark.asyncio
async def test_t1_f9_ticker_picker_and_all_companies_endpoint_contract(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    # TickerPicker never gates on a partial list (core-only useCompanies or the universe snapshot):
    # it only rejects symbols that fail the backend ticker format rule.
    await seed_company("THYAO", tracking_tier="core")
    await seed_company("TST01", tracking_tier="universe")

    r_all = await client.get("/market/companies/all")
    assert r_all.status_code == 200
    body = r_all.json()
    assert {"count", "companies", "meta"}.issubset(body.keys())
    assert isinstance(body["companies"], list)

    picker_tsx = (DASHBOARD_SRC / "components" / "widgets" / "TickerPicker.tsx").read_text(encoding="utf-8")
    assert "normalizeTicker" in picker_tsx
    assert "useCompanies(" not in picker_tsx and "useAllCompanies(" not in picker_tsx


@pytest.mark.asyncio
async def test_t1_f9_stock_hooks_non_blocking_and_backend_payload_parity(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    seed_company,
    seed_sources,
) -> None:
    # Contract (PROJECT.md F15): useRatios and useKapItems do not block via `liveQ.isPending || dbQ.isPending`
    # and backend /financials/ratios + /fundamentals/{t}/live-ratios + /events + /fundamentals/{t}/live-news match.
    await seed_company("THYAO")
    await seed_sources()

    r_db_ratios = await client.get("/financials/ratios", params={"ticker": "THYAO"})
    r_live_ratios = await client.get("/fundamentals/THYAO/live-ratios")
    r_events = await client.get("/events", params={"ticker": "THYAO"})
    r_live_news = await client.get("/fundamentals/THYAO/live-news")

    assert r_db_ratios.status_code == 200 and isinstance(r_db_ratios.json(), list)
    assert r_live_ratios.status_code == 200 and "ratios" in r_live_ratios.json()
    assert r_events.status_code == 200 and isinstance(r_events.json(), list)
    assert r_live_news.status_code == 200 and "meta" in r_live_news.json()

    hooks_ts = (DASHBOARD_SRC / "components" / "stock" / "hooks.ts").read_text(encoding="utf-8")
    ratios_fn = hooks_ts.split("export function useRatios", 1)[1].split("export function", 1)[0]
    kap_fn = hooks_ts.split("export function useKapItems", 1)[1].split("export function", 1)[0]
    # Non-blocking invariant: once either query produces data, isPending MUST be false (never bare `a.isPending || b.isPending`)
    assert re.search(r"isPending:\s*data\s*===\s*null\s*&&\s*\(liveQ\.isPending\s*\|\|\s*dbQ\.isPending\)", ratios_fn)
    assert re.search(r"isPending:\s*items\.length\s*===\s*0\s*&&\s*\(dbQ\.isPending\s*\|\|\s*liveQ\.isPending\)", kap_fn)
