"""The server half of the timing standard (``src.core.latency``): nobody waits for what is not needed.

A stored copy goes out early while the provider is slow, the fetch it started is not lost, and an
answer that is about to be replaced is not kept by the response cache.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import update
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from scripts.latency_report import report
from src.adapters import fundamentals_reference as fr
from src.adapters import fundamentals_snapshot
from src.adapters.utils import adapter_cache, cached
from src.api.app import app
from src.api.response_cache import ResponseCacheMiddleware
from src.core.config import settings
from src.core.latency import BUDGETS, REFRESHING_NOTE, budget_for
from src.core.meta import DataMeta
from src.core.time import utcnow
from src.db.models import Company, DataSnapshot, Dividend
from src.services import reference_service, snapshots

WAIT = 0.05


class Provider:
    """A shared adapter fetch, as every provider call is; answers only once ``ready`` is set."""

    def __init__(self, prefix: str, answer) -> None:
        self.ready = asyncio.Event()
        self.calls = 0

        async def fetch(*_args):
            self.calls += 1
            await self.ready.wait()
            return answer

        self.fetch = cached(60, prefix)(fetch)

    async def answers(self) -> None:
        self.ready.set()
        await asyncio.sleep(0.05)  # the background task stores its result


@pytest.fixture(autouse=True)
def _empty_adapter_cache():
    adapter_cache.clear()
    yield
    adapter_cache.clear()


async def _store(session, key: str, value: int, age: timedelta) -> None:
    await snapshots.put(session, key, {"value": value}, kind="t", source="tv")
    await session.execute(update(DataSnapshot).where(DataSnapshot.key == key).values(fetched_at=utcnow() - age))
    await session.commit()


async def _read(session, key, provider, copy_wait=WAIT):
    # The outer limit only ends a test that would wait for ever.
    return await asyncio.wait_for(
        snapshots.read_through(
            key, provider.fetch, kind="t", source="tv", max_age=timedelta(minutes=5), session=session, copy_wait=copy_wait
        ),
        60,
    )


async def test_a_recent_copy_goes_out_early_and_the_fetch_is_not_lost(pg_session):
    await _store(pg_session, "lat:early", 1, timedelta(hours=1))
    provider = Provider("lat_early", {"value": 2})

    early = await _read(pg_session, "lat:early", provider)
    assert early["value"] == 1 and not provider.ready.is_set()
    assert early["meta"]["refreshing"] is True and early["meta"]["served_from"] == "stale"
    assert early["meta"]["notes"] == [REFRESHING_NOTE]

    await provider.answers()
    fresh = await _read(pg_session, "lat:early", provider)
    assert fresh["value"] == 2 and "refreshing" not in fresh["meta"]
    assert provider.calls == 1  # the abandoned wait did not start the work over


@pytest.mark.parametrize(
    ("age", "copy_wait"),
    [(timedelta(days=2), WAIT), (None, WAIT), (timedelta(hours=1), None)],
    ids=["old copy", "no copy", "assistant and workers"],
)
async def test_otherwise_the_new_answer_is_waited_for(pg_session, age, copy_wait):
    if age is not None:
        await _store(pg_session, "lat:wait", 1, age)
    provider = Provider("lat_wait", {"value": 2})
    reading = asyncio.create_task(_read(pg_session, "lat:wait", provider, copy_wait))
    await asyncio.sleep(WAIT * 4)
    assert not reading.done()
    provider.ready.set()
    payload = await reading
    assert payload["value"] == 2 and payload["meta"]["served_from"] == "live"


async def test_reference_records_go_out_early_then_new(pg_session, monkeypatch):
    pg_session.add(Company(ticker="THYAO", legal_name="THYAO A.O.", display_name="THYAO", tracking_tier="core"))
    await pg_session.commit()
    payment = fr.DividendRecord(date(2025, 9, 2), Decimal("344.2"), Decimal("292.57"), Decimal("4750000000"))
    bundle = fr.SermayeBundle(dividends=[payment], capital_increases=[], recommendation=None)

    quick, slow = Provider("lat_quick", bundle), Provider("lat_slow", bundle)
    quick.ready.set()

    async def listed(ticker):
        return None

    monkeypatch.setattr(reference_service, "_require_listed", listed)
    monkeypatch.setattr(reference_service, "fetch_sermaye", quick.fetch)
    first, _ = await reference_service.get_dividends(pg_session, "THYAO", copy_wait=WAIT)
    await pg_session.execute(update(Dividend).values(fetched_at=utcnow() - timedelta(days=3)))
    await pg_session.commit()

    monkeypatch.setattr(reference_service, "fetch_sermaye", slow.fetch)
    early, meta = await reference_service.get_dividends(pg_session, "THYAO", copy_wait=WAIT)
    assert not slow.ready.is_set()
    assert early == first
    assert meta.refreshing and meta.stale and meta.notes == [REFRESHING_NOTE]

    await slow.answers()
    _, meta = await reference_service.get_dividends(pg_session, "THYAO", copy_wait=WAIT)
    assert meta.served_from == "live" and not meta.refreshing


async def test_the_quote_does_not_wait_for_the_company_card(monkeypatch):
    ready = asyncio.Event()
    ready.set()

    async def card(ticker):
        await ready.wait()
        return {"free_float": 50.4, "foreign_ratio": 31.0, "market_cap": 1e12}

    monkeypatch.setattr(fundamentals_snapshot, "_get_company_metrics", card)
    assert (await fundamentals_snapshot._company_metrics_or_empty("THYAO"))["market_cap"] == 1e12

    ready.clear()
    monkeypatch.setattr(fundamentals_snapshot, "EXTRA_WAIT_SECONDS", WAIT)
    late = await fundamentals_snapshot._company_metrics_or_empty("THYAO")
    assert late == {"free_float": 50.4, "foreign_ratio": 31.0}  # never a market value of another moment
    assert await fundamentals_snapshot._company_metrics_or_empty("GARAN") == {}


def test_refreshing_is_only_sent_when_true():
    meta = DataMeta(source="kap", fetched_at=utcnow())
    assert "refreshing" not in meta.to_dict()
    assert DataMeta(source="kap", fetched_at=utcnow(), refreshing=True).to_dict()["refreshing"] is True


async def test_an_answer_about_to_be_replaced_is_not_kept(monkeypatch):
    monkeypatch.setattr(settings, "response_cache_enabled", True)
    answers = [{"v": 1, "meta": {"refreshing": True}}, {"v": 2, "meta": {}}, {"v": 3, "meta": {}}]

    async def endpoint(request):
        return JSONResponse(answers.pop(0))

    inner = Starlette(routes=[Route("/{path:path}", endpoint)])
    transport = httpx.ASGITransport(app=ResponseCacheMiddleware(inner))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await client.get("/fundamentals/THYAO/dividends")
        assert first.json()["v"] == 1 and first.headers["cache-control"].endswith("s-maxage=0")
        assert (await client.get("/fundamentals/THYAO/dividends")).json()["v"] == 2
        assert (await client.get("/fundamentals/THYAO/dividends")).json()["v"] == 2  # this one is kept


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("/market/search", "search"),
        ("/market/snapshot", "quote"),
        ("/events/latest", "feed"),
        ("/news/THYAO", "feed"),
        ("/market/ticker/THYAO/history", "chart"),
        ("/macro/markets/usdtry/history", "chart"),
        ("/technical/THYAO/signals", "technical"),
        ("/market/screener/universe", "table"),
        ("/macro/calendar", "table"),
        ("/fundamentals/THYAO/live-ratios", "company"),
        ("/companies/THYAO", "company"),
    ],
)
def test_every_kind_of_request_has_a_standard(path, name):
    budget = budget_for(path)
    assert budget is not None and budget.name == name


def test_public_data_routes_are_covered():
    """A new endpoint needs a place in the standard (or a reason to be left out)."""
    left_out = ("/admin", "/auth", "/health", "/me", "/assistant", "/docs", "/redoc", "/openapi", "/metrics", "/stats")
    paths = {r.path for r in app.routes if "GET" in getattr(r, "methods", ())} - {"/"}
    paths = {path for path in paths if not path.startswith(left_out)}
    missing = [p for p in sorted(paths) if budget_for(_example(p)) is None]
    assert missing == []


def _example(path: str) -> str:
    return "/".join("THYAO" if part.startswith("{") else part for part in path.split("/"))


def test_report_compares_the_log_with_the_standard():
    line = 'api-1 | {{"event": "http_request", "method": "GET", "path": "{}", "status": 200, "duration_ms": {}}}'
    lines = [line.format("/fundamentals/THYAO/dividends", ms) for ms in (100, 200, 9000, 9500)]
    lines += [line.format("/events/latest", 20), "api-1 | not json", '{"event": "other"}']
    text = report(lines)
    company = next(row for row in text.splitlines() if row.startswith("company"))
    feed = next(row for row in text.splitlines() if row.startswith("feed"))
    assert "YAVAŞ" in company and "THYAO" not in text  # no ticker leaves the server
    assert "tamam" in feed
    assert {b.name for b in BUDGETS} >= {"company", "feed"}
