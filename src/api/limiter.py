"""Shared slowapi limiter and proxy-aware client identification.

Every browser request reaches the API through the Next.js proxy, so the TCP peer is
the proxy; keying on it would put all users into ONE bucket. ``client_ip_key`` walks
``X-Forwarded-For`` instead — but only when the direct peer is a trusted proxy
(``TRUSTED_PROXIES``), and from RIGHT to LEFT, skipping trusted hops. The leftmost
entries are client-controlled and are never trusted blindly.

Uvicorn's own proxy-header handling (``--forwarded-allow-ips``, default 127.0.0.1) may
already have replaced ``request.client`` with an address taken from the header; the
walk below gives the same answer in that case, because an untrusted resolved client
is used as-is and a trusted one leads to the same right-to-left walk.

Counters live in process memory. With ``REDIS_URL`` every hit is counted a second time in
the store shared by all API replicas (:class:`ClientLimiter`), and either count may refuse.
Redis trouble therefore fails open to the per-process limit, never to no limit at all.
"""

import functools
import inspect
import ipaddress
import math
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any, TypeAlias

import structlog
from fastapi import HTTPException, status
from limits import RateLimitItem, parse, parse_many
from slowapi import Limiter
from starlette.requests import Request

from src.adapters.utils import TTLCache
from src.core.config import settings, split_csv
from src.core.shared_store import KEY_PREFIX, SharedStore, StoreUnavailable, shared_store

logger = structlog.get_logger(__name__)

IPNetwork: TypeAlias = ipaddress.IPv4Network | ipaddress.IPv6Network
IPAddress: TypeAlias = ipaddress.IPv4Address | ipaddress.IPv6Address

_MAX_KEY_LENGTH = 64
_UNKNOWN_CLIENT = "unknown"


@lru_cache(maxsize=8)
def parse_trusted_networks(value: str) -> tuple[IPNetwork, ...]:
    return tuple(ipaddress.ip_network(item, strict=False) for item in split_csv(value))


def _parse_ip(value: str) -> IPAddress | None:
    """Parse an address as found in X-Forwarded-For (tolerates ports and brackets)."""
    host = value.strip().strip('"')
    if host.startswith("["):  # [v6]:port
        host = host[1 : host.find("]")] if "]" in host else host[1:]
    elif host.count(":") == 1:  # v4:port
        host = host.split(":", 1)[0]
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])  # drop IPv6 zone id
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _is_trusted(address: IPAddress | None, networks: tuple[IPNetwork, ...]) -> bool:
    return address is not None and any(address in net for net in networks)


def resolve_client_ip(peer: str | None, forwarded_for: list[str], networks: tuple[IPNetwork, ...]) -> str:
    """Pure implementation of :func:`client_ip_key` (unit-tested)."""
    peer_ip = _parse_ip(peer) if peer else None
    if not _is_trusted(peer_ip, networks):
        # Direct client (or uvicorn already resolved an untrusted client address).
        return str(peer_ip) if peer_ip else (peer or _UNKNOWN_CLIENT)[:_MAX_KEY_LENGTH]

    hops = [hop.strip() for header in forwarded_for for hop in header.split(",") if hop.strip()]
    for hop in reversed(hops):
        hop_ip = _parse_ip(hop)
        if not _is_trusted(hop_ip, networks):
            # First untrusted hop from the right = the real client. An unparsable value
            # is still a distinct (attacker-visible) key, never a shared bucket.
            return str(hop_ip) if hop_ip else hop[:_MAX_KEY_LENGTH]
    if hops:
        # Every hop is trusted (client inside a trusted network): originating address.
        first = _parse_ip(hops[0])
        return str(first) if first else hops[0][:_MAX_KEY_LENGTH]
    return str(peer_ip)


def client_ip_key(request: Request) -> str:
    """slowapi key function: the real client IP behind trusted reverse proxies."""
    peer = request.client.host if request.client else None
    forwarded_for = request.headers.getlist("x-forwarded-for")
    networks = parse_trusted_networks(settings.trusted_proxies)
    client = resolve_client_ip(peer, forwarded_for, networks)
    if settings.is_production and forwarded_for and _is_trusted(_parse_ip(client), networks):
        _warn_shared_client_address(client)
    return client


@lru_cache(maxsize=1)  # once per process
def _warn_shared_client_address(client: str) -> None:
    """Visitors that reach us under a proxy's own address share ONE rate-limit bucket."""
    logger.warning(
        "client_address_is_a_proxy",
        client=client,
        hint="A proxy in front of Caddy hides the visitors' addresses, so they all share one rate limit. "
        "The fix depends on that proxy: see docs/olcekleme.md.",
    )


# Count ARGV[1] hits; the window of ARGV[2] ms starts with its first hit (like ``limits``).
_COUNT = """
local count = redis.call('INCRBY', KEYS[1], ARGV[1])
local ttl = redis.call('PTTL', KEYS[1])
if ttl < 0 then
  ttl = tonumber(ARGV[2])
  redis.call('PEXPIRE', KEYS[1], ttl)
end
return {count, ttl}
"""


@lru_cache(maxsize=16)
def _parse_limits(value: str) -> tuple[RateLimitItem, ...]:
    return tuple(parse_many(value))


def _too_many_requests(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=RATE_LIMIT_DETAIL,
        headers={"Retry-After": str(retry_after)},
    )


