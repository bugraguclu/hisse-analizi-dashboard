"""M3 data platform tests: store-first snapshots, fundamentals concurrency/hygiene,
market scoped circuit breaker, sector memo/meta, cache partitioning, CORS/list headers,
and audited services (peer_service, alert_service, assistant/tools).

All tests run deterministically under ``SKIP_NETWORK_TESTS=1`` using real PostgreSQL
(``pg_session``) and mocked upstream adapter boundaries.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import httpx
import pandas as pd
import pytest
from fastapi import FastAPI
from sqlalchemy import inspect as sa_inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.adapters import price, technical
from src.adapters.utils import (
    ISTANBUL_TZ,
    MarketDataError,
    PartitionedTTLCache,
    adapter_cache,
    resolve_period,
)
from src.api import (
    app as api_app,
    routers,
    routers_fundamentals,
    routers_macro,
    routers_market,
    routers_technical,
)
from src.core.config import settings
from src.core.enums import SourceKind
from src.core.meta import DataMeta, apply_meta_headers
from src.core.time import utcnow
from src.db.models import AlertRule, Company, Device, NormalizedEvent, Quote, RawEvent, Source
from src.db.repositories.macro import FxBulletinRow, MacroRepository
from src.db.repositories.market import upsert_bars
from src.db.session import get_db
from src.services import (
    alert_service,
    fundamentals_service,
    macro_service,
    market_service,
    peer_service,
    sector_service,
    snapshots,
)
from src.services.assistant import tools as assistant_tools
from src.services.assistant.citations import CitationRegistry
from tests.unit.test_fundamentals_pg import ISY, KAP

TUE_1455 = datetime(2026, 9, 22, 14, 55, tzinfo=ISTANBUL_TZ)
TUE_1900 = datetime(2026, 9, 22, 19, 0, tzinfo=ISTANBUL_TZ)


@pytest.fixture
async def pg_api(pg_session, pg_url):
    """Real PostgreSQL-backed FastAPI ASGI client wired to the test's private schema."""
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_db():
        async with factory() as session:
            yield session

    app = FastAPI()
    app.include_router(routers.router)
    app.include_router(routers_macro.macro_router)
    app.include_router(routers_market.market_router)
    app.include_router(routers_fundamentals.fundamentals_router)
    app.include_router(routers_technical.technical_router)
    app.dependency_overrides[get_db] = override_db

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client, factory
    await engine.dispose()


def _fx_row(day: date, currency: str, selling: str) -> FxBulletinRow:
    val = Decimal(selling)
    return FxBulletinRow(
        bulletin_date=day,
        currency=currency,
        quoted_unit=1,
        forex_buying=val - Decimal("0.05"),
        forex_selling=val,
        banknote_buying=val - Decimal("0.10"),
        banknote_selling=val + Decimal("0.10"),
        source="tcmb",
    )


# ---------------------------------------------------------------------------
# Feature 11: Store-first /macro/fx-bulletin & snapshot-backed live endpoints
# ---------------------------------------------------------------------------


async def test_fx_bulletin_store_first_hit_partial_guard_and_stale_fallback(pg_api, pg_session, monkeypatch):
    client, _factory = pg_api
    repo = MacroRepository(pg_session)
    d1, d2 = date(2026, 9, 21), date(2026, 9, 22)

    # Seed a full (>= 5 currency) bulletin on d1 and d2
    currencies = [("USD", "40.00", "40.40"), ("EUR", "44.00", "44.44"), ("GBP", "52.00", "52.52"),
                  ("CHF", "46.00", "46.46"), ("JPY", "0.27", "0.28")]
    await repo.upsert_fx_bulletins(
        [_fx_row(d1, c, s1) for c, s1, _ in currencies] + [_fx_row(d2, c, s2) for c, _, s2 in currencies]
    )
    await pg_session.commit()

    async def must_not_call():
        raise AssertionError("live get_fx_bulletin should not be called on fresh store hit")

    monkeypatch.setattr(routers_macro, "get_fx_bulletin", must_not_call)
    res = await client.get("/macro/fx-bulletin")
    assert res.status_code == 200
    body = res.json()
    assert body["date"] == "2026-09-22"
    assert body["previous_date"] == "2026-09-21"
    assert body["meta"]["served_from"] == "store"
    assert body["meta"]["stale"] is False
    usd = next(r for r in body["rates"] if r["currency"] == "USD")
    assert usd["forex_selling"] == pytest.approx(40.40)
    assert usd["previous_selling"] == pytest.approx(40.00)
    assert usd["change_percent"] == pytest.approx(1.0)

    # Partial newer day (2 currencies written by /macro/fx/USD & EUR) must NOT be treated as complete;
    # when live fails, it falls back to the complete d2 bulletin as stale.
    d3 = date(2026, 9, 23)
    await repo.upsert_fx_bulletins([_fx_row(d3, "USD", "41.00"), _fx_row(d3, "EUR", "45.00")])
    await pg_session.commit()

    async def failing_live():
        return {"source": "TCMB", "rates": [], "error": "TCMB ulaşılamadı", "error_status": 503}

    monkeypatch.setattr(routers_macro, "get_fx_bulletin", failing_live)
    stale_res = await client.get("/macro/fx-bulletin")
    assert stale_res.status_code == 200
    stale_body = stale_res.json()
    assert stale_body["date"] == "2026-09-22"
    assert len(stale_body["rates"]) == 5
    assert stale_body["meta"]["served_from"] == "stale"
    assert stale_body["meta"]["stale"] is True


async def test_fx_bulletin_partial_only_triggers_live_refresh_and_writes_through(pg_session):
    repo = MacroRepository(pg_session)
    d1 = date(2026, 9, 22)
    await repo.upsert_fx_bulletins([_fx_row(d1, "USD", "40.00")])
    await pg_session.commit()

    calls = 0

    async def live_bulletin():
        nonlocal calls
        calls += 1
        return {
            "source": "TCMB",
            "date": d1.isoformat(),
            "previous_date": None,
            "rates": [
                {"currency": c, "quoted_unit": 1, "forex_buying": 10.0 + i, "forex_selling": 10.1 + i}
                for i, c in enumerate(("USD", "EUR", "GBP", "CHF", "JPY"))
            ],
        }

    first = await macro_service.get_fx_bulletin_store_first(pg_session, fetch=live_bulletin)
    assert calls == 1
    assert first["meta"]["served_from"] == "live"
    assert len(first["rates"]) == 5

    second = await macro_service.get_fx_bulletin_store_first(pg_session, fetch=live_bulletin)
    assert calls == 1
    assert second["meta"]["served_from"] == "store"


