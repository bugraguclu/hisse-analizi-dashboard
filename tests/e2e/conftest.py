"""E2E test infrastructure: isolated PostgreSQL DB/schemas, ASGI client, network boundary & state resets."""

from __future__ import annotations

import os
import secrets
import socket
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

# Ensure repo root is on sys.path and test env is configured before importing src.*
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

DEFAULT_E2E_DATABASE_URL = "postgresql+asyncpg://hisse:hisse@localhost:5432/hisse_analizi_e2e"
E2E_DATABASE_URL = os.environ.get("E2E_DATABASE_URL", DEFAULT_E2E_DATABASE_URL)
if os.environ.get("PYTEST_XDIST_WORKER"):
    # Worker locks are database-wide advisory locks: parallel test processes need their own database.
    E2E_DATABASE_URL += f"_{os.environ['PYTEST_XDIST_WORKER']}"

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SKIP_NETWORK_TESTS", "1")

import httpx  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from tests.e2e.fakes import (  # noqa: E402
    DEFAULT_CORE_TICKERS,
    FakeUpstreamRouter,
    build_ohlcv_df,
)

# Safety invariant: E2E suite must NEVER touch hisse_analizi or hisse_analizi_test.
_PARSED_E2E_URL = make_url(E2E_DATABASE_URL)
if _PARSED_E2E_URL.database in ("hisse_analizi", "hisse_analizi_test"):
    raise RuntimeError(
        f"Refusing to run E2E tests against forbidden database {_PARSED_E2E_URL.database!r}. "
        "Target E2E_DATABASE_URL (hisse_analizi_e2e) only."
    )


# ---------------------------------------------------------------------------
# Loopback-Only Socket Guard (enforces SKIP_NETWORK_TESTS=1 isolation)
# ---------------------------------------------------------------------------

_LOOPBACK_HOSTS = frozenset({"", "127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"})


def _is_loopback_address(sock: socket.socket, address: Any) -> bool:
    if sock.family == getattr(socket, "AF_UNIX", -1):
        return True
    if isinstance(address, str):
        return address in _LOOPBACK_HOSTS or address.startswith("/")
    if isinstance(address, tuple) and address:
        host = str(address[0]).strip().lower()
        return host in _LOOPBACK_HOSTS or host.startswith("127.")
    return False


