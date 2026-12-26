"""Web Push delivery loop (alert_deliveries outbox; see src/services/push_service.py)."""

import asyncio

import structlog

from src.core.config import settings
from src.db.session import async_session_factory
from src.services.push_service import PushService
from src.workers.polling_worker import sleep_or_stop

logger = structlog.get_logger(__name__)

IDLE_INTERVAL_SECONDS = 5.0
DISABLED_RECHECK_SECONDS = 300.0
PURGE_INTERVAL_SECONDS = 3600.0


async def process_push_once() -> dict[str, int]:
    async with async_session_factory() as session:
        stats = await PushService(session).process_pending()
    if stats.get("claimed") or stats.get("dead_lettered"):
        logger.info("push_processing_complete", **stats)
    return stats


async def process_push_backlog(stop: asyncio.Event | None = None) -> int:
    """Send everything that is due in PUSH_CONCURRENCY lanes; returns the number of claimed deliveries.

    One delivery at a time (~0.2 s each) would take minutes to reach a few thousand
    subscribers, and a single unresponsive endpoint would hold up everybody behind it. Each
    lane has its own session and claims its own batches (SKIP LOCKED), so nothing is sent twice.
    """

    async def lane() -> int:
        total = 0
        while stop is None or not stop.is_set():
            claimed = (await process_push_once()).get("claimed", 0)
            total += claimed
            if claimed < settings.push_batch_size:
                break
        return total

    results = await asyncio.gather(*(lane() for _ in range(max(1, settings.push_concurrency))), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            logger.error("push_lane_error", error=f"{type(result).__name__}: {result}")
    return sum(result for result in results if isinstance(result, int))


async def purge_push_once() -> int:
    async with async_session_factory() as session:
        return await PushService(session).purge_finished()


async def push_loop(stop: asyncio.Event | None = None) -> None:
    stop = stop or asyncio.Event()
    loop = asyncio.get_running_loop()
    last_purge = float("-inf")
    logger.info("push_loop_started", enabled=settings.push_enabled)
    while not stop.is_set():
        if not settings.push_enabled:
            # VAPID keys missing: alerts can be managed but nothing is sent.
            await sleep_or_stop(stop, DISABLED_RECHECK_SECONDS)
            continue
        await process_push_backlog(stop)
        if loop.time() - last_purge >= PURGE_INTERVAL_SECONDS:
            last_purge = loop.time()
            try:
                await purge_push_once()
            except Exception as e:
                logger.error("push_purge_error", error=str(e))
        await sleep_or_stop(stop, IDLE_INTERVAL_SECONDS)
    logger.info("push_loop_stopped")