async def test_snapshots_read_through_never_caches_errors_or_none_and_preserves_4xx(pg_session):
    calls = 0

    async def error_fetch():
        nonlocal calls
        calls += 1
        return {"error": "geçici hata", "error_status": 503}

    res1 = await snapshots.read_through(
        "m3:err", error_fetch, kind="test", source="src", max_age=timedelta(hours=1), session=pg_session
    )
    assert res1["error_status"] == 503
    assert await snapshots.get(pg_session, "m3:err") is None

    async def none_fetch():
        return None  # type: ignore[return-value]

    res2 = await snapshots.read_through(
        "m3:none", none_fetch, kind="test", source="src", max_age=timedelta(hours=1), session=pg_session
    )
    assert res2 is None
    assert await snapshots.get(pg_session, "m3:none") is None

    # Seed valid row, then verify 404 is NOT masked by stale snapshot
    await snapshots.put(pg_session, "m3:client4xx", {"ok": True}, kind="test", source="src")

    async def not_found_fetch():
        return {"error": "Sembol bulunamadı", "error_status": 404}

    res3 = await snapshots.read_through(
        "m3:client4xx", not_found_fetch, kind="test", source="src", max_age=timedelta(seconds=0), session=pg_session
    )
    assert res3["error_status"] == 404


async def test_live_only_macro_endpoints_snapshot_hit_and_stale_fallback(pg_api, monkeypatch):
    client, _ = pg_api
    state = {"down": False, "calls": {"markets": 0, "history": 0, "indicators": 0, "calendar": 0, "tcmb_cal": 0}}

    async def fake_markets():
        state["calls"]["markets"] += 1
        if state["down"]:
            return {"instruments": [], "error": "down", "error_status": 503}
        return {"as_of": "2026-09-22", "instruments": [{"key": "usdtry", "last": 40.5}]}

    async def fake_history(key, period):
        state["calls"]["history"] += 1
        if state["down"]:
            return {"key": key, "points": [], "error": "down", "error_status": 503}
        return {"key": key, "period": period, "points": [{"date": "2026-09-22", "close": 40.5}]}

    async def fake_indicators():
        state["calls"]["indicators"] += 1
        if state["down"]:
            return {"indicators": [], "error": "down", "error_status": 503}
        return {"as_of": "2026-09-22", "indicators": [{"key": "gdp", "value": 3.2}]}

    async def fake_calendar(countries, **kwargs):
        state["calls"]["calendar"] += 1
        if state["down"]:
            return {"calendar": [], "providers": [], "unavailable_months": ["2026-09"], "available": False}
        return {"as_of": "2026-09-22", "providers": ["tradingview"], "unavailable_months": [], "calendar": [{"Event": "PPK"}]}

    async def fake_tcmb_cal():
        state["calls"]["tcmb_cal"] += 1
        if state["down"]:
            return {"events": [], "error": "down", "error_status": 503}
        return {"source": "TCMB", "events": [{"type": "ppk", "date": "2026-10-22"}]}

    monkeypatch.setattr(routers_macro, "get_market_snapshot", fake_markets)
    monkeypatch.setattr(routers_macro, "get_market_history", fake_history)
    monkeypatch.setattr(routers_macro, "get_macro_indicators", fake_indicators)
    monkeypatch.setattr(routers_macro, "get_economic_calendar", fake_calendar)
    monkeypatch.setattr(routers_macro, "get_tcmb_calendar", fake_tcmb_cal)

    paths = [
        "/macro/markets",
        "/macro/markets/usdtry/history?period=1ay",
        "/macro/indicators",
        "/macro/calendar?countries=TR&start=2026-09-01&end=2026-09-30",
        "/macro/tcmb-calendar",
    ]
    for path in paths:
        r1 = await client.get(path)
        assert r1.status_code == 200 and r1.json()["meta"]["served_from"] == "live", path
        r2 = await client.get(path)
        assert r2.status_code == 200 and r2.json()["meta"]["served_from"] == "store", path

    assert all(count == 1 for count in state["calls"].values())

    # Force expiry and bring providers down -> all 5 serve stale snapshots
    monkeypatch.setattr(macro_service.markets_adapter, "TTL_MARKET_SNAPSHOT", 0)
    monkeypatch.setattr(macro_service.markets_adapter, "TTL_MARKET_HISTORY", 0)
    monkeypatch.setattr(macro_service.markets_adapter, "TTL_INDICATORS", 0)
    monkeypatch.setattr(macro_service.calendar_adapter, "TTL_CALENDAR", 0)
    monkeypatch.setattr(macro_service.macro_adapter, "TTL_TCMB_CALENDAR", 0)
    state["down"] = True

    for path in paths:
        r3 = await client.get(path)
        assert r3.status_code == 200, path
        assert r3.json()["meta"]["served_from"] == "stale", path
        assert r3.json()["meta"]["stale"] is True, path


