"""Shared response cache for the public read endpoints.

Every open dashboard polls the same few endpoints. Their data is already cached further
down (adapter TTL cache, database), but each request still paid for its own queries and
JSON encoding: 50 clients polling ``/events`` were enough to exhaust the database pool.
Here the finished response is kept for a few seconds and shared by everyone who asks for
the same URL, so the work per endpoint no longer grows with the number of visitors.

* **fresh** — served from memory;
* **stale** (for a further, short window) — served from memory while ONE request refreshes
  it in the background, so nobody waits for a provider when an entry expires;
* **miss** — concurrent requests for one URL share a single execution.

Only the paths in :data:`POLICIES` are cached, and only their ``200`` answers. They must be
public and depend on nothing but the URL: anything that reads a header, a device key or an
admin key must never be listed here. Entries carry a weak ``ETag``; a client that already
has the current version gets an empty ``304``. ``max-age=0`` keeps browsers asking (the
dashboard's own refresh rhythm decides), ``s-maxage`` lets a CDN in front share the copy.

Rate limits: an answer from this cache costs the server almost nothing and counts against
the generous ``RATE_LIMIT_CACHED``; a request that runs the endpoint also counts against
``RATE_LIMIT_DEFAULT`` as before. (Mobile carriers and offices put many visitors behind one
address.) The cache is per process and bounded by ``RESPONSE_CACHE_MAX_MB``.

With ``REDIS_URL`` the API replicas also share their answers (:class:`SharedResponses`): this
process's own copy still serves almost every request, and only when it is missing or due for
a refresh does one replica run the endpoint while the others take over its answer. Without
Redis, or while it is down, each replica refreshes for itself (fails open: more work, never
an error).
"""

import asyncio
import hashlib
import json
import re
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import structlog
from fastapi.responses import JSONResponse
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.api.limiter import RATE_LIMIT_DETAIL, retry_after_if_limited
from src.core.config import settings
from src.core.shared_store import KEY_PREFIX, SharedStore, StoreUnavailable, shared_store

logger = structlog.get_logger(__name__)

RawHeaders = list[tuple[bytes, bytes]]

#: ``meta.refreshing`` as the endpoints serialise it: a stored copy served while the provider's
#: answer is still on its way. Never kept: the next request a few seconds later gets the new one.
REFRESHING_MARK = b'"refreshing":true'

#: After a failed background refresh the stale copy is served this long before the next try.
REFRESH_RETRY_SECONDS = 5.0


def _now() -> float:
    return time.monotonic()


class Policy(NamedTuple):
    fresh: float  # seconds served without any work
    stale: float  # further seconds served while a refresh runs


_FEED = Policy(10, 20)  # the KAP poller runs every 60 s
_QUOTES = Policy(10, 20)
_SESSION = Policy(5, 5)  # holds the current phase: a halt must show within seconds
_MARKET = Policy(30, 60)  # adapter TTLs 30–120 s, provider delay 15 min
_COMPANY = Policy(60, 120)
_SLOW = Policy(60, 600)  # changes daily at most

_TICKER = r"[A-Za-z0-9.]{1,15}"

POLICIES: tuple[tuple[re.Pattern[str], Policy], ...] = tuple(
    (re.compile(pattern), policy)
    for pattern, policy in (
        (r"/events(/latest|/facets)?", _FEED),
        (r"/polling-state", _FEED),
        (r"/market/(session|calendar)", _SESSION),
        (r"/market/snapshot", _QUOTES),
        (r"/market/(screener|screener/universe|scanner|indices)", _MARKET),
        (rf"/market/(index|ticker)/{_TICKER}(/info|/history)?", _MARKET),
        (r"/sectors", _MARKET),
        (r"/macro/markets(/[A-Za-z0-9_]{2,20}/history)?", _MARKET),
        (rf"/technical/{_TICKER}/[a-z-]+(/all-timeframes)?", _MARKET),
        (rf"/fundamentals/{_TICKER}/fast-info", _QUOTES),
        (rf"/fundamentals/{_TICKER}/(info|live-ratios)", _MARKET),  # carry the current price
        (rf"/fundamentals/{_TICKER}/[a-z-]+", _COMPANY),
        (rf"/news/{_TICKER}", _COMPANY),
        (r"/stats|/data/status", _COMPANY),
        (rf"/companies(/{_TICKER})?|/sources|/market/companies/all|/market/screener/templates", _SLOW),
        (rf"/macro/(tcmb|policy-rate|tcmb-calendar|inflation|fx-bulletin|fx/{_TICKER}|indicators|calendar)", _SLOW),
    )
)