@pytest.fixture(autouse=True)
def _loopback_only_network_guard(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fail immediately if any test attempts a non-loopback external socket connection."""
    orig_connect = socket.socket.connect
    orig_create_connection = socket.create_connection

    def guarded_connect(self: socket.socket, address: Any) -> Any:
        if not _is_loopback_address(self, address):
            raise RuntimeError(f"Unmocked external socket.connect blocked in E2E tests: {address!r}")
        return orig_connect(self, address)

    def guarded_create_connection(address: tuple[str, int], *args: Any, **kwargs: Any) -> socket.socket:
        host = str(address[0]).strip().lower() if address else ""
        if host not in _LOOPBACK_HOSTS and not host.startswith("127."):
            raise RuntimeError(f"Unmocked external socket.create_connection blocked in E2E tests: {address!r}")
        return orig_create_connection(address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    yield


# ---------------------------------------------------------------------------
# In-Process Caches / Breakers / Limiters Reset
# ---------------------------------------------------------------------------


def _reset_in_process_state() -> None:
    from src.adapters import fundamentals_common, fundamentals_statements, kap, tradingview_chart, utils
    from src.api.limiter import limiter
    from src.services import fundamentals_service, market_service, sector_service
    from src.workers import news_worker

    news_worker._polled.clear()  # a company seen before is only asked for the last 3 days
    news_worker._universe_cursor = 0

    utils.adapter_cache.clear()
    utils._inflight_requests.clear()
    utils._http_client = None

    fundamentals_common.kap_gate.loop = None
    fundamentals_common.kap_gate.lock = None
    fundamentals_common.kap_gate.last_request = float("-inf")
    fundamentals_common.kap_gate.blocked_until = float("-inf")
    fundamentals_common.kap_gate.requests = 0

    if hasattr(kap, "reset_state"):
        kap.reset_state()
    if hasattr(kap, "_client"):
        kap._client = None

    fundamentals_statements._isy_failed_until.clear()
    fundamentals_service._reference_cache.update(at=None, value={})
    fundamentals_service._cpi_cache.update(at=None, value={})
    if hasattr(fundamentals_service, "_state"):
        fundamentals_service._state.loop = None
        fundamentals_service._state.isy_semaphore = None
        if hasattr(fundamentals_service._state, "reference_lock"):
            fundamentals_service._state.reference_lock = None
        if hasattr(fundamentals_service._state, "cpi_lock"):
            fundamentals_service._state.cpi_lock = None
        for task_attr in ("refresh_tasks", "recompute_tasks"):
            tasks_map = getattr(fundamentals_service._state, task_attr, None)
            if isinstance(tasks_map, dict):
                for task in list(tasks_map.values()):
                    if hasattr(task, "cancel") and not task.done():
                        task.cancel()
                tasks_map.clear()
        bg_tasks = getattr(fundamentals_service._state, "background_tasks", None)
        if isinstance(bg_tasks, set):
            for task in list(bg_tasks):
                if hasattr(task, "cancel") and not task.done():
                    task.cancel()
            bg_tasks.clear()

    if hasattr(market_service, "reset_store_circuit"):
        market_service.reset_store_circuit()
    else:
        market_service._store_down_until = 0.0
    sector_service._memo = None

    if hasattr(tradingview_chart, "_client"):
        tradingview_chart._client._connection = None
        tradingview_chart._client._retry_at = 0.0

    limiter._storage.reset()
    limiter.enabled = True


# ---------------------------------------------------------------------------
# Fake Network Boundary Harness (HTTP + tradingview_chart + borsapy + yfinance + push)
# ---------------------------------------------------------------------------


class FakeNetworkHarness:
    """Controls mocked external boundaries (HTTP router, chart WS, borsapy, yfinance, WebPush)."""

    def __init__(self, router: FakeUpstreamRouter) -> None:
        self.router = router
        self.chart_error: BaseException | None = None
        self.chart_calls: list[tuple[str, str, str]] = []
        self.borsapy_error: BaseException | None = None
        self.yfinance_error: BaseException | None = None
        self.push_sent: list[dict[str, Any]] = []
        self.push_status: int = 201
        self.screener_rows: list[dict[str, Any]] = [
            {
                "symbol": "THYAO",
                "name": "Türk Hava Yolları",
                "market_cap": 427800.0,
                "pe": 8.4,
                "pb": 1.35,
                "roe": 19.5,
                "net_margin": 14.8,
                "dividend_yield": 2.1,
                "upside_potential": 28.0,
                "recommendation": "AL",
            },
            {
                "symbol": "GARAN",
                "name": "Garanti BBVA",
                "market_cap": 510000.0,
                "pe": 4.9,
                "pb": 1.15,
                "roe": 27.0,
                "net_margin": 24.5,
                "dividend_yield": 3.4,
                "upside_potential": 22.0,
                "recommendation": "AL",
            },
            {
                "symbol": "BIMAS",
                "name": "BİM Mağazalar",
                "market_cap": 310000.0,
                "pe": 14.2,
                "pb": 3.10,
                "roe": 25.0,
                "net_margin": 5.2,
                "dividend_yield": 1.8,
                "upside_potential": 18.0,
                "recommendation": "TUT",
            },
        ]
        self.scanner_rows: list[dict[str, Any]] = [
            {
                "symbol": "THYAO",
                "close": 310.0,
                "change": 1.64,
                "rsi": 27.5,
                "sma20": 302.0,
                "sma50": 298.0,
                "sma200": 275.0,
            },
            {
                "symbol": "GARAN",
                "close": 122.0,
                "change": 0.9,
                "rsi": 28.1,
                "sma20": 119.0,
                "sma50": 115.0,
                "sma200": 102.0,
            },
        ]
        self.search_rows: list[dict[str, Any]] = [
            {"symbol": "THYAO", "description": "TÜRK HAVA YOLLARI A.O.", "exchange": "BIST", "type": "stock"},
            {"symbol": "THYAO2", "description": "THY TEST VARANTI", "exchange": "BIST", "type": "stock"},
        ]

    def set_all_upstreams_down(self, status_code: int = 503) -> None:
        self.router.set_sticky_error("https://", status_code)
        self.chart_error = RuntimeError("TradingView WS unreachable")
        self.borsapy_error = RuntimeError("borsapy upstream unreachable")
        self.yfinance_error = RuntimeError("yfinance upstream unreachable")

    def restore_all_upstreams(self) -> None:
        self.router.clear_sticky()
        self.chart_error = None
        self.borsapy_error = None
        self.yfinance_error = None


@pytest.fixture(autouse=True)
async def fake_upstreams(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeNetworkHarness]:
    """Install deterministic network fakes across httpx, tradingview_chart, borsapy, yfinance, and push."""
    _reset_in_process_state()

    import borsapy as bp
    import borsapy._providers.isin as bp_isin
    import borsapy._providers.isyatirim as bp_isy
    import borsapy._providers.kap as bp_kap
    import yfinance as yf
    from src.adapters import kap, tradingview_chart, utils
    from src.services import push_service

    router = FakeUpstreamRouter()
    harness = FakeNetworkHarness(router)
    mock_transport = httpx.MockTransport(router.handle)
    mock_client = httpx.AsyncClient(transport=mock_transport, follow_redirects=True)

    utils._http_client = mock_client

    async def _noop_close() -> None:
        return None

    monkeypatch.setattr(utils, "close_http_client", _noop_close)

    # Pre-M2 kap.py standalone client support (no-op if M2 unified onto get_http_client)
    if hasattr(kap, "_client"):
        monkeypatch.setattr(kap, "_client", mock_client)
    # Remove sleep wait inside kap / fundamentals_common gates so tests stay fast
    monkeypatch.setattr("src.core.config.settings.fundamentals_kap_min_interval_seconds", 0.0)
    monkeypatch.setattr("src.core.config.settings.reference_company_delay_seconds", 0.0)
    if hasattr(kap, "_MIN_REQUEST_INTERVAL_SECONDS"):
        monkeypatch.setattr(kap, "_MIN_REQUEST_INTERVAL_SECONDS", 0.0)

    # 1) tradingview_chart.get_history stub
    def fake_tv_get_history(
        symbol: str,
        period: str = "1mo",
        interval: str = "1d",
        start: datetime | None = None,
        end: datetime | None = None,
        exchange: str = "BIST",
    ) -> pd.DataFrame:
        harness.chart_calls.append((symbol, period, interval))
        if harness.chart_error is not None:
            raise harness.chart_error
        days = 120 if interval in ("15m", "30m") else 260
        return build_ohlcv_df(days=days, interval=interval)

    monkeypatch.setattr(tradingview_chart, "get_history", fake_tv_get_history)

    # 2) borsapy stubs
    class _FakeTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol.upper()

        def history(self, period: str = "1y", interval: str = "1d", **kwargs: Any) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return build_ohlcv_df(days=120, interval=interval)

        @property
        def analyst_price_targets(self) -> dict[str, Any]:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return {
                "current": 310.0,
                "low": 340.0,
                "high": 450.0,
                "mean": 395.0,
                "median": 390.0,
                "numberOfAnalysts": 12,
            }

        @property
        def recommendations(self) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(
                [{"Period": "0m", "strongBuy": 6, "buy": 4, "hold": 2, "sell": 0, "strongSell": 0}]
            )

        @property
        def earnings_dates(self) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(
                {"Earnings Date": [pd.Timestamp("2026-11-10", tz="Europe/Istanbul")], "EPS Estimate": [12.5]}
            )

        @property
        def dividends(self) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(
                {"Dividends": [4.5]},
                index=pd.DatetimeIndex([pd.Timestamp("2026-05-15", tz="Europe/Istanbul")], name="Date"),
            )

        @property
        def news(self) -> list[dict[str, Any]]:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return [
                {
                    "title": f"{self.symbol} KAP Özel Durum Açıklaması",
                    "link": "https://www.kap.org.tr/tr/Bildirim/1234567",
                    "publisher": "KAP",
                    "providerPublishTime": int(datetime.now(timezone.utc).timestamp()),
                }
            ]

    class _FakeIndex:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol.upper()

        @property
        def info(self) -> dict[str, Any]:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return {
                "symbol": self.symbol,
                "last": 9850.0,
                "open": 9800.0,
                "high": 9900.0,
                "low": 9780.0,
                "close": 9850.0,
                "prev_close": 9790.0,
                "change": 60.0,
                "change_percent": 0.61,
            }

        @property
        def component_symbols(self) -> list[str]:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return list(DEFAULT_CORE_TICKERS)

    class _FakeTCMB:
        def history(self, rate_type: str = "policy") -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            idx = pd.DatetimeIndex(
                [pd.Timestamp("2025-01-23"), pd.Timestamp("2025-03-20"), pd.Timestamp("2026-11-20")],
                name="date",
            )
            if rate_type == "policy":
                data = {"borrowing": [45.0, 42.5, 40.0], "lending": [45.0, 42.5, 40.0]}
            elif rate_type == "overnight":
                data = {"borrowing": [43.5, 41.0, 38.5], "lending": [46.5, 44.0, 41.5]}
            else:
                data = {"borrowing": [0.0, 0.0, 0.0], "lending": [49.5, 47.0, 44.5]}
            return pd.DataFrame(data, index=idx)

    class _FakeInflation:
        @property
        def tufe(self) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(
                [
                    {
                        "Date": pd.Timestamp("2026-10-01"),
                        "YearMonth": "10-2026",
                        "YearlyInflation": 41.20,
                        "MonthlyInflation": 2.15,
                    },
                    {
                        "Date": pd.Timestamp("2026-09-01"),
                        "YearMonth": "09-2026",
                        "YearlyInflation": 42.50,
                        "MonthlyInflation": 2.30,
                    },
                ]
            )

        @property
        def ufe(self) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(
                [
                    {
                        "Date": pd.Timestamp("2026-10-01"),
                        "YearMonth": "10-2026",
                        "YearlyInflation": 32.10,
                        "MonthlyInflation": 1.75,
                    }
                ]
            )

    class _FakeFX:
        def __init__(self, currency: str) -> None:
            self.currency = currency.upper()

        @property
        def info(self) -> dict[str, Any]:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return {"symbol": f"{self.currency}TRY", "last": 34.55, "change_percent": 0.25}

        def history(self, period: str = "1mo") -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            idx = pd.DatetimeIndex([pd.Timestamp("2026-11-19"), pd.Timestamp("2026-11-20")], name="Date")
            return pd.DataFrame({"Close": [34.45, 34.55]}, index=idx)

    class _FakeScreener:
        TEMPLATES = (
            "small_cap", "mid_cap", "large_cap", "high_dividend", "high_upside", "low_upside",
            "high_volume", "low_volume", "buy_recommendation", "sell_recommendation",
            "high_net_margin", "high_return", "low_pe", "high_roe", "high_foreign_ownership",
        )

        def add_filter(self, *args: Any, **kwargs: Any) -> _FakeScreener:
            return self

        def set_recommendation(self, *args: Any, **kwargs: Any) -> _FakeScreener:
            return self

        def run(self) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(harness.screener_rows)

    class _FakeTechnicalScanner:
        def __init__(self) -> None:
            self.symbols: list[str] = list(DEFAULT_CORE_TICKERS)

        def set_universe(self, universe: str) -> _FakeTechnicalScanner:
            return self

        def add_condition(self, *args: Any, **kwargs: Any) -> _FakeTechnicalScanner:
            return self

        def add_column(self, *args: Any, **kwargs: Any) -> _FakeTechnicalScanner:
            return self

        def run(self, limit: int = 100) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(harness.scanner_rows[:limit])

    class _FakeIsinProvider:
        def get_isin(self, ticker: str) -> str:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return f"TRA{ticker[:5].upper():<5}".replace(" ", "X") + "91M5"

    class _FakeIsyatirimProvider:
        def get_company_metrics(self, symbol: str) -> dict[str, Any]:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return {
                "symbol": symbol,
                "market_cap": 427_800_000_000.0,
                "pe": 8.4,
                "pb": 1.35,
                "free_float": 50.2,
                "foreign_ratio": 34.5,
            }

        def get_major_holders(self, ticker: str) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame([{"holder": "Türkiye Varlık Fonu", "share": 49.12}])

        def get_capital_increases(self, ticker: str) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame()

        def get_dividends(self, ticker: str) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(
                [
                    {
                        "date": "2026-05-15",
                        "gross_rate": 450.0,
                        "net_rate": 382.5,
                        "per_share_gross": 4.5,
                        "per_share_net": 3.825,
                        "total": 6_210_000_000.0,
                    }
                ]
            )

    class _FakeKapProvider:
        def get_company_details(self, ticker: str) -> dict[str, Any]:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return {
                "ticker": ticker,
                "sector": "Ulaştırma",
                "website": f"https://www.{ticker.lower()}.com.tr",
                "summary": f"{ticker} A.O.",
            }

        def get_expected_disclosures(self, ticker: str) -> pd.DataFrame:
            if harness.borsapy_error is not None:
                raise harness.borsapy_error
            return pd.DataFrame(
                [
                    {
                        "subject": "Finansal Rapor",
                        "period": "3 Aylık",
                        "year": 2026,
                        "start": "2026-10-20",
                        "end": "2026-11-10",
                    }
                ]
            )

    def _fake_screen_stocks(**kwargs: Any) -> pd.DataFrame:
        if harness.borsapy_error is not None:
            raise harness.borsapy_error
        return pd.DataFrame(harness.screener_rows)

    def _fake_search(query: str, **kwargs: Any) -> list[dict[str, Any]]:
        if harness.borsapy_error is not None:
            raise harness.borsapy_error
        q = query.upper()
        return [r for r in harness.search_rows if q in r["symbol"] or q in r["description"]]

    monkeypatch.setattr(bp, "Ticker", _FakeTicker)
    monkeypatch.setattr(bp, "Index", _FakeIndex)
    monkeypatch.setattr(bp, "TCMB", _FakeTCMB)
    monkeypatch.setattr(bp, "Inflation", _FakeInflation)
    monkeypatch.setattr(bp, "FX", _FakeFX)
    monkeypatch.setattr(bp, "Screener", _FakeScreener)
    monkeypatch.setattr(bp, "TechnicalScanner", _FakeTechnicalScanner)
    monkeypatch.setattr(bp, "screen_stocks", _fake_screen_stocks)
    monkeypatch.setattr(bp, "search", _fake_search)

    import importlib

    for mod_name, attr_name, fake_obj in (
        ("borsapy.ticker", "Ticker", _FakeTicker),
        ("borsapy.index", "Index", _FakeIndex),
        ("borsapy.tcmb", "TCMB", _FakeTCMB),
        ("borsapy.inflation", "Inflation", _FakeInflation),
        ("borsapy.fx", "FX", _FakeFX),
        ("borsapy.screener", "Screener", _FakeScreener),
        ("borsapy.screener", "screen_stocks", _fake_screen_stocks),
        ("borsapy.scanner", "TechnicalScanner", _FakeTechnicalScanner),
        ("borsapy.search", "search", _fake_search),
    ):
        mod = importlib.import_module(mod_name)
        if hasattr(mod, attr_name):
            monkeypatch.setattr(mod, attr_name, fake_obj)

    monkeypatch.setattr(bp_isin, "get_isin_provider", lambda: _FakeIsinProvider())
    monkeypatch.setattr(bp_isy, "get_isyatirim_provider", lambda: _FakeIsyatirimProvider())
    monkeypatch.setattr(bp_kap, "get_kap_provider", lambda: _FakeKapProvider())

    # 3) yfinance stub
    class _FakeYfTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **kwargs: Any) -> pd.DataFrame:
            if harness.yfinance_error is not None:
                raise harness.yfinance_error
            return build_ohlcv_df(days=60)

        @property
        def info(self) -> dict[str, Any]:
            if harness.yfinance_error is not None:
                raise harness.yfinance_error
            return {"shortName": self.symbol, "currency": "TRY", "regularMarketPrice": 310.0}

    monkeypatch.setattr(yf, "Ticker", _FakeYfTicker)

    # 4) WebPush sender stub
    async def _fake_webpush_sender(
        target: push_service.SubscriptionTarget, payload: str, ttl: int, topic: str
    ) -> push_service.SendResult:
        harness.push_sent.append(
            {"endpoint": target.endpoint, "payload": payload, "ttl": ttl, "topic": topic}
        )
        return push_service.SendResult(
            outcome=push_service.classify_status(harness.push_status),
            status=harness.push_status,
            error=None if 200 <= harness.push_status < 300 else f"HTTP {harness.push_status}",
        )

    monkeypatch.setattr(push_service, "webpush_sender", _fake_webpush_sender)

    try:
        yield harness
    finally:
        from src.services import fundamentals_service

        if hasattr(fundamentals_service, "cancel_background_tasks"):
            await fundamentals_service.cancel_background_tasks()
        await mock_client.aclose()
        _reset_in_process_state()


# ---------------------------------------------------------------------------
# Isolated PostgreSQL Database & Per-Test Schema Isolation
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def e2e_db_url() -> str:
    return E2E_DATABASE_URL


@pytest.fixture(scope="session")
def ensure_e2e_database(e2e_db_url: str) -> None:
    """Create `hisse_analizi_e2e` idempotently via `/postgres` maintenance DB without touching shared DBs."""
    import asyncio

    url = make_url(e2e_db_url)
    target_db = url.database
    if not target_db or target_db in ("hisse_analizi", "hisse_analizi_test"):
        raise RuntimeError(f"Invalid E2E database name: {target_db!r}")
    admin_url = url.set(database="postgres")

    async def _create_if_missing() -> None:
        admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
        try:
            async with admin_engine.connect() as conn:
                exists = (
                    await conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target_db})
                ).scalar()
                if not exists:
                    await conn.execute(text(f'CREATE DATABASE "{target_db}"'))
        finally:
            await admin_engine.dispose()

    asyncio.run(_create_if_missing())


def _rebind_db_globals(e2e_engine: AsyncEngine, e2e_lock_engine: AsyncEngine) -> dict[str, Any]:
    """Rebind engine, lock_engine, and async_session_factory across session, services, and workers."""
    import src.db.session as db_session
    from src.services import ingestion

    orig_engine = db_session.engine
    orig_lock_engine = db_session.lock_engine
    orig_ingestion_lock_engine = ingestion.lock_engine

    db_session.async_session_factory.configure(bind=e2e_engine)
    db_session.engine = e2e_engine
    db_session.lock_engine = e2e_lock_engine
    ingestion.lock_engine = e2e_lock_engine

    return {
        "orig_engine": orig_engine,
        "orig_lock_engine": orig_lock_engine,
        "orig_ingestion_lock_engine": orig_ingestion_lock_engine,
    }


def _restore_db_globals(saved: dict[str, Any]) -> None:
    import src.db.session as db_session
    from src.services import ingestion

    db_session.async_session_factory.configure(bind=saved["orig_engine"])
    db_session.engine = saved["orig_engine"]
    db_session.lock_engine = saved["orig_lock_engine"]
    ingestion.lock_engine = saved["orig_ingestion_lock_engine"]


@pytest.fixture
async def e2e_engine_and_schema(
    ensure_e2e_database: None, e2e_db_url: str
) -> AsyncIterator[tuple[AsyncEngine, str]]:
    """Create an isolated per-test schema inside `hisse_analizi_e2e`, bind app & workers, drop CASCADE."""
    from src.api.app import app
    from src.db.models import Base
    from src.db.session import async_session_factory, get_db

    schema = f"e2e_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    admin_engine = create_async_engine(e2e_db_url, pool_pre_ping=True)
    async with admin_engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
        await conn.execute(text(f"SET search_path TO {schema}"))
        await conn.run_sync(Base.metadata.create_all)

    schema_engine = create_async_engine(
        e2e_db_url,
        connect_args={"server_settings": {"search_path": schema}},
        pool_pre_ping=True,
    )
    schema_lock_engine = create_async_engine(
        e2e_db_url,
        connect_args={"server_settings": {"search_path": schema}},
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    saved = _rebind_db_globals(schema_engine, schema_lock_engine)

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with async_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db

    try:
        yield schema_engine, schema
    finally:
        app.dependency_overrides.clear()
        _restore_db_globals(saved)
        await schema_engine.dispose()
        await schema_lock_engine.dispose()
        async with admin_engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await admin_engine.dispose()


@pytest.fixture
async def e2e_db(e2e_engine_and_schema: tuple[AsyncEngine, str]) -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession connected to the isolated per-test schema."""
    engine, _schema = e2e_engine_and_schema
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session


@pytest.fixture
async def client(e2e_engine_and_schema: tuple[AsyncEngine, str]) -> AsyncIterator[httpx.AsyncClient]:
    """Real FastAPI ASGI client using ASGITransport(raise_app_exceptions=False)."""
    from src.api.app import app

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


# ---------------------------------------------------------------------------
# Auth & DB Seeding Helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def make_device_key():
    """Factory producing valid 43-char base64url X-Device-Key values."""

    def _factory() -> str:
        return secrets.token_urlsafe(32)[:43]

    return _factory


@pytest.fixture
def admin_auth(monkeypatch: pytest.MonkeyPatch):
    """Context manager configuring a non-empty ADMIN_API_KEY and yielding X-Admin-Key headers."""

    @contextmanager
    def _ctx(key: str = "e2e-test-admin-secret-key-2026-abcdef") -> Iterator[dict[str, str]]:
        from src.core.config import settings

        prev = settings.admin_api_key
        monkeypatch.setattr(settings, "admin_api_key", key)
        try:
            yield {"X-Admin-Key": key}
        finally:
            monkeypatch.setattr(settings, "admin_api_key", prev)

    return _ctx


@pytest.fixture
def seed_company(e2e_db: AsyncSession):
    """Async factory inserting a Company row cleanly."""
    from src.db.models import Company

    async def _seed(
        ticker: str = "THYAO",
        *,
        name: str | None = None,
        tracking_tier: str = "core",
        sector: str | None = "Ulaştırma",
        industry: str | None = "Havayolları",
        statement_template: str | None = "industrial",
        paid_in_capital: float | None = 1_380_000_000.0,
        is_active: bool = True,
    ) -> Company:
        company = Company(
            ticker=ticker.upper(),
            legal_name=name or f"{ticker.upper()} TÜRK ANONİM ŞİRKETİ",
            display_name=name or f"{ticker.upper()} A.Ş.",
            exchange="BIST",
            is_active=is_active,
            sector=sector,
            industry=industry,
            statement_template=statement_template,
            paid_in_capital=paid_in_capital,
            tracking_tier=tracking_tier,
            reference_updated_at=datetime.now(timezone.utc),
        )
        e2e_db.add(company)
        await e2e_db.commit()
        await e2e_db.refresh(company)
        return company

    return _seed


@pytest.fixture
def seed_sources(e2e_db: AsyncSession):
    """Async factory ensuring standard polling sources (`kap`, `price`, `financials`) exist."""
    from sqlalchemy import select

    from src.core.enums import SourceKind
    from src.db.models import Source

    async def _seed() -> dict[str, Source]:
        specs = [
            ("kap", "KAP Bildirimleri", "https://www.kap.org.tr", SourceKind.KAP, 60),
            ("price", "BIST Fiyat Verisi", "https://www.tradingview.com", SourceKind.PRICE_DATA, 300),
            ("financials", "Finansal Tablolar", "https://www.isyatirim.com.tr", SourceKind.FINANCIAL_STATEMENTS, 3600),
        ]
        out: dict[str, Source] = {}
        for code, name, base_url, kind, interval in specs:
            existing = (await e2e_db.execute(select(Source).where(Source.code == code))).scalar_one_or_none()
            if existing is None:
                existing = Source(
                    code=code,
                    name=name,
                    base_url=base_url,
                    kind=kind,
                    poll_interval_seconds=interval,
                    enabled=True,
                )
                e2e_db.add(existing)
                await e2e_db.flush()
            out[code] = existing
        await e2e_db.commit()
        return out

    return _seed


def parse_x_data_meta(headers: httpx.Headers) -> dict[str, Any]:
    """Parse X-Data-Meta JSON header cleanly."""
    import json

    raw = headers.get("x-data-meta")
    assert raw is not None, "Expected X-Data-Meta header to be present"
    return dict(json.loads(raw))


def age_dt(hours: float) -> datetime:
    """Return a UTC datetime `hours` in the past."""
    from datetime import timedelta

    return datetime.now(timezone.utc) - timedelta(hours=hours)


def find_node_binary() -> str:
    """Locate Node.js binary even when /opt/homebrew/bin is absent from PATH."""
    import shutil

    found = shutil.which("node")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/node", "/usr/local/bin/node"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise FileNotFoundError("node binary not found on PATH or standard Homebrew locations")