async def test_market_endpoints_snapshot_and_companies_db_fallback(pg_api, pg_session, monkeypatch):
    client, _ = pg_api
    pg_session.add(
        Company(
            ticker="THYAO",
            legal_name="TÜRK HAVA YOLLARI A.O.",
            display_name="THY",
            sector="ULAŞTIRMA VE DEPOLAMA",
            market_segment="Yıldız Pazar",
            exchange="BIST",
            tracking_tier="core",
            last_seen_at=utcnow(),
        )
    )
    await pg_session.commit()

    # Cold DB fallback when upstream fails on /market/search and /market/companies/all
    async def fail_search(q):
        return {"query": q, "results": [], "error": "down", "error_status": 503}

    async def fail_companies():
        return {"count": 0, "companies": [], "error": "down", "error_status": 503}

    monkeypatch.setattr(routers_market, "search_symbol", fail_search)
    monkeypatch.setattr(routers_market, "list_companies", fail_companies)

    sr = await client.get("/market/search?q=thy")
    assert sr.status_code == 200
    assert sr.json()["results"][0]["symbol"] == "THYAO"
    assert sr.json()["meta"]["served_from"] == "stale"

    cr = await client.get("/market/companies/all")
    assert cr.status_code == 200
    assert cr.json()["companies"] == [
        {"symbol": "THYAO", "name": "THY", "sector": "ULAŞTIRMA VE DEPOLAMA", "market": "Yıldız Pazar"}
    ]
    assert cr.json()["meta"]["served_from"] == "stale"

    # Screener, scanner, universe store-first + stale fallback
    down = {"flag": False}

    async def fake_screen(filters=None):
        if down["flag"]:
            return {"filters": filters or {}, "results": [], "error": "down", "error_status": 503}
        return {"filters": filters or {}, "results": [{"symbol": "THYAO", "close": 300.0}]}

    async def fake_scan(condition=None):
        if down["flag"]:
            return {"results": [], "error": "down", "error_status": 503}
        return {"condition": condition, "results": [{"symbol": "THYAO"}]}

    async def fake_universe():
        if down["flag"]:
            return {"rows": [], "error": "down", "error_status": 503}
        return {"as_of": "2026-09-22T15:00:00+03:00", "rows": [{"symbol": "THYAO", "pe": 4.2}]}

    async def fake_annotate(payload):
        return {**payload, "kap_sectors": [{"key": "ulastirma", "name": "ULAŞTIRMA", "count": 1}]}

    monkeypatch.setattr(routers_market, "screen_stocks", fake_screen)
    monkeypatch.setattr(routers_market, "scan_signals", fake_scan)
    monkeypatch.setattr(routers_market, "get_screener_universe", fake_universe)
    monkeypatch.setattr(routers_market, "annotate_universe", fake_annotate)

    assert (await client.get("/market/screener")).json()["meta"]["served_from"] == "live"
    assert (await client.get("/market/screener")).json()["meta"]["served_from"] == "store"
    assert (await client.post("/market/screener", json={"template": "low_pe"})).json()["meta"]["served_from"] == "live"
    assert (await client.get("/market/scanner?condition=golden_cross")).json()["meta"]["served_from"] == "live"
    u1 = (await client.get("/market/screener/universe")).json()
    assert u1["meta"]["served_from"] == "live" and u1["kap_sectors"]

    down["flag"] = True
    monkeypatch.setattr(routers_market, "TTL_MARKET", 0)
    assert (await client.get("/market/screener")).json()["meta"]["served_from"] == "stale"
    assert (await client.get("/market/scanner?condition=golden_cross")).json()["meta"]["served_from"] == "stale"
    assert (await client.get("/market/screener/universe")).json()["meta"]["served_from"] == "stale"


async def test_company_info_keeps_the_stored_profile_when_kap_fails(pg_api, pg_session, monkeypatch):
    client, _ = pg_api
    pg_session.add(
        Company(id=uuid.uuid4(), ticker="THYAO", legal_name="THY", display_name="THY", sector="ULAŞTIRMA",
                market_segment="Yıldız Pazar", website="https://thy.example", tracking_tier="core")
    )
    await pg_session.commit()
    profile = {"sector": "Havacılık", "industry": "Havacılık", "market": "ANA PAZAR",
               "website": "https://kap.example", "longBusinessSummary": "Yolcu taşımacılığı"}
    answers = [{"last_price": 298.0}, {"last_price": 299.0, **profile}, {"last_price": 300.0}, {"last_price": 301.0}]

    async def info(sym):
        return {"ticker": sym, "source": "x", "info": answers.pop(0)}

    monkeypatch.setattr(routers_fundamentals, "get_company_info", info)
    monkeypatch.setattr(routers_fundamentals, "TTL_SNAPSHOT", -1)

    async def read():
        body = (await client.get("/fundamentals/THYAO/info")).json()
        assert body["meta"]["stale"] is False
        return body["info"]

    # Nothing stored yet: the companies row fills the gap.
    assert await read() == {"last_price": 298.0, "sector": "ULAŞTIRMA", "industry": "ULAŞTIRMA",
                            "market": "Yıldız Pazar", "website": "https://thy.example"}
    assert await read() == {"last_price": 299.0, **profile}
    # KAP fails twice: fresh price, and the good profile is still in the store afterwards.
    assert await read() == {"last_price": 300.0, **profile}
    assert await read() == {"last_price": 301.0, **profile}