def policy_for(path: str) -> Policy | None:
    """Cache policy of a request path; ``None`` = never cached."""
    return next((policy for pattern, policy in POLICIES if pattern.fullmatch(path)), None)


@dataclass
class CachedResponse:
    status: int
    headers: RawHeaders
    body: bytes
    created: float = field(default_factory=lambda: _now())
    etag: bytes = b""
    refresh_after: float = 0.0  # no background refresh before this moment

    @property
    def keepable(self) -> bool:
        return self.status == 200 and REFRESHING_MARK not in self.body

    @property
    def size(self) -> int:
        return len(self.body) + 1024  # headers and bookkeeping


class ResponseStore:
    """LRU store bounded by total bytes (event-loop confined, no locking needed)."""

    def __init__(self) -> None:
        self._entries: OrderedDict[str, CachedResponse] = OrderedDict()
        self.bytes = 0

    def get(self, key: str) -> CachedResponse | None:
        entry = self._entries.get(key)
        if entry is not None:
            self._entries.move_to_end(key)
        return entry

    def put(self, key: str, entry: CachedResponse, max_bytes: int) -> None:
        self.discard(key)
        if entry.size > max_bytes // 4:
            return  # one response must not push out everything else
        self._entries[key] = entry
        self.bytes += entry.size
        while self.bytes > max_bytes:
            _, evicted = self._entries.popitem(last=False)
            self.bytes -= evicted.size

    def discard(self, key: str) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self.bytes -= entry.size

    def __len__(self) -> int:
        return len(self._entries)


@lru_cache(maxsize=1)
def _build_id() -> str:
    """Hash of the sources: a new release must not serve the previous one's answers."""
    digest = hashlib.blake2b(digest_size=6)
    for path in sorted(Path(__file__).resolve().parents[1].rglob("*.py")):
        digest.update(path.read_bytes())
    return digest.hexdigest()


# KEYS: answer, lock. ARGV: token, lock ms, least remaining lifetime ms the caller accepts.
# → {answer, remaining ms}, or 1 = the lock is ours: run the endpoint, or 0 = another replica runs it.
_CLAIM = """
local ttl = redis.call('PTTL', KEYS[1])
if ttl > tonumber(ARGV[3]) then return {redis.call('GET', KEYS[1]), ttl} end
if redis.call('SET', KEYS[2], ARGV[1], 'NX', 'PX', ARGV[2]) then return 1 end
return 0
"""
_UNLOCK = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"


class Claim(NamedTuple):
    response: CachedResponse | None = None  # another replica's answer
    busy: bool = False  # another replica is running the endpoint
    token: str | None = None  # this replica holds the lock (None: no lock, e.g. Redis is down)


