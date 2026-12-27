"""Two API replicas (and the worker) over one Redis: they must count, wait and refresh together,
and carry on alone when Redis goes away. Redis is ``fakeredis`` here (Lua included)."""

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import Depends, FastAPI
from limits import parse
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from src.adapters import fundamentals_common as fc
from src.adapters.utils import MarketDataError
from src.api import dependencies, limiter as limiter_module, response_cache, routers_assistant
from src.api.limiter import RATE_LIMIT_DETAIL, ClientLimiter, client_ip_key
from src.api.response_cache import ResponseCacheMiddleware, SharedResponses
from src.core import shared_store as store_module
from src.core.config import Settings, settings
from src.core.shared_store import SharedStore, StoreUnavailable

fakeredis = pytest.importorskip("fakeredis")
pytest.importorskip("lupa")


@pytest.fixture
def redis_server() -> Any:
    return fakeredis.FakeServer()


@pytest.fixture
def new_store(redis_server) -> Callable[[], SharedStore]:
    """One call = one more process connected to the same Redis."""
    return lambda: SharedStore(connect=lambda: fakeredis.FakeAsyncRedis(server=redis_server))


async def _settle(*stores: SharedStore) -> None:
    for store in stores:
        while store._tasks:
            await asyncio.gather(*store._tasks, return_exceptions=True)


# --- the store itself -------------------------------------------------------------------------


async def test_without_redis_url_nothing_is_contacted(monkeypatch):
    monkeypatch.setattr(settings, "redis_url", "")
    store = SharedStore()
    assert store.enabled is False
    with pytest.raises(StoreUnavailable):
        await store.run(lambda redis: redis.ping())
    assert store._client is None


async def test_an_outage_costs_one_failure_then_recovers_by_itself(redis_server, new_store, monkeypatch):
    warnings: list[str] = []
    monkeypatch.setattr(
        store_module, "logger", SimpleNamespace(warning=lambda event, **_: warnings.append(event), info=lambda *_, **__: None)
    )
    monkeypatch.setattr(store_module, "RETRY_SECONDS", 0.05)
    store, calls = new_store(), 0

    async def ping(redis):
        nonlocal calls
        calls += 1
        return await redis.ping()

    assert await store.run(ping)
    redis_server.connected = False
    for _ in range(20):
        with pytest.raises(StoreUnavailable):
            await store.run(ping)
    assert calls == 2  # only the first failure touched the network
    await asyncio.sleep(0.06)
    with pytest.raises(StoreUnavailable):  # starts a probe, which fails too
        await store.run(ping)
    await _settle(store)
    assert warnings == ["shared_store_unavailable"]  # once per interval

    redis_server.connected = True
    await asyncio.sleep(0.06)
    with pytest.raises(StoreUnavailable):
        await store.run(ping)  # never waits for the probe
    await _settle(store)
    assert await store.run(ping)


async def test_a_hanging_redis_delays_one_request_by_the_timeout_only():
    store = SharedStore(connect=lambda: SimpleNamespace())
    loop = asyncio.get_running_loop()
    started = loop.time()
    with pytest.raises(StoreUnavailable):
        await store.run(lambda _redis: asyncio.sleep(60), timeout=0.05)
    for _ in range(50):
        with pytest.raises(StoreUnavailable):
            await store.run(lambda _redis: asyncio.sleep(60), timeout=0.05)
    assert loop.time() - started < 1.0


async def test_a_cancelled_caller_does_not_mark_the_store_down(new_store):
    store = new_store()
    task = asyncio.create_task(store.run(lambda _redis: asyncio.sleep(60), timeout=30))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await store.run(lambda redis: redis.ping())


def test_redis_url_is_validated():
    assert Settings(redis_url=" redis://redis:6379/0 ").redis_url == "redis://redis:6379/0"
    with pytest.raises(ValueError, match="REDIS_URL"):
        Settings(redis_url="localhost:6379")


# --- rate limits ------------------------------------------------------------------------------