async def test_fundamentals_info_and_live_news_db_fallbacks_and_technical_signals(pg_api, pg_session, monkeypatch):
    client, _ = pg_api
    company = Company(
        id=uuid.uuid4(),
        ticker="THYAO",
        legal_name="TÜRK HAVA YOLLARI A.O.",
        display_name="THY",
        sector="ULAŞTIRMA VE DEPOLAMA",
        market_segment="Yıldız Pazar",
        website="https://www.turkishairlines.com",
        paid_in_capital=Decimal("1380000000"),
        tracking_tier="core",
    )
    pg_session.add(company)
    pg_session.add(
        Quote(
            symbol="THYAO",
            company_id=company.id,
            last=Decimal("300.0"),
            session_date=date(2026, 9, 22),
            source="tradingview",
            fetched_at=utcnow(),
        )
    )
    src = Source(id=uuid.uuid4(), code="kap", name="KAP", kind=SourceKind.KAP, enabled=True)
    raw = RawEvent(
        id=uuid.uuid4(),
        source_id=src.id,
        company_id=company.id,
        external_id="999",
        title="Özel Durum Açıklaması",
        raw_payload_json={"id": "999"},
        content_hash="h999",
    )
    pg_session.add_all([src, raw])
    await pg_session.flush()
    pg_session.add(
        NormalizedEvent(
            id=uuid.uuid4(),
            raw_event_id=raw.id,
            company_id=company.id,
            source_code="kap",
            event_type="KAP_DISCLOSURE",
            title="Özel Durum Açıklaması",
            event_url="https://www.kap.org.tr/tr/Bildirim/999",
            published_at=datetime(2026, 9, 22, 21, 30, tzinfo=timezone.utc),  # 00:30 on the 23rd in Istanbul
            dedup_key="kap:999:THYAO",
            severity="INFO",
        )
    )
    await pg_session.commit()

    async def info_down(sym):
        if sym == "NOPE":
            return {"ticker": sym, "info": {}, "error": "Sembol bulunamadı: NOPE", "error_status": 404}
        return {"ticker": sym, "info": {}, "error": "down", "error_status": 503}

    async def news_down(sym):
        return {"ticker": sym, "news": [], "error": "down", "error_status": 503}

    monkeypatch.setattr(routers_fundamentals, "get_company_info", info_down)
    monkeypatch.setattr(routers_fundamentals, "fetch_live_news_strict", news_down)

    # Cold DB fallback for /fundamentals/THYAO/info
    info_res = await client.get("/fundamentals/THYAO/info")
    assert info_res.status_code == 200
    info_body = info_res.json()
    assert info_body["meta"]["served_from"] == "stale"
    assert info_body["info"]["sector"] == "ULAŞTIRMA VE DEPOLAMA"
    assert info_body["info"]["market"] == "Yıldız Pazar"
    assert info_body["info"]["last_price"] == pytest.approx(300.0)
    assert info_body["info"]["market_cap"] == pytest.approx(300.0 * 1_380_000_000)

    # Unknown ticker still returns 404
    assert (await client.get("/fundamentals/NOPE/info")).status_code == 404

    # Cold DB fallback for /fundamentals/THYAO/live-news from normalized_events
    news_res = await client.get("/fundamentals/THYAO/live-news")
    assert news_res.status_code == 200
    news_body = news_res.json()
    assert news_body["available"] is True
    assert news_body["news"][0]["Title"] == "Özel Durum Açıklaması"
    assert news_body["meta"]["served_from"] == "stale"
    assert news_body["news"][0]["Date"].startswith("23.09.2026") and news_body["meta"]["as_of"] == "2026-09-23"

    # Technical signals live -> store -> stale
    sig_down = {"flag": False}

    async def fake_sig(sym):
        if sig_down["flag"]:
            return {"ticker": sym, "signals": {}, "error": "down", "error_status": 503}
        return {"ticker": sym, "signals": {"summary": {"recommendation": "BUY"}}}

    async def fake_sig_all(sym):
        if sig_down["flag"]:
            return {"ticker": sym, "timeframes": {}, "error": "down", "error_status": 503}
        return {"ticker": sym, "timeframes": {"1d": {"summary": {"recommendation": "BUY"}}}}

    monkeypatch.setattr(routers_technical, "get_ta_signals", fake_sig)
    monkeypatch.setattr(routers_technical, "get_ta_signals_all_timeframes", fake_sig_all)

    assert (await client.get("/technical/THYAO/signals")).json()["meta"]["served_from"] == "live"
    assert (await client.get("/technical/THYAO/signals")).json()["meta"]["served_from"] == "store"
    assert (await client.get("/technical/THYAO/signals/all-timeframes")).json()["meta"]["served_from"] == "live"
    assert (await client.get("/technical/THYAO/signals/all-timeframes")).json()["meta"]["served_from"] == "store"

    sig_down["flag"] = True
    monkeypatch.setattr(technical, "TTL_TECHNICAL", 0)
    assert (await client.get("/technical/THYAO/signals")).json()["meta"]["served_from"] == "stale"
    assert (await client.get("/technical/THYAO/signals/all-timeframes")).json()["meta"]["served_from"] == "stale"


async def test_intraday_and_max_chart_windows_use_snapshots_and_stale_fallback(pg_api, monkeypatch):
    _client, factory = pg_api
    market_service.reset_store_circuit()
    monkeypatch.setattr(market_service, "async_session_factory", factory)
    monkeypatch.setattr(settings, "market_store_enabled", True)

    intraday_idx = pd.DatetimeIndex(["2026-09-22 09:45", "2026-09-22 10:00"], tz=ISTANBUL_TZ)
    before_idx = pd.DatetimeIndex(["2026-09-21 18:00"], tz=ISTANBUL_TZ)
    window_df = price.clean_bars(
        pd.DataFrame(
            {"Open": [300.0, 301.0], "High": [302.0, 303.0], "Low": [299.0, 300.5], "Close": [301.0, 302.5],
             "Volume": [float("nan"), float("nan")]},
            index=intraday_idx,
        )
    )
    before_df = price.clean_bars(
        pd.DataFrame(
            {"Open": [298.0], "High": [299.5], "Low": [297.5], "Close": [299.0], "Volume": [float("nan")]},
            index=before_idx,
        )
    )
    ref = {"reference_close": 299.0, "reference_date": "2026-09-21"}
    live_calls = {"count": 0, "down": False}

    async def fake_parts(symbol, spec):
        live_calls["count"] += 1
        if live_calls["down"]:
            raise MarketDataError("TradingView WS kapalı", status_code=503)
        return window_df, before_df, ref

    monkeypatch.setattr(price, "get_chart_window_parts", fake_parts)

    # 1g live -> write snapshot -> store hit (both in-session and post-close) -> stale fallback
    now_live = datetime.now(ISTANBUL_TZ)
    # Test with explicit current time matching written_at (utcnow)
    c1 = await market_service.get_chart_window("XU100", resolve_period("1g"), now=now_live)
    assert c1.meta.served_from == "live" and live_calls["count"] == 1
    assert len(c1.bars) == 2 and c1.bars["Volume"].isna().all()

    c2 = await market_service.get_chart_window("XU100", resolve_period("1g"), now=now_live)
    assert c2.meta.served_from == "store" and live_calls["count"] == 1
    assert list(c2.bars["Close"]) == [301.0, 302.5]
    assert list(c2.before["Close"]) == [299.0]
    assert c2.reference == ref

    # Expire max_age and bring live down -> stale fallback
    live_calls["down"] = True
    monkeypatch.setattr(market_service, "_chart_snapshot_max_age", lambda spec, cur: timedelta(seconds=-1))
    c3 = await market_service.get_chart_window("XU100", resolve_period("1g"), now=now_live)
    assert c3.meta.served_from == "stale" and c3.meta.stale is True
    assert list(c3.bars["Close"]) == [301.0, 302.5]

    # Same flow for "max" (1mo)
    live_calls["down"] = False
    monkeypatch.setattr(market_service, "_chart_snapshot_max_age", lambda spec, cur: timedelta(seconds=300))
    m1 = await market_service.get_chart_window("THYAO", resolve_period("max"), now=now_live)
    assert m1.meta.served_from == "live"
    m2 = await market_service.get_chart_window("THYAO", resolve_period("max"), now=now_live)
    assert m2.meta.served_from == "store"
    market_service.reset_store_circuit()


# ---------------------------------------------------------------------------
# Feature 12: Fundamentals concurrency, batch reference sharing, tasks & session hygiene
# ---------------------------------------------------------------------------


def test_fundamentals_live_timeout_below_proxy_budget():
    assert settings.fundamentals_live_timeout_seconds <= 22.0


