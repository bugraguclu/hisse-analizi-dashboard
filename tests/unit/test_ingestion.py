"""Tests for ``src.services.ingestion``: ``run_job`` cancellation safety and ``source_lock``."""

from __future__ import annotations

import asyncio
import contextlib

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.db.models import IngestionRun
from src.services import ingestion


def test_source_lock_key_is_deterministic_positive_31bit():
    k1 = ingestion.source_lock_key("quality.daily")
    k2 = ingestion.source_lock_key("quality.daily")
    assert k1 == k2
    assert 0 <= k1 <= 0x7FFFFFFF


async def test_run_job_records_finished_at_on_cancellation(pg_session, pg_url, monkeypatch):
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    test_engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(ingestion, "async_session_factory", factory)

    started = asyncio.Event()

    async def _worker() -> None:
        async with ingestion.run_job("quality.daily", scope="cancel-test") as run:
            run.items_total = 3
            run.items_ok = 1
            started.set()
            await asyncio.sleep(30)

    try:
        task = asyncio.create_task(_worker())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        async with factory() as check_session:
            row = (
                await check_session.execute(
                    select(IngestionRun).where(IngestionRun.job == "quality.daily", IngestionRun.scope == "cancel-test")
                )
            ).scalar_one()
        assert row.status == "failed"
        assert row.finished_at is not None
        assert row.error and "CancelledError" in row.error
    finally:
        await test_engine.dispose()


async def test_run_job_records_ok_on_completion(pg_session, pg_url, monkeypatch):
    schema = (await pg_session.execute(text("show search_path"))).scalar()
    test_engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(ingestion, "async_session_factory", factory)

    try:
        async with ingestion.run_job("quality.daily", scope="ok-test") as run:
            run.items_total = 2
            run.items_ok = 2

        async with factory() as check_session:
            row = (
                await check_session.execute(
                    select(IngestionRun).where(IngestionRun.job == "quality.daily", IngestionRun.scope == "ok-test")
                )
            ).scalar_one()
        assert row.status == "ok"
        assert row.finished_at is not None
        assert row.items_ok == 2
    finally:
        await test_engine.dispose()


async def test_source_lock_uses_lock_engine_blocks_contention_and_releases_on_cancel(pg_url, monkeypatch):
    # Ensure pg_session/PostgreSQL is reachable before running lock test
    test_lock_engine = create_async_engine(pg_url, poolclass=NullPool)
    monkeypatch.setattr(ingestion, "lock_engine", test_lock_engine)
    lock_name = "test.ingestion.source_lock"

    try:
        async with ingestion.source_lock(lock_name) as first:
            assert first is True
            async with ingestion.source_lock(lock_name) as second:
                assert second is False

        # Re-acquiring after clean exit succeeds
        async with ingestion.source_lock(lock_name) as third:
            assert third is True

        # Cancellation while holding the lock must release/invalidate cleanly
        acquired_event = asyncio.Event()

        async def _holder() -> None:
            async with ingestion.source_lock(lock_name) as ok:
                assert ok is True
                acquired_event.set()
                await asyncio.sleep(30)

        task = asyncio.create_task(_holder())
        await acquired_event.wait()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        async with ingestion.source_lock(lock_name) as after_cancel:
            assert after_cancel is True
    finally:
        await test_lock_engine.dispose()


async def test_run_job_reraises_cancelled_error_during_finally_cleanup(monkeypatch):
    write_started = asyncio.Event()
    write_calls = 0

    async def fake_write(run, finished: bool) -> None:
        nonlocal write_calls
        write_calls += 1
        if finished:
            write_started.set()
            await asyncio.sleep(30)

    monkeypatch.setattr(ingestion, "_write", fake_write)

    async def _worker() -> None:
        async with ingestion.run_job("quality.daily", scope="finally-cancel"):
            return

    task = asyncio.create_task(_worker())
    await write_started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert write_calls == 2


async def test_source_lock_reraises_cancelled_error_during_finally_unlock(monkeypatch):
    unlock_started = asyncio.Event()
    invalidated = False

    class _FakeResult:
        def scalar(self) -> bool:
            return True

    class _FakeConn:
        def __init__(self) -> None:
            self._calls = 0

        async def execute(self, _stmt):
            self._calls += 1
            if self._calls == 1:
                return _FakeResult()
            unlock_started.set()
            await asyncio.sleep(30)
            return _FakeResult()

        async def commit(self) -> None:
            return None

        async def invalidate(self) -> None:
            nonlocal invalidated
            invalidated = True

    class _FakeEngine:
        @contextlib.asynccontextmanager
        async def connect(self):
            yield _FakeConn()

    monkeypatch.setattr(ingestion, "lock_engine", _FakeEngine())

    async def _worker() -> None:
        async with ingestion.source_lock("test.finally.cancel") as acquired:
            assert acquired is True

    task = asyncio.create_task(_worker())
    await unlock_started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert invalidated is True


async def test_run_job_cancellation_does_not_cancel_the_finish_bookkeeping_write(monkeypatch):
    import asyncio as _asyncio
    from contextlib import suppress as _suppress

    from src.services import ingestion as _ingestion

    finish_started = _asyncio.Event()
    recorded: list[bool] = []

    async def fake_write(run, *, finished):
        if finished:
            finish_started.set()
            await _asyncio.sleep(0.05)
            recorded.append(True)

    monkeypatch.setattr(_ingestion, "_write", fake_write)

    async def body():
        async with _ingestion.run_job("test.cancel"):
            pass

    task = _asyncio.create_task(body())
    await finish_started.wait()
    task.cancel()  # e.g. worker shutdown while the run row is being finalised
    with _suppress(_asyncio.CancelledError):
        await task
    await _asyncio.sleep(0.1)
    assert recorded == [True]