def _limited_app(store: SharedStore, limit: str) -> httpx.AsyncClient:
    limiter = ClientLimiter(key_func=client_ip_key, store=store)
    app = FastAPI()

    @app.post("/ask")
    @limiter.limit(lambda: limit)
    async def ask(request: Request, body: dict) -> dict:
        return body

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_route_limit_is_one_for_all_replicas(new_store):
    a, b = _limited_app(new_store(), "100/minute;4/day"), _limited_app(new_store(), "100/minute;4/day")
    codes = [(await client.post("/ask", json={"q": 1})).status_code for client in (a, b, a, b, a, b)]
    assert codes == [200, 200, 200, 200, 429, 429]
    refused = await b.post("/ask", json={"q": 1})
    assert refused.json() == {"detail": RATE_LIMIT_DETAIL}
    assert 86_000 < int(refused.headers["retry-after"]) <= 86_400


async def test_shared_window_starts_with_its_first_hit_and_expires(new_store):
    limiter = ClientLimiter(key_func=client_ip_key, store=new_store())
    item = parse("1/second")
    assert await limiter.shared_retry_after(item, "c") is None
    assert await limiter.shared_retry_after(item, "c") == 1
    assert await limiter.shared_retry_after(item, "someone else") is None
    await asyncio.sleep(1.05)
    assert await limiter.shared_retry_after(item, "c") is None


async def test_redis_failing_midway_leaves_the_limit_of_each_replica(redis_server, new_store):
    client = _limited_app(new_store(), "3/minute")
    assert (await client.post("/ask", json={})).status_code == 200
    redis_server.connected = False
    codes = [(await client.post("/ask", json={})).status_code for _ in range(3)]
    assert codes == [200, 200, 429]  # goes on from this replica's own count, not from zero


async def test_cached_answers_are_reported_in_batches_without_waiting(new_store, monkeypatch):
    a, b = (ClientLimiter(key_func=client_ip_key, store=new_store()) for _ in range(2))
    item, commands = parse("1500/minute"), 0
    original = SharedStore.run

    async def counting(self, command, *args, **kwargs):
        nonlocal commands
        commands += 1
        return await original(self, command, *args, **kwargs)

    monkeypatch.setattr(SharedStore, "run", counting)

    async def served(limiter: ClientLimiter, hits: int) -> int:
        answers = 0
        for _ in range(hits):
            if limiter.limiter.hit(item, "cached", "c") and limiter.reported_retry_after(item, "cached", "c") is None:
                answers += 1
            await _settle(limiter.store)
        return answers

    assert await served(a, 1000) == 1000
    assert commands == 1000 // 30
    # Together 1500, plus at most one unreported batch per replica and the one that found out.
    assert 500 <= await served(b, 1000) <= 500 + 3 * 30


async def test_admin_password_guesses_are_counted_together(new_store, monkeypatch):
    monkeypatch.setattr(settings, "admin_api_key", "x" * 32)
    request = SimpleNamespace(client=SimpleNamespace(host="203.0.113.7"), headers=httpx.Headers())
    request.headers.getlist = lambda _name: []  # type: ignore[attr-defined]
    replicas = [ClientLimiter(key_func=client_ip_key, store=new_store()) for _ in range(2)]
    codes = []
    for attempt in range(12):
        monkeypatch.setattr(dependencies, "limiter", replicas[attempt % 2])
        with pytest.raises(dependencies.HTTPException) as refused:
            await dependencies.require_admin(request, api_key="wrong")  # type: ignore[arg-type]
        codes.append(refused.value.status_code)
    assert codes == [403] * 10 + [429] * 2