async def test_cached_reference_and_cpi_are_single_flight_under_concurrency(monkeypatch):
    fundamentals_service._reference_cache.update(at=None, value={})
    fundamentals_service._cpi_cache.update(at=None, value={})
    ref_calls = 0
    cpi_calls = 0

    async def slow_ref(session):
        nonlocal ref_calls
        ref_calls += 1
        await asyncio.sleep(0.03)
        return {"2025/06": 0.75}

    async def slow_cpi(session):
        nonlocal cpi_calls
        cpi_calls += 1
        await asyncio.sleep(0.03)
        return {"2025/06": 1.12}

    monkeypatch.setattr(fundamentals_service, "restatement_reference", slow_ref)
    monkeypatch.setattr(fundamentals_service, "cpi_factors", slow_cpi)

    refs = await asyncio.gather(*(fundamentals_service._cached_reference(None) for _ in range(8)))  # type: ignore[arg-type]
    cpis = await asyncio.gather(*(fundamentals_service._cached_cpi_factors(None) for _ in range(8)))  # type: ignore[arg-type]

    assert ref_calls == 1
    assert cpi_calls == 1
    assert all(r == {"2025/06": 0.75} for r in refs)
    assert all(c == {"2025/06": 1.12} for c in cpis)


async def test_refresh_many_shares_reference_and_cpi_once_per_batch(pg_api, pg_session, monkeypatch):
    _client, factory = pg_api
    companies = [
        Company(id=uuid.uuid4(), ticker=t, legal_name=t, display_name=t, tracking_tier="core")
        for t in ("AAAA", "BBBB", "CCCC")
    ]
    pg_session.add_all(companies)
    await pg_session.commit()

    ref_calls = 0
    cpi_calls = 0
    seen_refs: list[Any] = []

    async def fake_ref(session):
        nonlocal ref_calls
        ref_calls += 1
        return {"2025/06": 0.75695}

    async def fake_cpi(session):
        nonlocal cpi_calls
        cpi_calls += 1
        return {"2025/06": 1.05}

    async def fake_fetch(ticker, fy=12):
        return KAP, ISY, None, None

    orig_persist = fundamentals_service.persist_refresh

    async def spy_persist(session, company, **kwargs):
        seen_refs.append(kwargs.get("reference"))
        return await orig_persist(session, company, **kwargs)

    async def empty_market(tickers, **kwargs):
        return {}

    monkeypatch.setattr(fundamentals_service, "restatement_reference", fake_ref)
    monkeypatch.setattr(fundamentals_service, "cpi_factors", fake_cpi)
    monkeypatch.setattr(fundamentals_service, "fetch_sources", fake_fetch)
    monkeypatch.setattr(fundamentals_service, "persist_refresh", spy_persist)
    monkeypatch.setattr(fundamentals_service, "load_market_inputs", empty_market)

    results = await fundamentals_service.refresh_many(companies, compute_ratios=True, session_factory=factory)
    assert len(results) == 3 and all(r.ok for r in results)
    assert ref_calls == 1
    assert cpi_calls == 1
    assert all(r == {"2025/06": 0.75695} for r in seen_refs)


async def test_statements_and_ratios_for_api_session_hygiene_and_tracked_timeout_task(pg_api, pg_session, monkeypatch):
    _client, factory = pg_api
    company = Company(id=uuid.uuid4(), ticker="THYAO", legal_name="THY", display_name="THY", tracking_tier="core")
    pg_session.add(company)
    await pg_session.commit()

    # Seed stale statements + ratios in the store
    old_time = utcnow() - timedelta(days=10)
    await fundamentals_service.persist_refresh(pg_session, company, kap=KAP, isy=ISY, now=old_time)
    await fundamentals_service.compute_company_ratios(pg_session, company, None)
    await pg_session.commit()
    await pg_session.execute(text("UPDATE financial_ratios SET calculated_at = now() - interval '10 days'"))
    await pg_session.commit()

    # Spy on session.commit & session.expire_all — neither may be invoked by statements_for_api/ratios_for_api!
    commit_called = 0
    expire_called = 0
    orig_commit = pg_session.commit
    orig_expire = pg_session.expire_all

    async def forbid_commit():
        nonlocal commit_called
        commit_called += 1
        return await orig_commit()

    def forbid_expire():
        nonlocal expire_called
        expire_called += 1
        return orig_expire()

    monkeypatch.setattr(pg_session, "commit", forbid_commit)
    monkeypatch.setattr(pg_session, "expire_all", forbid_expire)
    monkeypatch.setattr(settings, "fundamentals_live_timeout_seconds", 0.05)

    release = asyncio.Event()
    recompute_failed = asyncio.Event()

    async def slow_refresh(ticker, **kwargs):
        await release.wait()
        raise RuntimeError("background boom")

    monkeypatch.setattr(fundamentals_service, "refresh_company_statements", slow_refresh)

    # 1) statements_for_api timeout -> stale rows returned cleanly, NO MissingGreenlet, NO commit/expire_all, company hydrated
    stmts, stmt_meta = await fundamentals_service.statements_for_api(pg_session, company, session_factory=factory)
    assert stmt_meta.served_from == "stale" and stmt_meta.stale is True
    assert len(stmts) == 18
    assert stmts[0].statement_type is not None  # hydrated, no MissingGreenlet
    assert not sa_inspect(company).expired and company.ticker == "THYAO"

    # 2) ratios_for_api timeout -> task tracked in _state.recompute_tasks & background_tasks, NO unhandled exception when it fails
    ratios, ratio_meta = await fundamentals_service.ratios_for_api(pg_session, company, session_factory=factory)
    assert ratio_meta.served_from == "stale" and ratio_meta.stale is True
    assert len(ratios) > 0
    assert not sa_inspect(company).expired and company.ticker == "THYAO"
    state = fundamentals_service._state.bind()
    tracked = state.recompute_tasks.get("THYAO")
    assert tracked is not None and tracked in state.background_tasks

    def _on_done(_t):
        recompute_failed.set()

    tracked.add_done_callback(_on_done)
    release.set()
    await asyncio.wait_for(recompute_failed.wait(), timeout=1.0)
    await asyncio.sleep(0)  # let done callbacks clean up tracking sets
    assert "THYAO" not in state.recompute_tasks
    assert tracked not in state.background_tasks

    assert commit_called == 0
    assert expire_called == 0


# ---------------------------------------------------------------------------
# Feature 13: Scoped circuit breaker, sector memo/meta, cache partitioning, CORS & headers, audits
# ---------------------------------------------------------------------------