class ClientLimiter(Limiter):
    """slowapi's in-process limiter plus the counters all API replicas share."""

    #: Cached answers are reported to the shared counter in this many steps per window, in
    #: the background: they must not wait for (or cost) a Redis round trip each.
    REPORT_STEPS = 50

    def __init__(self, key_func: Callable[..., str], store: SharedStore = shared_store) -> None:
        super().__init__(key_func=key_func)
        self.store = store
        self._used_up = TTLCache(max_size=10_000)  # shared limits known to be exhausted

    def limit(self, limit_value: str | Callable[[], str]) -> Callable[..., Any]:  # type: ignore[override]
        """``@limiter.limit``: the shared counters are asked first, then slowapi's own.

        slowapi's further options are left out: the shared counters would not follow them.
        """
        slowapi_limit = super().limit(limit_value)

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            if not inspect.iscoroutinefunction(func):
                raise TypeError(f"rate limited endpoint {func.__name__} must be async")
            counted = slowapi_limit(func)

            @functools.wraps(func)
            async def wrapper(*args: Any, **kwargs: Any) -> Any:
                if self.enabled and self.store.enabled:
                    request: Request = kwargs["request"]
                    path = request.scope["path"]
                    for item in _parse_limits(limit_value() if callable(limit_value) else limit_value):
                        retry_after = await self.shared_retry_after(item, client_ip_key(request), path)
                        if retry_after is not None:
                            logger.info("rate_limit_exceeded", path=path, limit=str(item), shared=True)
                            raise _too_many_requests(retry_after)
                return await counted(*args, **kwargs)

            return wrapper

        return decorator

    async def shared_retry_after(self, item: RateLimitItem, *identifiers: str, hits: int = 1) -> int | None:
        """Count in the shared store; seconds to wait when all replicas together used the limit up."""
        key, window_ms = KEY_PREFIX + "rl:" + item.key_for(*identifiers), item.get_expiry() * 1000
        try:
            count, ttl_ms = await self.store.run(lambda redis: redis.eval(_COUNT, 1, key, hits, window_ms))
        except StoreUnavailable:
            return None
        return max(1, math.ceil(int(ttl_ms) / 1000)) if count > item.amount else None

    def reported_retry_after(self, item: RateLimitItem, *identifiers: str) -> int | None:
        """:meth:`shared_retry_after` without waiting, for a hit already counted in this process.

        Hits are reported in batches, so a client can exceed the limit by one batch (2 %)
        per replica before all of them refuse it.
        """
        if not self.store.enabled:
            return None
        key = item.key_for(*identifiers)
        used_up, until = self._used_up.get(key)
        if used_up:
            return max(1, math.ceil(float(until) - time.monotonic()))
        batch = max(1, item.amount // self.REPORT_STEPS)
        _reset_at, remaining = self.limiter.get_window_stats(item, *identifiers)
        if (item.amount - remaining) % batch == 0:

            async def report() -> None:
                retry_after = await self.shared_retry_after(item, *identifiers, hits=batch)
                if retry_after is not None:
                    self._used_up.set(key, time.monotonic() + retry_after, retry_after)

            self.store.background(report())
        return None

    async def exhausted(self, item: RateLimitItem, *identifiers: str) -> bool:
        """True when no further hit fits (nothing is counted)."""
        if not self.limiter.test(item, *identifiers):
            return True
        key = KEY_PREFIX + "rl:" + item.key_for(*identifiers)
        try:
            return int(await self.store.run(lambda redis: redis.get(key)) or 0) >= item.amount
        except StoreUnavailable:
            return False

    async def record(self, item: RateLimitItem, *identifiers: str) -> None:
        self.limiter.hit(item, *identifiers)
        await self.shared_retry_after(item, *identifiers)

    def reset(self) -> None:
        super().reset()
        self._used_up.clear()


# Site-wide default limit. slowapi's middleware cannot locate route handlers inside
# FastAPI's included routers (it only inspects top-level routes, so every request would
# be treated as exempt); the default is therefore enforced by a global dependency
# (``enforce_default_rate_limit``, registered on the FastAPI app). A dashboard page view
# fans out ~20 requests, so RATE_LIMIT_DEFAULT must stay well above that (300/minute).
# Expensive routes add stricter limits with @limiter.limit(...).
limiter = ClientLimiter(key_func=client_ip_key)

RATE_LIMIT_DETAIL = "Çok fazla istek gönderildi. Lütfen biraz sonra tekrar deneyin."
_DEFAULT_LIMIT_EXEMPT_PATHS = frozenset({"/health", "/health/ready"})


@lru_cache(maxsize=4)
def _parse_limit(value: str) -> RateLimitItem:
    return parse(value)


async def retry_after_if_limited(request: Request, limit: str, scope: str, *, exact: bool = True) -> int | None:
    """Count one request of this client; seconds to wait when ``limit`` is exhausted, else ``None``.

    ``exact=False`` does not wait for the shared store (see ``reported_retry_after``).
    """
    if not limiter.enabled:
        return None
    item = _parse_limit(limit)
    client = client_ip_key(request)
    if not limiter.limiter.hit(item, scope, client):
        reset_at, _remaining = limiter.limiter.get_window_stats(item, scope, client)
        return max(1, int(reset_at - time.time()) + 1)
    if exact:
        return await limiter.shared_retry_after(item, scope, client)
    return limiter.reported_retry_after(item, scope, client)


async def enforce_default_rate_limit(request: Request) -> None:
    """Global dependency: per-client RATE_LIMIT_DEFAULT on every API route (health exempt)."""
    if request.url.path in _DEFAULT_LIMIT_EXEMPT_PATHS:
        return
    retry_after = await retry_after_if_limited(request, settings.rate_limit_default, "default")
    if retry_after is not None:
        raise _too_many_requests(retry_after)