class SharedResponses:
    """Second cache level: the answers of all API replicas, in Redis."""

    LOCK_SECONDS = 30.0  # a replica that died while running the endpoint
    #: A visitor waits at most this long for another replica's run before starting a second one.
    WAIT_SECONDS = 3.0
    POLL_SECONDS = 0.1
    MAX_BYTES = 4 * 1024 * 1024  # larger answers stay per process
    #: Redis never evicts (``noeviction``: that could drop a rate limit or the KAP cool-down),
    #: so answers are only stored while this share of its memory is free for those keys.
    MAX_MEMORY_SHARE = 0.75

    def __init__(self, store: SharedStore) -> None:
        self.store = store

    @staticmethod
    def _keys(key: str) -> tuple[str, str]:
        name = f"{KEY_PREFIX}cache:{_build_id()}:{hashlib.blake2b(key.encode(), digest_size=16).hexdigest()}"
        return name, name + ":lock"

    async def claim(self, key: str, policy: Policy, max_age: float, *, wait: bool) -> Claim:
        """An answer at most ``max_age`` old, or the right to produce it."""
        lifetime = policy.fresh + policy.stale
        token = uuid.uuid4().hex
        args = (token, int(self.LOCK_SECONDS * 1000), int((lifetime - max_age) * 1000))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.WAIT_SECONDS
        try:
            while True:
                found = await self.store.run(lambda redis: redis.eval(_CLAIM, 2, *self._keys(key), *args))
                if isinstance(found, list):
                    return Claim(self._decode(found[0], age=lifetime - found[1] / 1000))
                if found:
                    return Claim(token=token)
                if not wait:
                    return Claim(busy=True)
                if loop.time() >= deadline:
                    return Claim()
                await asyncio.sleep(self.POLL_SECONDS)
        except StoreUnavailable:
            return Claim()

    async def finish(self, key: str, token: str | None, response: CachedResponse | None, policy: Policy) -> None:
        """Store a new answer (``None``: there is none) and release the lock."""
        name, lock = self._keys(key)
        if response is not None and response.size <= self.MAX_BYTES and await self._has_room():
            payload, lifetime_ms = self._encode(response), int((policy.fresh + policy.stale) * 1000)
            await self.store.run(lambda redis: redis.set(name, payload, px=lifetime_ms))
        if token is not None:
            await self.store.run(lambda redis: redis.eval(_UNLOCK, 1, lock, token))

    async def _has_room(self) -> bool:
        memory = await self.store.run(lambda redis: redis.info("memory"))
        limit = int(memory.get("maxmemory") or 0)
        return not limit or int(memory.get("used_memory") or 0) < limit * self.MAX_MEMORY_SHARE

    @staticmethod
    def _encode(response: CachedResponse) -> bytes:
        headers = [[name.decode("latin-1"), value.decode("latin-1")] for name, value in response.headers]
        return json.dumps([response.etag.decode("ascii"), headers]).encode("ascii") + b"\n" + response.body

    @staticmethod
    def _decode(payload: bytes, age: float) -> CachedResponse:
        head, body = payload.split(b"\n", 1)
        etag, headers = json.loads(head)
        raw_headers = [(name.encode("latin-1"), value.encode("latin-1")) for name, value in headers]
        return CachedResponse(200, raw_headers, body, created=_now() - max(0.0, age), etag=etag.encode("ascii"))


def _etag_matches(header: str | None, etag: bytes) -> bool:
    if not header:
        return False
    if header.strip() == "*":
        return True
    wanted = etag.decode("ascii").removeprefix("W/")
    return any(candidate.strip().removeprefix("W/") == wanted for candidate in header.split(","))


