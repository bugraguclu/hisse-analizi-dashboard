"""/market/search and POST /market/screener against the real snapshot store."""

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from src.api import routers_market
from src.api.app import app as real_app
from src.db.models import Company, DataSnapshot
from src.db.session import get_db


@pytest.fixture
async def client(pg_factory):
    async def override_db():
        async with pg_factory() as session:
            yield session

    app = FastAPI()
    app.include_router(routers_market.market_router)
    app.dependency_overrides[get_db] = override_db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def _snapshots(pg_factory) -> list[DataSnapshot]:
    async with pg_factory() as db:
        return list((await db.execute(select(DataSnapshot))).scalars())


async def test_empty_search_answer_is_not_stored_and_uses_the_company_list(client, pg_factory, monkeypatch):
    async with pg_factory() as db:
        db.add(Company(ticker="THYAO", legal_name="TÜRK HAVA YOLLARI A.O.", display_name="THY"))
        await db.commit()
    live: list[dict] = []  # borsapy returns an empty list when TradingView is down

    async def search(query):
        return {"query": query, "results": live}

    monkeypatch.setattr(routers_market, "search_symbol", search)

    found = (await client.get("/market/search?q=thyao")).json()
    assert [row["symbol"] for row in found["results"]] == ["THYAO"]
    assert found["meta"]["served_from"] == "stale"

    unknown = (await client.get("/market/search?q=yeniarz")).json()
    assert unknown["results"] == []
    assert (unknown["meta"]["served_from"], unknown["meta"]["stale"]) == ("live", False)
    assert await _snapshots(pg_factory) == []

    # The provider is back: the next search shows it at once.
    live.append({"symbol": "YENIA", "name": "Yeni Arz"})
    recovered = (await client.get("/market/search?q=yeniarz")).json()
    assert [row["symbol"] for row in recovered["results"]] == ["YENIA"]
    assert len(await _snapshots(pg_factory)) == 1


@pytest.fixture
def screens(monkeypatch):
    calls: list[dict | None] = []

    async def screen(filters=None):
        calls.append(filters)
        return {"filters": filters or {}, "results": [{"symbol": "THYAO"}]}

    monkeypatch.setattr(routers_market, "screen_stocks", screen)
    return calls


async def test_visitor_text_never_reaches_the_shared_default_screen(client, pg_factory, screens):
    assert (await client.post("/market/screener", json={"MESAJ: yabancı metin": None})).status_code == 400
    assert await _snapshots(pg_factory) == []

    # Known names without a value ask for the default list: same row, kind and lifetime as GET.
    assert (await client.post("/market/screener", json={"pe_max": None})).status_code == 200
    (row,) = await _snapshots(pg_factory)
    assert (row.kind, row.payload["filters"]) == ("market.screener", {})
    assert (row.expires_at - row.fetched_at).days == 7
    assert screens == [None]


async def test_only_checked_filters_are_stored(client, pg_factory, screens):
    response = await client.post("/market/screener", json={"price_earnings_ttm": [None, 10], "sector": None})
    assert response.status_code == 200
    assert screens == [{"pe_max": 10, "pe_min": 0}]
    (row,) = await _snapshots(pg_factory)
    assert (row.kind, row.payload["filters"]) == ("market.screener.filtered", {"pe_max": 10, "pe_min": 0})


async def test_filtered_screener_has_its_own_request_limit(monkeypatch):
    async def read_through(*args, **kwargs):
        return {"results": []}

    async def no_db():
        yield None

    monkeypatch.setattr(routers_market.snapshots, "read_through", read_through)
    monkeypatch.setitem(real_app.dependency_overrides, get_db, no_db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=real_app), base_url="http://test") as http:
        codes = [(await http.post("/market/screener", json={"pe_max": 10 + i})).status_code for i in range(21)]
        assert codes == [200] * 20 + [429]
        assert (await http.get("/market/screener")).status_code == 200