async def test_market_store_circuit_breaker_scopes_timeouts_without_blocking_quotes(monkeypatch):
    market_service.reset_store_circuit()

    async def slow_bars():
        raise TimeoutError("slow bar query")

    default = await market_service._store("read_bars", slow_bars, [])
    assert default == []
    assert market_service.store_available("bars") is False
    # Other domains and global health remain available!
    assert market_service.store_available("quotes") is True
    assert market_service.store_available("extras") is True
    assert market_service.store_available() is True

    # Fatal connection outage trips the global breaker
    async def dead_db():
        raise ConnectionRefusedError("postgres offline")

    await market_service._store("read_quotes", dead_db, {})
    assert market_service.store_available() is False
    assert market_service.store_available("quotes") is False
    assert market_service.store_available("extras") is False
    market_service.reset_store_circuit()


async def test_sector_snapshot_memoizes_when_as_of_is_none_and_reports_accurate_meta(pg_api, monkeypatch):
    _client, factory = pg_api
    sector_service._memo = None

    stocks = [
        sector_service.ListedStock(id=uuid.uuid4(), ticker=t, name=f"{t} A.Ş.", sector="BANKALAR")
        for t in ("AAA", "BBB", "CCC")
    ]
    fixed_inputs = sector_service.DbInputs(
        stocks=stocks,
        ratios={"AAA": {"roe": 10.0}, "BBB": {"roe": 20.0}, "CCC": {"roe": 30.0}},
        ratio_periods={"AAA": "2026/06"},
        loaded_at=datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc),
    )

    async def fake_db():
        return fixed_inputs

    build_calls = 0
    orig_build = sector_service.build_snapshot

    def spy_build(*args, **kwargs):
        nonlocal build_calls
        build_calls += 1
        return orig_build(*args, **kwargs)

    mode = {"state": "down"}

    async def fake_universe():
        if mode["state"] == "down":
            return {"rows": [], "error": "down", "error_status": 503}
        return {
            "as_of": "2026-09-22T14:00:00+03:00",
            "industries": {"Major Banks": "Büyük bankalar"},
            "rows": [
                {"symbol": "AAA", "industry": "Major Banks", "market_cap": 100.0, "pe": 5.0},
                {"symbol": "BBB", "industry": "Major Banks", "market_cap": 200.0, "pe": 6.0},
                {"symbol": "CCC", "industry": "Major Banks", "market_cap": 300.0, "pe": 7.0},
            ],
        }

    monkeypatch.setattr(sector_service, "_db_inputs", fake_db)
    monkeypatch.setattr(sector_service, "build_snapshot", spy_build)
    monkeypatch.setattr(sector_service, "get_screener_universe", fake_universe)
    monkeypatch.setattr(snapshots, "async_session_factory", factory)

    # 1) Market down & cold snapshot -> ratio-only stale snapshot, memoized on second call!
    s1 = await sector_service.sector_snapshot()
    s2 = await sector_service.sector_snapshot()
    assert s1 is s2 and build_calls == 1
    m_down = sector_service.snapshot_meta(s1)
    assert m_down.served_from == "stale" and m_down.stale is True

    # 2) Market recovers -> live rebuild with served_from="live"
    mode["state"] = "live"
    s3 = await sector_service.sector_snapshot()
    assert build_calls == 2
    m_live = sector_service.snapshot_meta(s3)
    assert m_live.served_from == "live" and m_live.stale is False

    # 3) Next call hits fresh snapshot in PG -> served_from="store"
    s4 = await sector_service.sector_snapshot()
    m_store = sector_service.snapshot_meta(s4)
    assert m_store.served_from == "store" and m_store.stale is False

    # 4) Market fails again after snapshot expires -> stale snapshot STILL keeps market metrics for sectors & peers!
    mode["state"] = "down"
    monkeypatch.setattr(sector_service, "TTL_MARKET", 0)
    peer_view = await peer_service.get_peers_view("AAA")
    assert peer_view["meta"]["served_from"] == "stale" and peer_view["meta"]["stale"] is True
    assert peer_view["peers"][0]["values"]["pe"] in (6.0, 7.0)
    sector_service._memo = None


def test_partitioned_ttl_cache_isolates_core_reference_from_search_flood():
    cache = PartitionedTTLCache(partition_limits={"core_reference": 4, "search_screener": 3, "default": 3})
    cache.set("companies_list:list_companies", {"count": 550}, 3600)
    cache.set("sectors:_db_inputs", {"sectors": 30}, 600)

    # Flood search partition far past its limit
    for i in range(50):
        cache.set(f"search:search_symbol:q{i}", {"results": []}, 3600)

    assert cache.get("companies_list:list_companies") == (True, {"count": 550})
    assert cache.get("sectors:_db_inputs") == (True, {"sectors": 30})
    assert cache.partition_sizes()["search_screener"] == 3
    assert isinstance(adapter_cache, PartitionedTTLCache)


def test_cors_exposes_all_data_and_idempotency_headers():
    cors_mw = next(m for m in api_app.app.user_middleware if m.cls.__name__ == "CORSMiddleware")
    exposed = set(cors_mw.kwargs["expose_headers"])
    required = {
        "X-Request-ID",
        "X-Idempotent-Replayed",
        "X-Idempotent-Replay",
        "Retry-After",
        "X-Total-Count",
        "X-Data-Meta",
        "X-Data-Source",
        "X-Data-Served-From",
        "X-Data-Stale",
        "X-Data-As-Of",
        "X-Data-Delay-Seconds",
    }
    assert required <= exposed


