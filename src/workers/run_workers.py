"""Worker entrypoint: polling, KAP content, KAP triage, notification, news and data-platform loops.

Run with: python -m src.workers.run_workers

CONCURRENCY SAFETY:
- Web Push deliveries (push_loop) are claimed like the e-mail outbox (SKIP LOCKED).
- Source polling is serialized per source by PostgreSQL advisory locks (also against
  the API's admin poll/backfill triggers); outbox entries are claimed with
  SELECT ... FOR UPDATE SKIP LOCKED and notifications are deduplicated by a unique
  constraint. The news and data-platform loops are not replica-aware, so exactly ONE
  worker runs per database: it holds a PostgreSQL advisory lock (:class:`WorkerLock`)
  and a second one waits for it, as a standby that takes over when the first ends
  (WORKER_SINGLE_REPLICA=false skips the lock).

DATA-PLATFORM LOOPS (docs/data-platform.md):
- market_loop (quotes, daily bars, reconciliation, backfill), fundamentals_loop
  (statements → facts → ratios), reference_loop (universe sync, dividends, holders,
  targets, KAP calendar), macro_loop (TCMB rates, inflation, FX bulletins) and
  quality_loop (cross-source checks, freshness). Each lives in its own module and
  is optional: a missing module is logged and skipped, so the worker keeps running
  during partial deployments.

SHUTDOWN:
- SIGTERM/SIGINT stop the cooperative loops (the current company poll / outbox
  entry / job finishes; nothing new starts), waiting at most
  WORKER_SHUTDOWN_TIMEOUT_SECONDS. The news loop is cancelled. Finally the
  shared HTTP client and the DB connection pool are closed.
- Exit code 0 on a requested shutdown, 1 if a loop crashed.
"""

import asyncio
import importlib
import json
import os
import signal
import sys
import time
from collections.abc import Callable, Coroutine, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from src.adapters.tradingview_chart import close_chart_client
from src.adapters.utils import close_http_client
from src.core.config import settings
from src.core.logging import setup_logging
from src.core.shared_store import shared_store
from src.core.time import utcnow
from src.db.session import dispose_engine, lock_engine
from src.services.ingestion import _ADVISORY_LOCK_NAMESPACE, source_lock_key
from src.workers.content_worker import content_loop
from src.workers.news_worker import news_loop
from src.workers.notification_worker import notification_loop
from src.workers.polling_worker import polling_loop, sleep_or_stop
from src.workers.push_worker import push_loop
from src.workers.triage_worker import triage_loop

logger = structlog.get_logger(__name__)

# (task name, module, loop function) — every loop takes the shared stop event.
DATA_PLATFORM_LOOPS: tuple[tuple[str, str, str], ...] = (
    ("calendar", "src.workers.calendar_worker", "calendar_loop"),
    ("market", "src.workers.market_worker", "market_loop"),
    ("fundamentals", "src.workers.fundamentals_worker", "fundamentals_loop"),
    ("reference", "src.workers.reference_worker", "reference_loop"),
    ("macro", "src.workers.macro_worker", "macro_loop"),
    ("quality", "src.workers.quality_worker", "quality_loop"),
)

LoopFactory = Callable[[asyncio.Event], Coroutine[Any, Any, None]]


def load_data_platform_loops() -> list[tuple[str, LoopFactory]]:
    """Resolve the optional data-platform loops; missing modules are skipped."""
    loops: list[tuple[str, LoopFactory]] = []
    for name, module_name, attribute in DATA_PLATFORM_LOOPS:
        try:
            module = importlib.import_module(module_name)
            loop = getattr(module, attribute)
        except (ImportError, AttributeError) as e:
            logger.warning("data_platform_loop_unavailable", loop=name, module=module_name, error=str(e))
            continue
        loops.append((name, loop))
    return loops


def _install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _request_stop, stop, sig)
        except (NotImplementedError, RuntimeError):  # e.g. Windows
            pass


