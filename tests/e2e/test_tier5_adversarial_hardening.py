"""Tier 5 E2E Adversarial Regression & Hardening Tests.

Targets high-risk failure modes across Milestones M1–M4:
1. Advisory `source_lock` isolation on NullPool `lock_engine` + leak-free release on exception/cancellation.
2. Persistent manifest (`fundamentals.statements:*`, `reference.company:*`) `expires_at IS NULL` + purge immunity + bounded batching.
3. Single-currency `/macro/fx/USD` write-through must NOT hijack `/macro/fx-bulletin` (partial-date guard).
4. `PartitionedTTLCache` protects `core_reference` keys under `search_screener` eviction flood.
5. Assistant tools (`get_macro_overview`, `get_technical_summary`, `get_economic_calendar`) store-first stale resilience without duplicate live calls.
6. End-to-end ASGI -> Next.js proxy (`route.ts`) -> `data-meta.ts` / `api-meta.ts` runtime header/CORS/security parity in Node.js.
7. Cross-layer timeout & DB index invariants (`statement_timeout < command_timeout`, `fundamentals_live < proxy < client`, migration 027 indexes).
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import inspect, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.adapters import utils as adapter_utils
from src.core.config import settings
from src.db.models import DataSnapshot, FxBulletin
from tests.e2e.conftest import FakeNetworkHarness, age_dt, find_node_binary

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_t5_01_lock_engine_isolation_and_release_on_error_or_cancellation(
    e2e_engine_and_schema: tuple[AsyncEngine, str],
) -> None:
    """Adversarial: source_lock uses dedicated NullPool lock_engine, blocks concurrent holder, and never leaks locks on error or CancelledError."""
    from sqlalchemy.pool import NullPool

    import src.db.session as db_session
    from src.services import ingestion

    assert isinstance(db_session.lock_engine.pool, NullPool)
    assert ingestion.lock_engine is db_session.lock_engine
    assert db_session.lock_engine is not db_session.engine

    lock_name = "e2e.tier5.adversarial.lock"

    # 1) Mutual exclusion while held
    async with ingestion.source_lock(lock_name) as first_acquired:
        assert first_acquired is True
        async with ingestion.source_lock(lock_name) as second_acquired:
            assert second_acquired is False

    # 2) Exception inside critical section releases advisory lock cleanly
    with pytest.raises(RuntimeError, match="boom"):
        async with ingestion.source_lock(lock_name) as acquired:
            assert acquired is True
            raise RuntimeError("boom")

    async with ingestion.source_lock(lock_name) as reacquired:
        assert reacquired is True

    # 3) Task cancellation while holding lock releases/invalidates cleanly so next caller acquires immediately
    entered = asyncio.Event()

    async def _hold_forever() -> None:
        async with ingestion.source_lock(lock_name) as acquired:
            assert acquired is True
            entered.set()
            await asyncio.sleep(60)

    holder = asyncio.create_task(_hold_forever())
    await entered.wait()
    holder.cancel()
    with pytest.raises(asyncio.CancelledError):
        await holder

    async with ingestion.source_lock(lock_name) as after_cancel:
        assert after_cancel is True


@pytest.mark.asyncio
async def test_t5_02_manifests_persist_null_expires_and_survive_bounded_housekeeping(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
    monkeypatch: pytest.MonkeyPatch,
    seed_company,
) -> None:
    """Adversarial: real fundamentals + reference manifests keep expires_at=None and survive aggressive retention purges, while transient snapshots purge in bounded batches."""
    from src.services import fundamentals_service as fs
    from src.workers import quality_worker, reference_worker

    company = await seed_company("THYAO")
    company.reference_updated_at = None
    await e2e_db.commit()

    # 1) Real balance-sheet refresh writes fundamentals.statements:THYAO manifest with expires_at=None
    r = await client.get("/fundamentals/THYAO/balance-sheet")
    assert r.status_code == 200
    pending = list(fs._state.refresh_tasks.values())
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)

    # 2) Real reference_worker tick writes reference.company:THYAO marker with expires_at=None
    fake_upstreams.borsapy_error = RuntimeError("outage")
    await reference_worker.refresh_tick(stop=asyncio.Event(), retry_after={})

    fund_manifest = await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO")
    ref_manifest = await e2e_db.get(DataSnapshot, "reference.company:THYAO")
    assert fund_manifest is not None and fund_manifest.expires_at is None
    assert ref_manifest is not None and ref_manifest.expires_at is None

    # 3) Age BOTH manifests by 500 days + add a legacy manifest with expired expires_at + 7 expired transient snapshots
    ancient = age_dt(24 * 500)
    await e2e_db.execute(
        update(DataSnapshot)
        .where(DataSnapshot.key.in_(["fundamentals.statements:THYAO", "reference.company:THYAO"]))
        .values(fetched_at=ancient)
    )
    e2e_db.add(
        DataSnapshot(
            key="fundamentals.statements:LEGACY",
            kind="fundamentals.refresh",
            payload={"version": 1, "ticker": "LEGACY"},
            fetched_at=ancient,
            expires_at=ancient,
        )
    )
    for i in range(7):
        e2e_db.add(
            DataSnapshot(
                key=f"transient.t5:{i}",
                kind="transient",
                payload={"i": i},
                fetched_at=ancient,
                expires_at=ancient,
            )
        )
    await e2e_db.commit()

    # 4) Cap housekeeping to batch_size=2, max_batches=2 -> purges at most 4 transient rows, leaving 3 + all 3 manifests intact
    monkeypatch.setattr(settings, "quality_housekeeping_batch_size", 2)
    monkeypatch.setattr(settings, "quality_housekeeping_max_batches", 2)
    res1 = await quality_worker._housekeeping()
    assert res1["snapshots"] == 4

    e2e_db.expire_all()
    assert await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO") is not None
    assert await e2e_db.get(DataSnapshot, "reference.company:THYAO") is not None
    assert await e2e_db.get(DataSnapshot, "fundamentals.statements:LEGACY") is not None
    rem1 = (
        await e2e_db.execute(select(DataSnapshot.key).where(DataSnapshot.key.startswith("transient.t5:")))
    ).scalars().all()
    assert len(rem1) == 3

    # 5) Second housekeeping pass finishes remaining 3 transient rows; all 3 manifests STILL survive
    res2 = await quality_worker._housekeeping()
    assert res2["snapshots"] == 3
    e2e_db.expire_all()
    assert await e2e_db.get(DataSnapshot, "fundamentals.statements:THYAO") is not None
    assert await e2e_db.get(DataSnapshot, "reference.company:THYAO") is not None
    assert await e2e_db.get(DataSnapshot, "fundamentals.statements:LEGACY") is not None
    rem2 = (
        await e2e_db.execute(select(DataSnapshot.key).where(DataSnapshot.key.startswith("transient.t5:")))
    ).scalars().all()
    assert rem2 == []


@pytest.mark.asyncio
async def test_t5_03_single_currency_fx_write_through_does_not_hijack_fx_bulletin(
    client: httpx.AsyncClient,
    e2e_db: AsyncSession,
    fake_upstreams: FakeNetworkHarness,
) -> None:
    """Adversarial: a 1-currency write-through for today must never trick /macro/fx-bulletin into serving a 1-row store bulletin."""
    now = datetime.now(timezone.utc)
    prev_day = date(2026, 11, 19)
    today = date(2026, 11, 20)

    # Seed full 5-currency bulletin for yesterday + ONLY USD for today
    for code, rate in (("USD", 34.4), ("EUR", 37.1), ("GBP", 43.7), ("CHF", 38.9), ("JPY", 0.224)):
        e2e_db.add(
            FxBulletin(
                bulletin_date=prev_day,
                currency=code,
                quoted_unit=100 if code == "JPY" else 1,
                forex_buying=rate - 0.05,
                forex_selling=rate,
                source="tcmb",
                fetched_at=now,
            )
        )
    e2e_db.add(
        FxBulletin(
            bulletin_date=today,
            currency="USD",
            quoted_unit=1,
            forex_buying=34.45,
            forex_selling=34.50,
            source="tcmb",
            fetched_at=now,
        )
    )
    await e2e_db.commit()

    # 1) When TCMB is down, /macro/fx-bulletin falls back to yesterday's FULL 5-currency bulletin (stale=True), NOT today's 1-row partial!
    fake_upstreams.router.set_sticky_error("tcmb.gov.tr", 503)
    r_stale = await client.get("/macro/fx-bulletin")
    assert r_stale.status_code == 200
    body_stale = r_stale.json()
    assert body_stale["meta"]["served_from"] == "stale"
    assert body_stale["meta"]["stale"] is True
    assert body_stale["date"] == prev_day.isoformat()
    assert len(body_stale["rates"]) == 5

    # 2) When TCMB recovers, /macro/fx-bulletin fetches full live bulletin (served_from="live") and writes all currencies through
    fake_upstreams.router.clear_sticky()
    adapter_utils.adapter_cache.clear()
    r_live = await client.get("/macro/fx-bulletin")
    assert r_live.status_code == 200
    body_live = r_live.json()
    assert body_live["meta"]["served_from"] == "live"
    assert len(body_live["rates"]) >= 5


@pytest.mark.asyncio
async def test_t5_04_partitioned_cache_protects_core_reference_under_search_flood() -> None:
    """Adversarial: flooding search/screener partition must never evict core_reference keys."""
    from src.adapters.utils import PartitionedTTLCache

    cache = PartitionedTTLCache(partition_limits={"core_reference": 4, "search_screener": 8, "default": 8})
    cache.set("kap_directory:_get_kap_directory", {"THYAO": "1107"}, 3600)
    cache.set("bist_index_file:fetch_index_file", {"XU100": ["THYAO"]}, 3600)
    cache.set("companies_list:list_companies", [{"symbol": "THYAO"}], 3600)

    # Flood search_screener partition far past its capacity
    for i in range(100):
        cache.set(f"market_search:search_bist:q{i}", {"results": [i]}, 300)
        cache.set(f"market_scanner:scan:{i}", {"results": [i]}, 300)

    assert cache.get("kap_directory:_get_kap_directory") == (True, {"THYAO": "1107"})
    assert cache.get("bist_index_file:fetch_index_file") == (True, {"XU100": ["THYAO"]})
    assert cache.get("companies_list:list_companies") == (True, [{"symbol": "THYAO"}])
    assert cache.partition_sizes()["search_screener"] <= 8


@pytest.mark.asyncio
async def test_t5_05_assistant_tools_stale_snapshot_resilience_and_single_live_attempt(
    e2e_engine_and_schema: tuple[AsyncEngine, str],
    fake_upstreams: FakeNetworkHarness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Adversarial: assistant tools survive full upstream outage via PG snapshots and never double-call failing live macro endpoints."""
    from src.adapters import technical
    from src.db.session import async_session_factory
    from src.services import macro_service
    from src.services.assistant import tools as assistant_tools
    from src.services.assistant.citations import CitationRegistry

    ctx = assistant_tools.ToolContext(
        registry=CitationRegistry(),
        session_factory=async_session_factory,
        today=date(2026, 11, 20),
    )

    # Prime snapshots while upstreams are healthy
    m1 = await assistant_tools.run_tool("get_macro_overview", "{}", ctx)
    assert m1.get("markets") and len(m1["markets"]["instruments"]) > 0
    t1 = await assistant_tools.run_tool("get_technical_summary", '{"ticker": "THYAO"}', ctx)
    assert t1.get("summary") and t1["summary"]["recommendation"] is not None

    # Now take ALL upstreams down, expire snapshot TTLs, and count live macro attempts
    policy_attempts = 0
    orig_policy = assistant_tools.get_policy_rate

    async def counting_policy() -> dict[str, Any]:
        nonlocal policy_attempts
        policy_attempts += 1
        return await orig_policy()

    monkeypatch.setattr(assistant_tools, "get_policy_rate", counting_policy)
    monkeypatch.setattr(technical, "TTL_TECHNICAL", 0)
    monkeypatch.setattr(macro_service.markets_adapter, "TTL_MARKET_SNAPSHOT", 0)
    adapter_utils.adapter_cache.clear()
    fake_upstreams.set_all_upstreams_down(503)

    # Age macro_series so policy_rate tries live once -> falls back to stale DB row cleanly
    async with async_session_factory() as s:
        await s.execute(text("UPDATE macro_series SET fetched_at = fetched_at - INTERVAL '48 hours'"))
        await s.execute(text("UPDATE data_snapshots SET fetched_at = fetched_at - INTERVAL '48 hours'"))
        await s.commit()

    m2 = await assistant_tools.run_tool("get_macro_overview", "{}", ctx)
    assert m2.get("markets") and len(m2["markets"]["instruments"]) > 0
    assert policy_attempts == 1, f"Expected single live fallback attempt for policy_rate, got {policy_attempts}"

    t2 = await assistant_tools.run_tool("get_technical_summary", '{"ticker": "THYAO"}', ctx)
    assert t2.get("summary") and t2["summary"]["recommendation"] is not None