async def test_list_endpoints_preserve_arrays_and_emit_full_meta_headers(pg_api, pg_session, monkeypatch):
    client, _ = pg_api
    company = Company(id=uuid.uuid4(), ticker="THYAO", legal_name="THY", display_name="THY", tracking_tier="core")
    pg_session.add(company)
    await pg_session.commit()
    await fundamentals_service.persist_refresh(pg_session, company, kap=KAP, isy=ISY)
    await fundamentals_service.compute_company_ratios(pg_session, company, None)
    await upsert_bars(
        pg_session,
        [{"symbol": "THYAO", "bar_date": date(2026, 9, 22), "open": 295.0, "high": 300.0, "low": 294.0,
          "close": 298.5, "volume": 1000.0, "source": "tradingview"}],
    )
    await pg_session.commit()

    async def fake_daily(symbol):
        meta = market_service.build_meta(source="tradingview", fetched_at=utcnow(), served_from="store",
                                         as_of=date(2026, 9, 22), symbol=symbol)
        return market_service.DailyBars(frame=price.clean_bars(None), meta=meta)

    monkeypatch.setattr(routers.market_service, "get_daily_bars", fake_daily)

    for path in ("/prices?ticker=THYAO", "/financials?ticker=THYAO", "/financials/ratios?ticker=THYAO"):
        res = await client.get(path)
        assert res.status_code == 200
        assert isinstance(res.json(), list) and len(res.json()) > 0
        assert "x-data-meta" in res.headers
        parsed_meta = json.loads(res.headers["x-data-meta"])
        assert parsed_meta["served_from"] == res.headers["x-data-served-from"] == "store"
        assert res.headers["x-data-source"] == parsed_meta["source"]
        assert res.headers["x-data-stale"] == "false"
        assert res.headers["x-data-as-of"] == parsed_meta["as_of"]

    latest = await client.get("/prices/latest?ticker=THYAO")
    assert latest.status_code == 200 and "x-data-meta" in latest.headers and latest.json()["meta"]["served_from"] == "store"


async def test_alert_service_uses_istanbul_session_date_even_with_utc_now(pg_session, monkeypatch):
    monkeypatch.setattr(settings, "vapid_public_key", "pub-test-key")
    monkeypatch.setattr(settings, "vapid_private_key", "priv-test-key")
    company = Company(id=uuid.uuid4(), ticker="THYAO", legal_name="THY", display_name="THY", tracking_tier="core")
    device = Device(id=uuid.uuid4(), key_hash="a" * 64, locale="tr")
    pg_session.add_all([company, device])
    await pg_session.flush()

    now_utc = datetime(2026, 9, 22, 11, 0, tzinfo=timezone.utc)  # 14:00 Istanbul (in session)
    rule = AlertRule(
        id=uuid.uuid4(),
        device_id=device.id,
        company_id=company.id,
        kind="change_pct",
        direction="up",
        threshold=Decimal("5.0"),
        enabled=True,
        # Triggered at 22:30 UTC on 2026-09-21 == 01:30 Istanbul on 2026-09-22 (SAME Istanbul day!)
        last_triggered_at=datetime(2026, 9, 21, 22, 30, tzinfo=timezone.utc),
    )
    pg_session.add(rule)
    pg_session.add(
        Quote(
            symbol="THYAO",
            company_id=company.id,
            last=Decimal("315.0"),
            change_pct=Decimal("6.0"),
            session_date=date(2026, 9, 22),
            quote_time=now_utc,
            fetched_at=now_utc,
            source="tradingview",
        )
    )
    await pg_session.commit()

    stats = await alert_service.evaluate_quote_rules(pg_session, now_utc)
    # Must recognize 2026-09-21T22:30Z as already triggered on Istanbul day 2026-09-22!
    assert stats["rules"] == 1 and stats["fired"] == 0


async def test_assistant_tools_use_store_first_snapshots_with_real_pg(pg_api, monkeypatch):
    _client, factory = pg_api
    ctx = assistant_tools.ToolContext(registry=CitationRegistry(), session_factory=factory, today=date(2026, 9, 22))

    down = {"flag": False}

    async def fake_signals(ticker):
        if down["flag"]:
            return {"ticker": ticker, "signals": {}, "error": "down", "error_status": 503}
        return {"ticker": ticker, "signals": {"summary": {"recommendation": "BUY", "buy": 12, "neutral": 8, "sell": 2}}}

    async def fake_markets():
        if down["flag"]:
            return {"instruments": [], "error": "down", "error_status": 503}
        return {"as_of": "2026-09-22", "instruments": [{"key": "usdtry", "name": "USD/TRY", "last": 40.5, "change_percent": 0.2}]}

    async def fake_calendar(countries, **kwargs):
        if down["flag"]:
            return {"calendar": [], "providers": [], "unavailable_months": ["2026-09"], "available": False}
        return {"as_of": "2026-09-22", "providers": ["tradingview"], "unavailable_months": [], "calendar": [{"Event": "TCMB PPK", "Country": "TR"}]}

    empty_macro_calls = 0

    async def fake_empty_macro():
        nonlocal empty_macro_calls
        empty_macro_calls += 1
        return {"error": "down", "error_status": 503}

    async def forbid_live_macro():
        raise AssertionError("unmocked macro_adapter live call must not run")

    monkeypatch.setattr(assistant_tools, "get_ta_signals", fake_signals)
    monkeypatch.setattr(assistant_tools, "get_market_snapshot", fake_markets)
    monkeypatch.setattr(assistant_tools, "get_economic_calendar", fake_calendar)
    monkeypatch.setattr(assistant_tools, "get_policy_rate", fake_empty_macro)
    monkeypatch.setattr(assistant_tools, "get_inflation", fake_empty_macro)
    monkeypatch.setattr(macro_service.macro_adapter, "get_policy_rate", forbid_live_macro)
    monkeypatch.setattr(macro_service.macro_adapter, "get_inflation", forbid_live_macro)

    # First calls populate snapshots
    t1 = await assistant_tools.run_tool("get_technical_summary", '{"ticker": "THYAO"}', ctx)
    assert t1["summary"]["signal"] == "al sinyali"
    m1 = await assistant_tools.run_tool("get_macro_overview", "{}", ctx)
    assert m1["markets"]["instruments"][0]["key"] == "usdtry"
    assert empty_macro_calls == 2  # once for policy, once for inflation (no duplicate fallback)
    c1 = await assistant_tools.run_tool(
        "get_economic_calendar", '{"start": "2026-09-22", "end": "2026-09-29", "countries": "TR"}', ctx
    )
    assert c1["count"] == 1

    # Upstream outage + TTL=0 -> assistant tools still succeed via stale snapshots!
    down["flag"] = True
    monkeypatch.setattr(technical, "TTL_TECHNICAL", 0)
    monkeypatch.setattr(macro_service.markets_adapter, "TTL_MARKET_SNAPSHOT", 0)
    monkeypatch.setattr(macro_service.calendar_adapter, "TTL_CALENDAR", 0)

    t2 = await assistant_tools.run_tool("get_technical_summary", '{"ticker": "THYAO"}', ctx)
    assert t2["summary"]["signal"] == "al sinyali"
    m2 = await assistant_tools.run_tool("get_macro_overview", "{}", ctx)
    assert m2["markets"]["instruments"][0]["key"] == "usdtry"
    c2 = await assistant_tools.run_tool(
        "get_economic_calendar", '{"start": "2026-09-22", "end": "2026-09-29", "countries": "TR"}', ctx
    )
    assert c2["count"] == 1