def _request_stop(stop: asyncio.Event, sig: signal.Signals) -> None:
    if not stop.is_set():
        logger.info("worker_shutdown_requested", signal=sig.name)
        stop.set()


def write_heartbeat(path: Path, *, loops: dict[str, str], now: datetime | None = None) -> None:
    """Atomically write the worker liveness heartbeat JSON file."""
    moment = now or utcnow()
    payload = {
        "pid": os.getpid(),
        "timestamp": moment.isoformat(),
        "epoch": moment.timestamp(),
        "loops": loops,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    os.replace(tmp_path, path)


def check_heartbeat(
    path: str | Path | None = None,
    *,
    max_age_seconds: float | None = None,
    now: float | None = None,
) -> bool:
    """Return ``True`` when the worker heartbeat file exists and is fresh."""
    raw_path = settings.worker_heartbeat_path if path is None else str(path)
    if not raw_path:
        return False
    heartbeat_file = Path(raw_path)
    try:
        data = json.loads(heartbeat_file.read_text(encoding="utf-8"))
        epoch = float(data["epoch"])
    except (OSError, ValueError, TypeError, KeyError):
        return False
    loops = data.get("loops")
    if isinstance(loops, dict) and any(state == "crashed" for state in loops.values()):
        return False
    budget = (
        max(90.0, float(settings.worker_heartbeat_interval_seconds) * 3.0)
        if max_age_seconds is None
        else max_age_seconds
    )
    current = time.time() if now is None else now
    age = current - epoch
    return -5.0 <= age <= budget


def _task_states(tasks: Sequence[asyncio.Task[Any]]) -> dict[str, str]:
    states: dict[str, str] = {}
    for task in tasks:
        if not task.done():
            states[task.get_name()] = "running"
        elif task.cancelled():
            states[task.get_name()] = "cancelled"
        elif task.exception() is not None:
            states[task.get_name()] = "crashed"
        else:
            states[task.get_name()] = "stopped"
    return states


async def _heartbeat_loop(stop: asyncio.Event, watched: Sequence[asyncio.Task[Any]]) -> None:
    raw_path = (settings.worker_heartbeat_path or "").strip()
    if not raw_path:
        return
    path = Path(raw_path)
    interval = max(1.0, float(settings.worker_heartbeat_interval_seconds))
    try:
        while not stop.is_set():
            try:
                write_heartbeat(path, loops=_task_states(watched))
            except OSError as e:
                logger.warning("worker_heartbeat_write_failed", path=str(path), error=str(e))
            await sleep_or_stop(stop, interval)
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


class WorkerLock:
    """Makes this the only worker of its database: an advisory lock on its own connection.

    PostgreSQL drops it with the connection, so a killed worker never blocks the next one.
    """

    RETRY_SECONDS = 5.0
    CHECK_SECONDS = 30.0

    def __init__(self) -> None:
        self._key = source_lock_key("worker:single")
        self._conn: AsyncConnection | None = None

    async def try_acquire(self) -> bool:
        """``False`` = another worker holds it; raises when the database cannot be reached."""
        conn = await lock_engine.connect()
        try:
            acquired = bool(
                (await conn.execute(select(func.pg_try_advisory_lock(_ADVISORY_LOCK_NAMESPACE, self._key)))).scalar()
            )
            await conn.commit()
        except BaseException:
            await conn.invalidate()
            raise
        if acquired:
            self._conn = conn
        else:
            await conn.close()
        return acquired

    async def release(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            await conn.invalidate()  # closes the session, and the lock with it

    async def _still_held(self) -> bool:
        if self._conn is None:
            return False
        try:
            await self._conn.execute(select(1))
            await self._conn.commit()
        except Exception as e:  # noqa: BLE001 - the session, and with it the lock, is gone
            logger.warning("worker_lock_connection_lost", error=type(e).__name__)
            await self.release()
            return False
        return True

    async def wait(self, stop: asyncio.Event) -> bool:
        """Block until this is the only worker; ``False`` when asked to stop first."""
        reason = None
        while not stop.is_set():
            try:
                if await self.try_acquire():
                    return True
                waiting_for = "another_worker"
            except Exception as e:  # noqa: BLE001 - database not up yet
                waiting_for = f"database ({type(e).__name__})"
            if waiting_for != reason:
                reason = waiting_for
                logger.warning("worker_waiting_for_lock", waiting_for=reason)
            await sleep_or_stop(stop, self.RETRY_SECONDS)
        return False

    async def guard(self, stop: asyncio.Event) -> None:
        """Take the lock back after a lost connection; end this worker if another one has it."""
        while not stop.is_set():
            await sleep_or_stop(stop, self.CHECK_SECONDS)
            if stop.is_set() or await self._still_held():
                continue
            while not stop.is_set():
                try:
                    acquired = await self.try_acquire()
                except Exception:  # noqa: BLE001 - asyncpg's own errors while the database restarts
                    await sleep_or_stop(stop, self.RETRY_SECONDS)
                    continue
                if not acquired:
                    raise RuntimeError("another worker took over")
                break


async def main() -> int:
    setup_logging()
    stop = asyncio.Event()
    _install_signal_handlers(stop)
    if not settings.worker_single_replica or lock_engine.dialect.name != "postgresql":
        return await _run_loops(stop, None)
    lock = WorkerLock()
    waiting = asyncio.create_task(lock.wait(stop), name="single_worker_lock")
    standby = asyncio.create_task(_heartbeat_loop(stop, (waiting,)))  # a standby is healthy too
    try:
        acquired = await waiting
    finally:
        standby.cancel()
        await asyncio.gather(standby, return_exceptions=True)
    if not acquired:
        await dispose_engine()
        return 0
    try:
        return await _run_loops(stop, lock)
    finally:
        await lock.release()


async def _run_loops(stop: asyncio.Event, lock: WorkerLock | None) -> int:
    crashed = False

    def _on_done(task: asyncio.Task[None]) -> None:
        nonlocal crashed
        if task.cancelled() or task.exception() is None:
            return
        crashed = True
        logger.error("worker_task_crashed", task=task.get_name(), error=repr(task.exception()))
        stop.set()

    cooperative = [
        asyncio.create_task(polling_loop(stop), name="polling"),
        asyncio.create_task(notification_loop(stop), name="notifications"),
        asyncio.create_task(push_loop(stop), name="push"),
        asyncio.create_task(content_loop(stop), name="kap_content"),
        asyncio.create_task(triage_loop(stop), name="kap_triage"),
        asyncio.create_task(news_loop(stop), name="news"),
    ]
    for name, loop_factory in load_data_platform_loops():
        cooperative.append(asyncio.create_task(loop_factory(stop), name=name))
    if lock is not None:
        cooperative.append(asyncio.create_task(lock.guard(stop), name="single_worker_lock"))
    heartbeat_task = asyncio.create_task(_heartbeat_loop(stop, tuple(cooperative)), name="heartbeat")
    all_tasks = (*cooperative, heartbeat_task)
    for task in all_tasks:
        task.add_done_callback(_on_done)
    logger.info(
        "worker_started",
        single_replica=settings.worker_single_replica,
        loops=[task.get_name() for task in all_tasks],
    )

    await stop.wait()

    _done, pending = await asyncio.wait(all_tasks, timeout=settings.worker_shutdown_timeout_seconds)
    for task in pending:
        logger.warning("worker_task_forced_stop", task=task.get_name())
        task.cancel()
    await asyncio.gather(*all_tasks, return_exceptions=True)

    close_chart_client("worker_shutdown")
    await close_http_client()
    await shared_store.close()
    await dispose_engine()
    logger.info("worker_stopped", crashed=crashed)
    return 1 if crashed else 0


if __name__ == "__main__":
    if "--healthcheck" in sys.argv[1:]:
        sys.exit(0 if check_heartbeat() else 1)
    sys.exit(asyncio.run(main()))
