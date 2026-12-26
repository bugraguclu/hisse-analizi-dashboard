"""Shared response cache: sharing, refresh, limits and what must never be cached."""

import asyncio
import time

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from structlog.testing import capture_logs

from src.api import response_cache
from src.api.app import app as real_app
from src.api.response_cache import CachedResponse, ResponseCacheMiddleware, ResponseStore, policy_for
from src.core.config import settings


class Backend:
    def __init__(self) -> None:
        self.calls = 0
        self.status = 200
        self.delay = 0.0
        self.raises = False

    async def endpoint(self, request: Request) -> JSONResponse:
        self.calls += 1
        call = self.calls
        await asyncio.sleep(self.delay)
        if self.raises:
            raise RuntimeError("boom")
        return JSONResponse({"call": call}, self.status, headers={"X-Total-Count": "7"})


@pytest.fixture
def backend(monkeypatch) -> Backend:
    monkeypatch.setattr(settings, "response_cache_enabled", True)
    return Backend()


@pytest.fixture
def client(backend: Backend) -> httpx.AsyncClient:
    app = Starlette(routes=[Route("/{path:path}", backend.endpoint, methods=["GET", "POST"])])
    transport = httpx.ASGITransport(app=ResponseCacheMiddleware(app), raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def _age(monkeypatch, seconds: float) -> None:
    now = time.monotonic()  # the event loop keeps its own clock
    monkeypatch.setattr(response_cache, "_now", lambda: now + seconds)


async def test_repeated_requests_share_one_answer_with_its_headers(client, backend):
    first, second = await client.get("/events?limit=5"), await client.get("/events?limit=5")
    assert first.json() == second.json() == {"call": 1}
    assert second.headers["x-total-count"] == "7"
    assert second.headers["cache-control"] == "public, max-age=0, s-maxage=10"
    assert (await client.get("/events?limit=6")).json() == {"call": 2}  # another URL


async def test_concurrent_misses_run_the_endpoint_once(client, backend):
    backend.delay = 0.05
    answers = await asyncio.gather(*(client.get("/events/facets") for _ in range(20)))
    assert {answer.json()["call"] for answer in answers} == {1}
    assert backend.calls == 1


async def test_the_shared_run_survives_the_first_client_leaving(client, backend):
    backend.delay = 0.05
    first = asyncio.create_task(client.get("/events"))
    await asyncio.sleep(0.01)
    second = asyncio.create_task(client.get("/events"))
    await asyncio.sleep(0.01)
    first.cancel()
    assert (await second).json() == {"call": 1}


async def test_stale_answer_is_served_while_one_refresh_runs(client, backend, monkeypatch):
    await client.get("/events")
    _age(monkeypatch, 15)
    stale = await asyncio.gather(*(client.get("/events") for _ in range(5)))
    assert {answer.json()["call"] for answer in stale} == {1}
    assert stale[0].headers["age"] == "15"
    await asyncio.sleep(0.01)
    assert backend.calls == 2
    assert (await client.get("/events")).json() == {"call": 2}


async def test_failed_refresh_keeps_the_stale_answer_and_backs_off(client, backend, monkeypatch):
    await client.get("/events")
    backend.status = 503
    _age(monkeypatch, 15)
    for _ in range(3):
        assert (await client.get("/events")).json() == {"call": 1}
        await asyncio.sleep(0.01)
    assert backend.calls == 2  # one failed refresh, then a pause
    _age(monkeypatch, 60)
    assert (await client.get("/events")).status_code == 503  # too old to pretend


async def test_failed_refresh_does_not_log_what_was_searched(client, backend, monkeypatch):
    await client.get("/events?search=ahmet+yilmaz")
    backend.status = 503
    _age(monkeypatch, 15)
    with capture_logs() as logs:
        await client.get("/events?search=ahmet+yilmaz")
        await asyncio.sleep(0.05)
    assert [entry["path"] for entry in logs if entry["event"] == "response_cache_refresh_failed"] == ["/events"]
    assert "yilmaz" not in str(logs)


async def test_an_expired_answer_is_not_served(client, backend, monkeypatch):
    await client.get("/events")
    _age(monkeypatch, 31)
    assert (await client.get("/events")).json() == {"call": 2}


async def test_errors_are_not_cached(client, backend):
    backend.status = 502
    assert (await client.get("/events")).status_code == 502
    backend.status = 200
    assert (await client.get("/events")).status_code == 200
    backend.raises = True
    assert (await client.get("/companies")).status_code == 500
    backend.raises = False
    assert (await client.get("/companies")).status_code == 200


async def test_unchanged_answer_is_304(client):
    first = await client.get("/events")
    etag = first.headers["etag"]
    again = await client.get("/events", headers={"If-None-Match": f'"other", {etag}'})
    assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == etag
    assert (await client.get("/events", headers={"If-None-Match": '"other"'})).status_code == 200


async def test_another_clients_rate_limit_is_not_shared(client, backend):
    backend.delay, backend.status = 0.02, 429
    leader, follower = await asyncio.gather(client.get("/stats"), client.get("/stats"))
    assert leader.status_code == 429
    assert follower.json() == {"call": 2}  # the follower asked for itself


async def test_cached_answers_have_their_own_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_cached", "3/minute")
    codes = [(await client.get("/events")).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


async def test_posts_and_unlisted_paths_are_never_cached(client, backend):
    for _ in range(2):
        await client.post("/market/screener")
        await client.get("/me/alerts")
    assert backend.calls == 4


@pytest.mark.parametrize(
    "path",
    [
        "/me/alerts", "/me/notes", "/me/alerts/deliveries", "/push/config", "/assistant/status", "/admin/data/refresh",
        "/notifications", "/outbox", "/health", "/health/ready", "/stats/hit", "/client-errors", "/market/search",
        "/events/4eef0646-8800-4551-bc2c-4730aafe1503/content",
    ],
)
def test_personal_admin_and_health_paths_have_no_policy(path):
    assert policy_for(path) is None


def test_no_cached_route_depends_on_a_request_header():
    """A cached answer is shared between visitors, so it may depend on nothing but the URL."""
    checked = 0
    for path, operations in real_app.openapi()["paths"].items():
        concrete = path.replace("{ticker}", "THYAO").replace("{symbol}", "XU100").replace("{currency}", "USD").replace("{key}", "usdtry")
        if "get" not in operations or policy_for(concrete) is None:
            continue
        checked += 1
        operation = operations["get"]
        assert not operation.get("security"), path
        assert not [p for p in operation.get("parameters", []) if p["in"] in ("header", "cookie")], path
    assert checked > 40


def test_store_is_bounded_by_bytes():
    store = ResponseStore()
    for index in range(100):
        store.put(str(index), CachedResponse(200, [], b"x" * 9000), max_bytes=100_000)
    assert store.bytes <= 100_000 and 0 < len(store) < 100
    assert store.get("99") is not None and store.get("0") is None
    store.put("huge", CachedResponse(200, [], b"x" * 50_000), max_bytes=100_000)
    assert store.get("huge") is None and store.get("99") is not None