def test_apply_meta_headers_handles_none_and_full_meta():
    class DummyResponse:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

    resp = DummyResponse()
    apply_meta_headers(resp, None)
    assert resp.headers == {}

    meta = DataMeta(
        source="tradingview",
        as_of="2026-09-22",
        fetched_at=datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc),
        served_from="stale",
        stale=True,
        delay_seconds=900,
        notes=["Sağlayıcıya ulaşılamadı"],
    )
    apply_meta_headers(resp, meta)
    assert resp.headers["X-Data-Source"] == "tradingview"
    assert resp.headers["X-Data-Served-From"] == "stale"
    assert resp.headers["X-Data-Stale"] == "true"
    assert resp.headers["X-Data-As-Of"] == "2026-09-22"
    assert resp.headers["X-Data-Delay-Seconds"] == "900"
    assert resp.headers["X-Data-Meta"].isascii()
    assert json.loads(resp.headers["X-Data-Meta"])["stale"] is True


async def test_snapshots_read_through_degrades_to_live_when_db_unavailable():
    class BrokenFactory:
        def __call__(self):
            return self

        async def __aenter__(self):
            raise ConnectionRefusedError("db down")

        async def __aexit__(self, *exc):
            return False

    async def live_fetch():
        return {"ok": True, "as_of": "2026-09-22"}

    result = await snapshots.read_through(
        "m3:db_down",
        live_fetch,
        kind="test",
        source="tradingview",
        max_age=timedelta(minutes=5),
        session_factory=BrokenFactory(),
        as_of=lambda p: p.get("as_of"),
    )
    assert result["ok"] is True
    assert result["meta"]["served_from"] == "live"
    assert result["meta"]["as_of"] == "2026-09-22"


async def test_start_background_refresh_tracks_and_cancels_tasks(monkeypatch):
    gate = asyncio.Event()

    async def hanging_refresh(ticker, **kwargs):
        await gate.wait()
        return fundamentals_service.RefreshResult(ticker=ticker, ok=True)

    monkeypatch.setattr(fundamentals_service, "refresh_company_statements", hanging_refresh)
    fundamentals_service.start_background_refresh("THYAO")
    state = fundamentals_service._state.bind()
    assert any(t.get_name() == "fundamentals-bg:THYAO" for t in state.background_tasks)

    await fundamentals_service.cancel_background_tasks()
    await asyncio.sleep(0)
    assert not any(t.get_name() == "fundamentals-bg:THYAO" for t in state.background_tasks)


async def test_statements_and_ratios_for_api_live_refresh_reads_new_rows_without_session_commit(
    pg_api, pg_session, monkeypatch
):
    _client, factory = pg_api
    company = Company(id=uuid.uuid4(), ticker="GARAN", legal_name="GARANTI", display_name="GARAN", tracking_tier="core")
    pg_session.add(company)
    await pg_session.commit()

    commit_called = 0
    expire_called = 0

    async def forbid_commit():
        nonlocal commit_called
        commit_called += 1

    def forbid_expire():
        nonlocal expire_called
        expire_called += 1

    monkeypatch.setattr(pg_session, "commit", forbid_commit)
    monkeypatch.setattr(pg_session, "expire_all", forbid_expire)

    async def fake_fetch(ticker, fy=12):
        return KAP, ISY, None, None

    async def empty_market(tickers, **kwargs):
        return {}

    monkeypatch.setattr(fundamentals_service, "fetch_sources", fake_fetch)
    monkeypatch.setattr(fundamentals_service, "load_market_inputs", empty_market)

    # Cold store -> live refresh in factory session -> caller session sees new rows with zero commit/expire_all!
    stmts, stmt_meta = await fundamentals_service.statements_for_api(pg_session, company, session_factory=factory)
    assert stmt_meta.served_from == "live" and stmt_meta.stale is False
    assert len(stmts) == 18
    assert not sa_inspect(company).expired and company.ticker == "GARAN"

    # Ratios were already computed by the refresh -> store hit
    ratios, ratio_meta = await fundamentals_service.ratios_for_api(pg_session, company, session_factory=factory)
    assert ratio_meta.served_from == "store" and len(ratios) > 0
    assert commit_called == 0 and expire_called == 0



def test_chart_snapshot_write_failure_does_not_pause_quote_and_bar_writes():
    market_service.reset_store_circuit()
    try:
        market_service._mark_store_down("write_chart_snapshot", TimeoutError("slow jsonb upsert"))
        assert market_service.store_available("write_chart_snapshot") is False
        assert market_service.store_available("write_quotes") is True
        assert market_service.store_available("write_bars") is True
    finally:
        market_service.reset_store_circuit()


async def test_refresh_many_rereads_an_empty_reference_after_each_company(pg_api, pg_session, monkeypatch):
    """Fresh store: the batch's own İş Yatırım evidence must reach later companies' IAS 29 reference."""
    _client, factory = pg_api
    companies = [
        Company(id=uuid.uuid4(), ticker=t, legal_name=t, display_name=t, tracking_tier="core")
        for t in ("DDDD", "EEEE", "FFFF")
    ]
    pg_session.add_all(companies)
    await pg_session.commit()

    answers = iter([{}, {"2025/06": 0.75695}, {"2025/06": 0.75695}])
    seen_refs: list[Any] = []

    async def fake_ref(session):
        return next(answers)

    async def fake_fetch(ticker, fy=12):
        return KAP, ISY, None, None

    orig_persist = fundamentals_service.persist_refresh

    async def spy_persist(session, company, **kwargs):
        seen_refs.append(kwargs.get("reference"))
        return await orig_persist(session, company, **kwargs)

    monkeypatch.setattr(fundamentals_service.settings, "fundamentals_isy_concurrency", 1)
    monkeypatch.setattr(fundamentals_service, "restatement_reference", fake_ref)
    monkeypatch.setattr(fundamentals_service, "fetch_sources", fake_fetch)
    monkeypatch.setattr(fundamentals_service, "persist_refresh", spy_persist)

    results = await fundamentals_service.refresh_many(companies, compute_ratios=False, session_factory=factory)
    assert len(results) == 3
    assert seen_refs[0] == {} and seen_refs[1:] == [{"2025/06": 0.75695}] * 2