@pytest.mark.asyncio
async def test_t5_06_live_asgi_through_nextjs_proxy_route_to_api_meta_runtime_parity(
    client: httpx.AsyncClient,
    seed_company,
) -> None:
    """Adversarial: pipe real ASGI /financials & /prices responses (with hostile hop-by-hop Connection headers) through actual Next.js route.ts GET handler and dashboard api-meta.ts in Node.js."""
    await seed_company("THYAO")

    r_fin = await client.get("/financials", params={"ticker": "THYAO"}, headers={"Origin": "http://localhost:3000"})
    r_prices = await client.get("/prices", params={"ticker": "THYAO"}, headers={"Origin": "http://localhost:3000"})
    assert r_fin.status_code == 200 and r_prices.status_code == 200

    # Verify CORS expose headers on live ASGI responses
    exposed = {h.strip().lower() for h in r_fin.headers.get("access-control-expose-headers", "").split(",") if h.strip()}
    for required in (
        "x-data-meta",
        "x-data-source",
        "x-data-served-from",
        "x-data-stale",
        "x-data-as-of",
        "x-data-delay-seconds",
        "x-idempotent-replayed",
    ):
        assert required in exposed, f"Missing CORS exposed header {required!r}"

    # Inject adversarial hop-by-hop + sensitive headers on top of real ASGI headers and run real Next.js proxy GET()
    fin_headers = dict(r_fin.headers)
    fin_headers["connection"] = "keep-alive, x-data-meta, x-data-source, x-idempotent-replayed, x-evil-hop"
    fin_headers["x-evil-hop"] = "strip-me"
    fin_headers["x-idempotent-replayed"] = "true"
    fin_headers["set-cookie"] = "sid=secret"
    fin_headers["server"] = "uvicorn"

    node_script = f"""
import assert from 'node:assert/strict';
import {{ GET }} from './src/app/api/[...path]/route.ts';
import {{ clearApiMeta, latestFor, recordApiMeta }} from './src/lib/api-meta.ts';

process.env.API_URL = 'http://backend.internal:8000';
const asgiBody = {json.dumps(r_fin.text)};
const asgiHeaders = {json.dumps(fin_headers)};
let capturedReqHeaders = null;

globalThis.fetch = async (_input, init) => {{
  capturedReqHeaders = new Headers(init?.headers);
  return new Response(asgiBody, {{ status: 200, headers: asgiHeaders }});
}};

const url = new URL('/api/financials?ticker=THYAO', 'https://dashboard.example.com');
const req = Object.assign(
  new Request(url, {{
    method: 'GET',
    headers: {{
      'x-device-key': 'dev-key-1',
      'x-admin-key': 'must-be-stripped',
      authorization: 'Bearer must-be-stripped',
      cookie: 'session=must-be-stripped',
    }},
  }}),
  {{ nextUrl: url }},
);

const proxied = await GET(req, {{ params: Promise.resolve({{ path: ['financials'] }}) }});
assert.equal(proxied.status, 200);
assert.equal(capturedReqHeaders.get('x-device-key'), 'dev-key-1');
assert.equal(capturedReqHeaders.get('x-admin-key'), null);
assert.equal(capturedReqHeaders.get('authorization'), null);
assert.equal(capturedReqHeaders.get('cookie'), null);

// Preserved data/idempotency headers survive even hostile Connection hop-by-hop listing
assert.ok(proxied.headers.get('x-data-meta'));
assert.ok(proxied.headers.get('x-data-source'));
assert.equal(proxied.headers.get('x-idempotent-replayed'), 'true');
assert.equal(proxied.headers.get('x-evil-hop'), null);
assert.equal(proxied.headers.get('set-cookie'), null);
assert.equal(proxied.headers.get('server'), null);

const payload = await proxied.json();
assert.ok(Array.isArray(payload) && payload.length > 0);
clearApiMeta();
recordApiMeta('/financials?ticker=THYAO', payload, proxied.headers);
const recorded = latestFor('/financials?ticker=THYAO')?.meta;
assert.ok(recorded && recorded.source && ['live', 'store', 'stale'].includes(recorded.served_from));
assert.equal(latestFor('/financials?ticker=THY'), null);
"""
    proc = subprocess.run(
        [find_node_binary(), "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON", "--input-type=module", "-e", node_script],
        cwd=str(REPO_ROOT / "dashboard"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Proxy->client runtime parity failed:\n{proc.stderr}\n{proc.stdout}"


@pytest.mark.asyncio
async def test_t5_07_cross_layer_timeouts_and_hot_path_indexes_verified(
    e2e_engine_and_schema: tuple[AsyncEngine, str],
) -> None:
    """Adversarial: verify DB timeout ordering, API<Proxy<Client timeout ordering, and migration 027 indexes on real PostgreSQL."""
    engine, schema = e2e_engine_and_schema

    # 1) DB timeouts: statement_timeout (ms) < command_timeout (s * 1000)
    assert 0 < settings.db_statement_timeout_ms < settings.db_command_timeout_seconds * 1000

    # 2) Fundamentals live timeout <= 22s < proxy UPSTREAM_TIMEOUT_MS (30s) < client REQUEST_TIMEOUT_MS (35s)
    node_check = f"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {{ REQUEST_TIMEOUT_MS }} from './src/lib/api.ts';

const routeSrc = fs.readFileSync('./src/app/api/[...path]/route.ts', 'utf8');
const proxyMs = Number(routeSrc.match(/const\\s+UPSTREAM_TIMEOUT_MS\\s*=\\s*([0-9_]+)/)[1].replace(/_/g, ''));
assert.ok({settings.fundamentals_live_timeout_seconds} <= 22.0);
assert.ok({settings.fundamentals_live_timeout_seconds} * 1000 < proxyMs);
assert.ok(proxyMs >= 30_000);
assert.ok(proxyMs < REQUEST_TIMEOUT_MS);
assert.ok(REQUEST_TIMEOUT_MS >= 35_000);
"""
    proc = subprocess.run(
        [find_node_binary(), "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON", "--input-type=module", "-e", node_check],
        cwd=str(REPO_ROOT / "dashboard"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Timeout invariant check failed:\n{proc.stderr}\n{proc.stdout}"

    # 3) All 3 hot-path indexes from migration 027 exist on the real PostgreSQL schema
    def _inspect_indexes(sync_conn: Any) -> dict[str, set[str]]:
        insp = inspect(sync_conn)
        return {
            table: {idx["name"] for idx in insp.get_indexes(table, schema=schema) if idx.get("name")}
            for table in ("price_bars", "data_quality_checks", "financial_statements")
        }

    async with engine.connect() as conn:
        indexes = await conn.run_sync(_inspect_indexes)

    assert "ix_price_bars_interval_date" in indexes["price_bars"]
    assert "ix_data_quality_checks_name_subject_time" in indexes["data_quality_checks"]
    assert "ix_financial_statements_fetched_at" in indexes["financial_statements"]
