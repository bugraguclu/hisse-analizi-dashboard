"""Ingestion job bookkeeping: ``ingestion_runs`` rows plus the legacy ``polling_state``.

Every worker loop cycle (and every admin-triggered run) is wrapped in
:func:`run_job`, so ``/data/status`` can show when each dataset last refreshed,
how many items succeeded and the last error — regardless of which worker module
produced it. Jobs that replace an old polling source (``price``,
``financials``) also update that source's ``polling_state`` row, which keeps the
dashboard's ingestion indicator working unchanged.

Usage::

    async with run_job("market.quotes", scope="universe") as run:
        ...
        run.items_total, run.items_ok, run.items_failed = 630, 628, 2
        run.details["symbols_missing"] = ["AVTUR", "ISYAT"]

Raising inside the block marks the run ``failed`` (the exception propagates);
``items_failed > 0`` with ``items_ok > 0`` marks it ``partial``.
"""

from __future__ import annotations

import asyncio
import uuid
import zlib
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.db.models import IngestionRun, Source
from src.db.repository import PollingStateRepository
from src.db.session import async_session_factory, lock_engine

logger = structlog.get_logger(__name__)

# Advisory lock namespace ("HISS"); the key is a stable hash of the source code.
_ADVISORY_LOCK_NAMESPACE = 0x48495353
_BOOKKEEPING_TIMEOUT_SECONDS = 5.0

# Jobs that took over a legacy polling source keep its polling_state row current.
JOB_SOURCE_CODES: dict[str, str] = {
    "market.bars.daily": "price",
    "fundamentals.statements": "financials",
}


def source_lock_key(source_code: str) -> int:
    """Advisory lock key, stable across processes (``hash()`` is salted per process)."""
    return zlib.crc32(source_code.encode("utf-8")) & 0x7FFFFFFF


def _consume_task_exception(task: asyncio.Task[Any]) -> None:
    if not task.cancelled():
        with suppress(BaseException):
            task.exception()


@asynccontextmanager
async def source_lock(source_code: str) -> AsyncIterator[bool]:
    """Non-blocking advisory lock held for the cycle on a dedicated non-pooled connection.

    Yields ``False`` when another process holds it. Unlock is shielded/bounded on
    exit and any exception or cancellation invalidates the connection so PostgreSQL
    never retains a leaked session-level advisory lock.
    """
    key = source_lock_key(source_code)
    async with lock_engine.connect() as conn:
        acquired = bool(
            (await conn.execute(select(func.pg_try_advisory_lock(_ADVISORY_LOCK_NAMESPACE, key)))).scalar()
        )
        await conn.commit()  # do not sit "idle in transaction" for the whole cycle
        try:
            yield acquired
        finally:
            if acquired:
                async def _unlock() -> None:
                    await conn.execute(select(func.pg_advisory_unlock(_ADVISORY_LOCK_NAMESPACE, key)))
                    await conn.commit()

                unlock_task = asyncio.create_task(_unlock())
                unlock_task.add_done_callback(_consume_task_exception)
                try:
                    await asyncio.wait_for(asyncio.shield(unlock_task), timeout=_BOOKKEEPING_TIMEOUT_SECONDS)
                except BaseException as e:
                    if not unlock_task.done():
                        unlock_task.cancel()
                    logger.warning("advisory_unlock_failed", source=source_code, error=f"{type(e).__name__}: {e}")
                    with suppress(BaseException):
                        await conn.invalidate()
                    if not isinstance(e, Exception):
                        raise


@dataclass
class JobRun:
    job: str
    scope: str | None
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    started_at: datetime = field(default_factory=utcnow)
    items_total: int = 0
    items_ok: int = 0
    items_failed: int = 0
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    @property
    def status(self) -> str:
        if self.error:
            return "failed"
        if self.items_failed and self.items_ok:
            return "partial"
        if self.items_failed and not self.items_ok and self.items_total:
            return "failed"
        return "ok"


