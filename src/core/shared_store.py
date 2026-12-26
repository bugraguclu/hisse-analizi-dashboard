"""Optional Redis (``REDIS_URL``) shared by every API replica and the worker.

It holds what must be counted once for the whole site: rate limits, assistant slots, the
kap.org.tr gate and the shared response cache (docs/olcekleme.md). Nothing in it is
precious: every key expires, and each user of the store has its own in-process fallback.

Redis is never allowed to hold up the site. A command may take ``OP_TIMEOUT_SECONDS``;
the first failure marks the store as down, and until a background ``PING`` succeeds every
call raises :class:`StoreUnavailable` at once, without touching the network. The outage is
logged once per ``LOG_INTERVAL_SECONDS``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import TYPE_CHECKING, Any, TypeVar

import structlog

from src.core.config import settings

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = structlog.get_logger(__name__)

T = TypeVar("T")

KEY_PREFIX = "hisse:"
OP_TIMEOUT_SECONDS = 0.5
RETRY_SECONDS = 5.0  # between two attempts to reach a store that is down
LOG_INTERVAL_SECONDS = 60.0
_MAX_CONNECTIONS = 20


class StoreUnavailable(Exception):
    """No shared store now (not configured, down or too slow): use the in-process fallback."""


def _connect() -> Redis:
    from redis.asyncio import BlockingConnectionPool, Redis
    from redis.asyncio.retry import Retry
    from redis.backoff import NoBackoff

    pool = BlockingConnectionPool.from_url(
        settings.redis_url,
        max_connections=_MAX_CONNECTIONS,
        timeout=OP_TIMEOUT_SECONDS,
        socket_timeout=OP_TIMEOUT_SECONDS,
        socket_connect_timeout=OP_TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), 1),
    )
    return Redis.from_pool(pool)


class SharedStore:
    def __init__(self, connect: Callable[[], Redis] | None = None) -> None:
        self._connect = connect
        self._client: Redis | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._down = False
        self._retry_at = 0.0
        self._logged_at = float("-inf")
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def enabled(self) -> bool:
        return self._connect is not None or bool(settings.redis_url)

    async def run(self, command: Callable[[Redis], Awaitable[T]], timeout: float = OP_TIMEOUT_SECONDS) -> T:
        """``await command(client)``; any failure or delay becomes :class:`StoreUnavailable`."""
        try:
            client = self._ready_client()
            async with asyncio.timeout(timeout):
                return await command(client)
        except StoreUnavailable:
            raise
        except Exception as e:  # noqa: BLE001 - whatever is wrong with Redis, the site keeps answering
            self._mark_down(e)
            raise StoreUnavailable(type(e).__name__) from e

    def background(self, work: Coroutine[Any, Any, Any]) -> None:
        """Run ``work`` without waiting for it; :class:`StoreUnavailable` is not an error there."""

        async def quietly() -> None:
            try:
                await work
            except StoreUnavailable:
                pass

        task = asyncio.get_running_loop().create_task(quietly())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        if self._loop is asyncio.get_running_loop():
            if self._tasks:
                await asyncio.wait(self._tasks, timeout=OP_TIMEOUT_SECONDS)
            if self._client is not None:
                try:
                    await self._client.aclose()
                except Exception as e:  # noqa: BLE001 - shutting down
                    logger.info("shared_store_close_failed", error=type(e).__name__)
        self._client = self._loop = None

    def _ready_client(self) -> Redis:
        if not self.enabled:
            raise StoreUnavailable("REDIS_URL is not set")
        loop = asyncio.get_running_loop()
        if self._client is None or self._loop is not loop:  # connections belong to one event loop
            self._client = (self._connect or _connect)()
            self._loop, self._down = loop, False
        if self._down:
            if loop.time() >= self._retry_at:
                self._retry_at = loop.time() + RETRY_SECONDS
                self.background(self._probe(self._client))
            raise StoreUnavailable("down")
        return self._client

    async def _probe(self, client: Redis) -> None:
        try:
            async with asyncio.timeout(OP_TIMEOUT_SECONDS):
                await client.ping()
        except Exception as e:  # noqa: BLE001
            self._mark_down(e)
            return
        self._down = False
        logger.info("shared_store_recovered")

    def _mark_down(self, error: Exception) -> None:
        now = asyncio.get_running_loop().time()
        self._down, self._retry_at = True, now + RETRY_SECONDS
        if now - self._logged_at >= LOG_INTERVAL_SECONDS:
            self._logged_at = now
            logger.warning(
                "shared_store_unavailable",
                error=f"{type(error).__name__}: {error}"[:200],
                hint="Each process now counts on its own; the store is retried in the background.",
            )


shared_store = SharedStore()