async def test_site_wide_limit_is_shared(new_store, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_default", "3/minute")
    app = FastAPI(dependencies=[Depends(limiter_module.enforce_default_rate_limit)])

    @app.get("/x")
    async def x() -> int:
        return 1

    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    replicas = [ClientLimiter(key_func=client_ip_key, store=new_store()) for _ in range(2)]
    codes = []
    for request in range(5):
        monkeypatch.setattr(limiter_module, "limiter", replicas[request % 2])
        codes.append((await client.get("/x")).status_code)
    assert codes == [200, 200, 200, 429, 429]


# --- assistant slots --------------------------------------------------------------------------


async def test_assistant_slots_are_counted_across_replicas(new_store, monkeypatch):
    monkeypatch.setattr(settings, "assistant_max_concurrent", 2)
    a, b = routers_assistant._Slots(new_store()), routers_assistant._Slots(new_store())
    first, second = await a.acquire(), await b.acquire()
    assert first and second
    assert await a.acquire() is None and await b.acquire() is None
    assert (a.used, b.used) == (1, 1)  # a refused request keeps nothing
    first.release()
    await first.aclose()  # both ends of the response release it
    await _settle(a.store)
    assert await b.acquire() is not None
    assert await a.acquire() is None


async def test_a_dead_replica_frees_its_slots(new_store, monkeypatch):
    monkeypatch.setattr(settings, "assistant_max_concurrent", 1)
    monkeypatch.setattr(settings, "assistant_total_timeout_seconds", 0.05)
    monkeypatch.setattr(routers_assistant, "_SLOT_LEASE_MARGIN_SECONDS", 0.05)
    dead, alive = routers_assistant._Slots(new_store()), routers_assistant._Slots(new_store())
    assert await dead.acquire()
    assert await alive.acquire() is None
    await asyncio.sleep(0.12)
    assert await alive.acquire()


async def test_slots_without_redis_fall_back_to_each_replica(redis_server, new_store, monkeypatch):
    monkeypatch.setattr(settings, "assistant_max_concurrent", 1)
    a, b = routers_assistant._Slots(new_store()), routers_assistant._Slots(new_store())
    redis_server.connected = False
    slot = await a.acquire()
    assert slot and await b.acquire()  # open: one each
    assert await a.acquire() is None  # but never unlimited
    slot.release()
    assert a.used == 0


async def test_slots_released_during_an_outage_are_free_again_after_it(redis_server, new_store, monkeypatch):
    monkeypatch.setattr(settings, "assistant_max_concurrent", 1)
    monkeypatch.setattr(store_module, "RETRY_SECONDS", 0.02)
    monkeypatch.setattr(routers_assistant, "RETRY_SECONDS", 0.02)
    slots = routers_assistant._Slots(new_store())
    slot = await slots.acquire()
    assert slot
    redis_server.connected = False
    slot.release()
    await asyncio.sleep(0.1)
    redis_server.connected = True
    async with asyncio.timeout(5):
        await _settle(slots.store)
    assert await slots.acquire()


async def test_a_client_that_leaves_while_asking_keeps_no_slot(monkeypatch):
    monkeypatch.setattr(settings, "assistant_max_concurrent", 1)
    slots = routers_assistant._Slots(SharedStore(connect=lambda: SimpleNamespace(eval=lambda *_: asyncio.sleep(60))))
    task = asyncio.create_task(slots.acquire())
    await asyncio.sleep(0.01)
    assert slots.used == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert slots.used == 0


# --- kap.org.tr gate --------------------------------------------------------------------------


class Kap:
    """kap.org.tr: remembers when requests arrived and how many ran at once."""

    def __init__(self, duration: float = 0.0) -> None:
        self.duration, self.status = duration, 200
        self.arrivals: list[float] = []
        self.active = self.most_active = 0

    async def request(self, method: str, url: str, **_: Any) -> httpx.Response:
        self.arrivals.append(asyncio.get_running_loop().time())
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        await asyncio.sleep(self.duration)
        self.active -= 1
        return httpx.Response(self.status, request=httpx.Request(method, url))

    def gaps(self) -> list[float]:
        return [later - earlier for earlier, later in zip(self.arrivals, self.arrivals[1:])]


@pytest.fixture
def kap(monkeypatch) -> Kap:
    monkeypatch.setattr(settings, "fundamentals_kap_min_interval_seconds", 0.1)
    monkeypatch.setattr(settings, "fundamentals_kap_block_seconds", 60.0)
    monkeypatch.setattr(fc, "_KAP_TURN_POLL_SECONDS", 0.01)
    fake = Kap(duration=0.05)
    monkeypatch.setattr(fc, "get_http_client", lambda: fake)
    return fake


async def test_kap_requests_of_all_processes_are_spaced_and_never_overlap(kap, new_store):
    gates = [fc._KapGate(new_store()) for _ in range(3)]  # two API replicas and the worker
    await asyncio.gather(*(gate.get("https://kap/x") for gate in gates for _ in range(2)))
    assert len(kap.arrivals) == 6 and kap.most_active == 1
    assert min(kap.gaps()) >= 0.145  # the request itself, then the interval


async def test_a_kap_block_stops_every_process(kap, new_store):
    api, worker = fc._KapGate(new_store()), fc._KapGate(new_store())
    kap.status = 429
    assert (await worker.get("https://kap/x")).status_code == 429
    assert api.blocked_for() == 0  # not known here yet
    with pytest.raises(MarketDataError) as refused:
        await api.get("https://kap/x")
    assert refused.value.status_code == 503 and len(kap.arrivals) == 1
    assert 55 < api.blocked_for() <= 60  # from now on refused without asking Redis


async def test_a_blocked_file_download_stops_every_process(kap, new_store):
    api, worker = fc._KapGate(new_store()), fc._KapGate(new_store())
    async with worker.slot():
        worker.block("HTTP 403")
    with pytest.raises(MarketDataError):
        await api.get("https://kap/x")
    assert kap.arrivals == []


async def test_kap_gate_slows_down_when_redis_fails_midway(kap, redis_server, new_store):
    kap.duration = 0.0
    gate = fc._KapGate(new_store())
    await gate.get("https://kap/1")
    redis_server.connected = False
    await gate.get("https://kap/2")
    await gate.get("https://kap/3")
    assert min(kap.gaps()) >= 0.1 * fc._UNSHARED_SPACING_FACTOR - 0.01
    kap.status = 403
    await gate.get("https://kap/4")
    with pytest.raises(MarketDataError):  # the cool-down needs no Redis
        await gate.get("https://kap/5")
    assert len(kap.arrivals) == 4


async def test_a_cancelled_kap_caller_gives_its_turn_back(kap, new_store):
    kap.duration = 60.0
    api, worker = fc._KapGate(new_store()), fc._KapGate(new_store())
    holding = asyncio.create_task(api.get("https://kap/slow"))
    await asyncio.sleep(0.03)
    waiting = asyncio.create_task(worker.get("https://kap/next"))
    await asyncio.sleep(0.03)
    assert len(kap.arrivals) == 1
    waiting.cancel()  # must not free a turn it does not own
    await asyncio.sleep(0.03)
    assert await api.store.run(lambda redis: redis.pttl(fc._KAP_TURN_KEY)) > 50_000
    holding.cancel()
    await asyncio.gather(holding, waiting, return_exceptions=True)
    kap.duration = 0.0
    await asyncio.wait_for(worker.get("https://kap/next"), timeout=2)


async def test_a_dead_process_does_not_hold_the_kap_gate_forever(kap, new_store, monkeypatch):
    monkeypatch.setattr(fc, "_KAP_TURN_LEASE_SECONDS", 0.1)
    dead, alive = fc._KapGate(new_store()), fc._KapGate(new_store())
    assert await dead._take_shared_turn(asyncio.get_running_loop(), "dead")
    await asyncio.wait_for(alive.get("https://kap/x"), timeout=2)
    assert len(kap.arrivals) == 1


# --- response cache ---------------------------------------------------------------------------


class Backend:
    def __init__(self) -> None:
        self.calls, self.status, self.delay = 0, 200, 0.0

    async def endpoint(self, _request: Request) -> JSONResponse:
        self.calls += 1
        call = self.calls
        await asyncio.sleep(self.delay)
        return JSONResponse({"call": call, "ad": "Şişecam"}, self.status, headers={"X-Total-Count": "7"})


@pytest.fixture
def backend(monkeypatch) -> Backend:
    monkeypatch.setattr(settings, "response_cache_enabled", True)
    return Backend()


@pytest.fixture
def new_replica(backend, new_store):
    def create() -> tuple[httpx.AsyncClient, ResponseCacheMiddleware]:
        app = Starlette(routes=[Route("/{path:path}", backend.endpoint)])
        cache = ResponseCacheMiddleware(app, new_store())
        transport = httpx.ASGITransport(app=cache, raise_app_exceptions=False)
        return httpx.AsyncClient(transport=transport, base_url="http://test"), cache

    return create


def _policy(monkeypatch, fresh: float, stale: float) -> None:
    monkeypatch.setattr(response_cache, "policy_for", lambda _path: response_cache.Policy(fresh, stale))


async def test_replicas_share_answers_with_headers_and_etag(new_replica, backend):
    (a, cache_a), (b, _) = new_replica(), new_replica()
    first = await a.get("/events?limit=5")
    await _settle(cache_a.shared.store)
    second = await b.get("/events?limit=5")
    assert first.json() == second.json() == {"call": 1, "ad": "Şişecam"}
    assert backend.calls == 1
    assert second.headers["etag"] == first.headers["etag"] and second.headers["x-total-count"] == "7"
    not_modified = await b.get("/events?limit=5", headers={"If-None-Match": first.headers["etag"]})
    assert not_modified.status_code == 304


async def test_a_cold_answer_is_produced_once_for_all_replicas(new_replica, backend):
    backend.delay = 0.2
    (a, _), (b, _) = new_replica(), new_replica()
    answers = await asyncio.gather(*(client.get("/sectors") for client in (a, b) for _ in range(5)))
    assert {answer.json()["call"] for answer in answers} == {1} and backend.calls == 1


async def test_one_replica_refreshes_for_all(new_replica, backend, monkeypatch):
    _policy(monkeypatch, fresh=0.2, stale=30)
    (a, cache_a), (b, cache_b) = new_replica(), new_replica()
    await a.get("/events")
    await _settle(cache_a.shared.store)
    await b.get("/events")
    await asyncio.sleep(0.25)
    backend.delay = 0.05
    stale = await asyncio.gather(a.get("/events"), b.get("/events"))
    assert [answer.json()["call"] for answer in stale] == [1, 1]  # nobody waited
    await asyncio.sleep(0.08)
    await _settle(cache_a.shared.store, cache_b.shared.store)
    assert backend.calls == 2
    for cache in (cache_a, cache_b):  # the replica that did not run it looks again in a second
        for entry in cache.store._entries.values():
            entry.refresh_after = 0.0
    monkeypatch.setattr(response_cache, "policy_for", lambda _path: response_cache.Policy(5, 25.2))
    await asyncio.gather(a.get("/events"), b.get("/events"))
    await asyncio.sleep(0.03)
    assert backend.calls == 2


async def test_a_failed_run_is_not_shared_and_lets_the_other_replica_try(new_replica, backend):
    backend.status, backend.delay = 503, 0.05
    (a, _), (b, _) = new_replica(), new_replica()
    codes = [r.status_code for r in await asyncio.gather(a.get("/events"), b.get("/events"))]
    assert codes == [503, 503] and backend.calls == 2
    backend.status = 200
    assert (await a.get("/events")).status_code == 200


async def test_waiting_for_another_replica_is_bounded(new_replica, backend, monkeypatch):
    monkeypatch.setattr(SharedResponses, "WAIT_SECONDS", 0.2)
    (_, cache_a), (b, _) = new_replica(), new_replica()
    policy = response_cache.policy_for("/events")
    assert policy and (await cache_a.shared.claim("/events?", policy, 30, wait=False)).token  # this one dies here
    started = asyncio.get_running_loop().time()
    assert (await b.get("/events")).status_code == 200
    assert asyncio.get_running_loop().time() - started < 1.5


async def test_cache_carries_on_when_redis_fails_midway(new_replica, backend, redis_server):
    (a, _), (b, _) = new_replica(), new_replica()
    assert (await a.get("/events")).status_code == 200
    redis_server.connected = False
    assert (await a.get("/events")).json()["call"] == 1  # own copy
    assert (await a.get("/sectors")).json()["call"] == 2
    assert (await b.get("/sectors")).json()["call"] == 3  # each for itself


async def test_answers_leave_room_for_limits_in_redis(new_store, monkeypatch):
    store = new_store()
    shared, memory = SharedResponses(store), {"used_memory": 80, "maxmemory": 100}

    async def info(_self, _section):
        return memory

    monkeypatch.setattr(fakeredis.FakeAsyncRedis, "info", info, raising=False)
    policy = response_cache.Policy(10, 20)
    answer = response_cache.CachedResponse(200, [(b"content-type", b"text/plain")], b"x\ny", etag=b'W/"1"')
    await shared.finish("k", None, answer, policy)
    assert (await shared.claim("k", policy, 30, wait=False)).response is None
    memory["used_memory"] = 10
    await shared.finish("k", None, answer, policy)
    found = (await shared.claim("k", policy, 30, wait=False)).response
    assert found and (found.body, found.headers, found.etag) == (answer.body, answer.headers, answer.etag)
