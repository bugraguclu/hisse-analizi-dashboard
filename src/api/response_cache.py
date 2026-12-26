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
"""

import asyncio
import hashlib
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import NamedTuple

import structlog
from fastapi.responses import JSONResponse
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.api.limiter import RATE_LIMIT_DETAIL, retry_after_if_limited
from src.core.config import settings

logger = structlog.get_logger(__name__)

RawHeaders = list[tuple[bytes, bytes]]

#: After a failed background refresh the stale copy is served this long before the next try.
REFRESH_RETRY_SECONDS = 5.0


def _now() -> float:
    return time.monotonic()


class Policy(NamedTuple):
    fresh: float  # seconds served without any work
    stale: float  # further seconds served while a refresh runs


_FEED = Policy(10, 20)  # the KAP poller runs every 60 s
_QUOTES = Policy(10, 20)
_MARKET = Policy(30, 60)  # adapter TTLs 30–120 s, provider delay 15 min
_COMPANY = Policy(60, 120)
_SLOW = Policy(60, 600)  # changes daily at most

_TICKER = r"[A-Za-z0-9.]{1,15}"

POLICIES: tuple[tuple[re.Pattern[str], Policy], ...] = tuple(
    (re.compile(pattern), policy)
    for pattern, policy in (
        (r"/events(/latest|/facets)?", _FEED),
        (r"/polling-state", _FEED),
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


def _etag_matches(header: str | None, etag: bytes) -> bool:
    if not header:
        return False
    if header.strip() == "*":
        return True
    wanted = etag.decode("ascii").removeprefix("W/")
    return any(candidate.strip().removeprefix("W/") == wanted for candidate in header.split(","))


class ResponseCacheMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.store = ResponseStore()
        self._inflight: dict[str, asyncio.Task[CachedResponse]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        policy = None
        if scope["type"] == "http" and scope["method"] == "GET" and settings.response_cache_enabled:
            policy = policy_for(scope["path"])
        if policy is None:
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        retry_after = retry_after_if_limited(request, settings.rate_limit_cached, "cached")
        if retry_after is not None:
            limited = JSONResponse({"detail": RATE_LIMIT_DETAIL}, 429, headers={"Retry-After": str(retry_after)})
            await limited(scope, receive, send)
            return

        key = f"{scope['path']}?{scope.get('query_string', b'').decode('latin-1')}"
        entry = self.store.get(key)
        now = _now()
        if entry is not None and now - entry.created <= policy.fresh + policy.stale:
            if now - entry.created > policy.fresh and now >= entry.refresh_after:
                self._run(key, scope)
            await self._send(entry, policy, request, send)
            return

        leading = not self._is_running(key)
        response = await asyncio.shield(self._run(key, scope))
        if response.status == 429 and not leading:
            # The client whose request was shared ran into its own limit; this one did not.
            await self.app(scope, receive, send)
            return
        await self._send(response, policy, request, send)

    def _is_running(self, key: str) -> bool:
        task = self._inflight.get(key)
        return task is not None and not task.done() and task.get_loop() is asyncio.get_running_loop()

    def _run(self, key: str, scope: Scope) -> "asyncio.Task[CachedResponse]":
        """The one execution of ``key`` in progress (started if there is none)."""
        if self._is_running(key):
            return self._inflight[key]
        task = asyncio.get_running_loop().create_task(self._execute(key, scope))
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
            logger.warning("response_cache_refresh_failed", key=key[:200])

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
        if status == 200:
            self.store.put(key, response, int(settings.response_cache_max_mb * 1024 * 1024))
        return response

    @staticmethod
    async def _send(response: CachedResponse, policy: Policy, request: Request, send: Send) -> None:
        status, headers, body = response.status, list(response.headers), response.body
        if status == 200:
            headers += [
                (b"etag", response.etag),
                (b"cache-control", f"public, max-age=0, s-maxage={policy.fresh:.0f}".encode("ascii")),
                (b"age", str(int(_now() - response.created)).encode("ascii")),
            ]
            if _etag_matches(request.headers.get("if-none-match"), response.etag):
                status, body = 304, b""
                headers = [(name, value) for name, value in headers if name not in (b"content-length", b"content-type")]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