class ResponseCacheMiddleware:
    def __init__(self, app: ASGIApp, shared_store: SharedStore = shared_store) -> None:
        self.app = app
        self.store = ResponseStore()
        self.shared = SharedResponses(shared_store)
        self._inflight: dict[str, asyncio.Task[CachedResponse]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        policy = None
        if scope["type"] == "http" and scope["method"] == "GET" and settings.response_cache_enabled:
            policy = policy_for(scope["path"])
        if policy is None:
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        retry_after = await retry_after_if_limited(request, settings.rate_limit_cached, "cached", exact=False)
        if retry_after is not None:
            limited = JSONResponse({"detail": RATE_LIMIT_DETAIL}, 429, headers={"Retry-After": str(retry_after)})
            await limited(scope, receive, send)
            return

        key = f"{scope['path']}?{scope.get('query_string', b'').decode('latin-1')}"
        entry = self.store.get(key)
        now = _now()
        if entry is not None and now - entry.created <= policy.fresh + policy.stale:
            if now - entry.created > policy.fresh and now >= entry.refresh_after:
                self._run(key, scope, policy, stale=entry)
            await self._send(entry, policy, request, send)
            return

        leading = not self._is_running(key)
        response = await asyncio.shield(self._run(key, scope, policy))
        if response.status == 429 and not leading:
            # The client whose request was shared ran into its own limit; this one did not.
            await self.app(scope, receive, send)
            return
        await self._send(response, policy, request, send)

    def _is_running(self, key: str) -> bool:
        task = self._inflight.get(key)
        return task is not None and not task.done() and task.get_loop() is asyncio.get_running_loop()

    def _run(
        self, key: str, scope: Scope, policy: Policy, stale: CachedResponse | None = None
    ) -> "asyncio.Task[CachedResponse]":
        """The one execution of ``key`` in progress (started if there is none)."""
        if self._is_running(key):
            return self._inflight[key]
        task = asyncio.get_running_loop().create_task(self._produce(key, scope, policy, stale))
        self._inflight[key] = task
        task.add_done_callback(lambda done: self._finished(key, done))
        return task

    def _finished(self, key: str, task: "asyncio.Task[CachedResponse]") -> None:
        if self._inflight.get(key) is task:
            del self._inflight[key]
        failed = task.cancelled() or task.exception() is not None or task.result().status != 200
        entry = self.store.get(key)
        if failed and entry is not None:
            entry.refresh_after = _now() + REFRESH_RETRY_SECONDS
            logger.warning("response_cache_refresh_failed", path=key.split("?", 1)[0])  # no search text in the log

    async def _produce(
        self, key: str, scope: Scope, policy: Policy, stale: CachedResponse | None
    ) -> CachedResponse:
        """A new answer: another replica's if there is one, else run the endpoint.

        ``stale`` is the copy visitors are getting meanwhile, so nobody waits for this.
        """
        if not self.shared.store.enabled:
            return await self._execute(key, scope)
        max_age = policy.fresh + policy.stale if stale is None else policy.fresh
        claim = await self.shared.claim(key, policy, max_age, wait=stale is None)
        if claim.response is not None:
            self._keep(key, claim.response)
            return claim.response
        if claim.busy and stale is not None:
            stale.refresh_after = _now() + 1.0  # look for the other replica's answer then
            return stale
        response = None
        try:
            response = await self._execute(key, scope)
        finally:
            new = response if response is not None and response.keepable else None
            self.shared.store.background(self.shared.finish(key, claim.token, new, policy))
        return response

    def _keep(self, key: str, response: CachedResponse) -> None:
        self.store.put(key, response, int(settings.response_cache_max_mb * 1024 * 1024))

    async def _execute(self, key: str, scope: Scope) -> CachedResponse:
        """Run the endpoint, detached from the client that asked first (it may disconnect)."""
        status = 500
        headers: RawHeaders = []
        chunks: list[bytes] = []
        sent_request = False

        async def receive() -> Message:
            nonlocal sent_request
            if not sent_request:
                sent_request = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.Event().wait()  # never disconnects
            raise AssertionError("unreachable")

        async def send(message: Message) -> None:
            nonlocal status, headers
            if message["type"] == "http.response.start":
                status, headers = message["status"], list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await self.app({**scope, "state": dict(scope.get("state", {}))}, receive, send)
        body = b"".join(chunks)
        etag = b'W/"' + hashlib.blake2b(body, digest_size=12).hexdigest().encode("ascii") + b'"'
        response = CachedResponse(status, headers, body, etag=etag)
        if response.keepable:
            self._keep(key, response)
        return response

    @staticmethod
    async def _send(response: CachedResponse, policy: Policy, request: Request, send: Send) -> None:
        status, headers, body = response.status, list(response.headers), response.body
        if status == 200:
            headers += [
                (b"etag", response.etag),
                (b"cache-control", f"public, max-age=0, s-maxage={policy.fresh if response.keepable else 0:.0f}".encode("ascii")),
                (b"age", str(int(_now() - response.created)).encode("ascii")),
            ]
            if _etag_matches(request.headers.get("if-none-match"), response.etag):
                status, body = 304, b""
                headers = [(name, value) for name, value in headers if name not in (b"content-length", b"content-type")]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