async def _write(run: JobRun, finished: bool) -> None:
    async with async_session_factory() as session:
        row = await session.get(IngestionRun, run.id)
        if row is None:
            row = IngestionRun(id=run.id, job=run.job, scope=run.scope, started_at=run.started_at)
            session.add(row)
        row.status = run.status if finished else "running"
        row.items_total = run.items_total
        row.items_ok = run.items_ok
        row.items_failed = run.items_failed
        row.error = run.error[:2000] if run.error else None
        row.details_json = run.details or None
        if finished:
            row.finished_at = utcnow()
            source_code = JOB_SOURCE_CODES.get(run.job)
            if source_code:
                await _update_polling_state(session, source_code, run)
        await session.commit()


async def _update_polling_state(session: AsyncSession, source_code: str, run: JobRun) -> None:
    source = (await session.execute(select(Source).where(Source.code == source_code))).scalar_one_or_none()
    if source is None:
        return
    repo = PollingStateRepository(session)
    await repo.upsert(source.id)
    if run.status == "failed":
        await repo.update_failure(source.id, run.error or f"{run.items_failed}/{run.items_total} items failed")
    else:
        note = f"{run.items_failed}/{run.items_total} öğe başarısız" if run.items_failed else None
        await repo.update_success(source.id, warning=note)


#: Bookkeeping writes left running after a cancellation (strong refs so they are not GC'd).
_PENDING_WRITES: set[asyncio.Task[None]] = set()


@asynccontextmanager
async def run_job(job: str, scope: str | None = None) -> AsyncIterator[JobRun]:
    """Record one ingestion run around the ``async with`` block (see module docstring)."""
    run = JobRun(job=job, scope=scope)
    try:
        await asyncio.wait_for(_write(run, finished=False), timeout=_BOOKKEEPING_TIMEOUT_SECONDS)
    except Exception as e:  # bookkeeping must never break ingestion
        logger.warning("ingestion_run_start_not_recorded", job=job, error=str(e))
    try:
        yield run
    except BaseException as e:
        run.error = f"{type(e).__name__}: {e}"
        raise
    finally:
        write_task = asyncio.create_task(_write(run, finished=True))
        write_task.add_done_callback(_consume_task_exception)
        cancelled_exc: BaseException | None = None
        try:
            await asyncio.wait_for(asyncio.shield(write_task), timeout=_BOOKKEEPING_TIMEOUT_SECONDS)
        except BaseException as e:
            if not write_task.done():
                if isinstance(e, TimeoutError):
                    write_task.cancel()
                else:
                    # Cancelled (e.g. worker shutdown) while the shielded bookkeeping write is
                    # still running: let it finish instead of cancelling it, otherwise the
                    # ingestion_runs row stays "running" with no finished_at.
                    _PENDING_WRITES.add(write_task)
                    write_task.add_done_callback(_PENDING_WRITES.discard)
            logger.warning("ingestion_run_not_recorded", job=job, error=f"{type(e).__name__}: {e}")
            if not isinstance(e, Exception):
                cancelled_exc = e
        logger.info(
            "ingestion_run",
            job=job,
            scope=scope,
            status=run.status,
            items_total=run.items_total,
            items_ok=run.items_ok,
            items_failed=run.items_failed,
            duration_seconds=round((utcnow() - run.started_at).total_seconds(), 1),
        )
        if cancelled_exc is not None:
            raise cancelled_exc


async def latest_runs(session: AsyncSession, jobs: Sequence[str] | None = None, per_job: int = 1) -> list[IngestionRun]:
    """Most recent run(s) of every job (or of ``jobs``), newest first."""
    rank = (
        func.row_number()
        .over(partition_by=IngestionRun.job, order_by=(desc(IngestionRun.started_at), desc(IngestionRun.id)))
        .label("rank")
    )
    ranked = select(IngestionRun.id, rank)
    if jobs:
        ranked = ranked.where(IngestionRun.job.in_(list(jobs)))
    ranked_sq = ranked.subquery()
    q = (
        select(IngestionRun)
        .join(ranked_sq, ranked_sq.c.id == IngestionRun.id)
        .where(ranked_sq.c.rank <= max(1, per_job))
        .order_by(IngestionRun.job, desc(IngestionRun.started_at))
    )
    return list((await session.execute(q)).scalars().all())
