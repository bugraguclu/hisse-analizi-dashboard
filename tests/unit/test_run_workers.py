"""Tests for worker liveness heartbeat and shutdown hooks (src.workers.run_workers)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from src.workers import run_workers as rw


def test_write_and_check_heartbeat_states(tmp_path):
    hb = tmp_path / "worker.heartbeat"
    assert rw.check_heartbeat(hb) is False  # missing

    now = datetime(2026, 9, 23, 12, 0, tzinfo=timezone.utc)
    rw.write_heartbeat(hb, loops={"market": "running", "news": "running"}, now=now)
    assert rw.check_heartbeat(hb, max_age_seconds=90.0, now=now.timestamp() + 30.0) is True
    assert rw.check_heartbeat(hb, max_age_seconds=90.0, now=now.timestamp() + 120.0) is False  # stale

    # Crashed loop recorded inside heartbeat must fail healthcheck
    rw.write_heartbeat(hb, loops={"market": "crashed", "news": "running"}, now=now)
    assert rw.check_heartbeat(hb, max_age_seconds=90.0, now=now.timestamp() + 5.0) is False

    # Corrupt file fails healthcheck safely
    hb.write_text("{not-json", encoding="utf-8")
    assert rw.check_heartbeat(hb, max_age_seconds=90.0, now=now.timestamp()) is False


async def test_heartbeat_loop_writes_then_removes_file_on_stop(tmp_path, monkeypatch):
    hb = tmp_path / "live.heartbeat"
    monkeypatch.setattr(rw.settings, "worker_heartbeat_path", str(hb))
    monkeypatch.setattr(rw.settings, "worker_heartbeat_interval_seconds", 60.0)

    stop = asyncio.Event()
    watched = asyncio.create_task(stop.wait(), name="market")
    task = asyncio.create_task(rw._heartbeat_loop(stop, (watched,)))

    for _ in range(50):
        if hb.exists():
            break
        await asyncio.sleep(0.01)

    assert hb.exists()
    payload = json.loads(hb.read_text(encoding="utf-8"))
    assert payload["loops"] == {"market": "running"}
    assert rw.check_heartbeat(hb, max_age_seconds=60.0) is True

    stop.set()
    await asyncio.gather(task, watched)
    assert not hb.exists()


async def test_main_graceful_shutdown_closes_chart_ws_http_and_engine(tmp_path, monkeypatch):
    hb = tmp_path / "main.heartbeat"
    monkeypatch.setattr(rw.settings, "worker_heartbeat_path", str(hb))
    monkeypatch.setattr(rw.settings, "worker_heartbeat_interval_seconds", 60.0)
    monkeypatch.setattr(rw.settings, "worker_shutdown_timeout_seconds", 2.0)
    monkeypatch.setattr(rw.settings, "worker_single_replica", False)  # the lock has its own tests below

    closed: list[str] = []

    async def quick_loop(stop: asyncio.Event) -> None:
        stop.set()
        await stop.wait()

    async def noop_loop(stop: asyncio.Event) -> None:
        await stop.wait()

    monkeypatch.setattr(rw, "polling_loop", quick_loop)
    monkeypatch.setattr(rw, "notification_loop", noop_loop)
    monkeypatch.setattr(rw, "push_loop", noop_loop)
    monkeypatch.setattr(rw, "news_loop", noop_loop)
    monkeypatch.setattr(rw, "load_data_platform_loops", lambda: [])
    monkeypatch.setattr(rw, "close_chart_client", lambda reason="shutdown": closed.append(f"ws:{reason}"))

    async def fake_close_http() -> None:
        closed.append("http")

    async def fake_dispose() -> None:
        closed.append("db")

    monkeypatch.setattr(rw, "close_http_client", fake_close_http)
    monkeypatch.setattr(rw, "dispose_engine", fake_dispose)

    exit_code = await rw.main()
    assert exit_code == 0
    assert closed == ["ws:worker_shutdown", "http", "db"]
    assert not hb.exists()


@pytest.fixture
async def lock_engine(pg_url, monkeypatch):
    """A private advisory-lock key, so parallel test processes do not wait for each other."""
    engine = create_async_engine(pg_url, poolclass=NullPool)
    try:
        async with engine.connect():
            pass
    except Exception as e:  # database not reachable in this environment
        pytest.skip(f"PostgreSQL test database unavailable: {type(e).__name__}")
    key = uuid.uuid4().int & 0x7FFFFFFF
    monkeypatch.setattr(rw, "lock_engine", engine)
    monkeypatch.setattr(rw, "source_lock_key", lambda _code: key)
    monkeypatch.setattr(rw.WorkerLock, "RETRY_SECONDS", 0.05)
    monkeypatch.setattr(rw.WorkerLock, "CHECK_SECONDS", 0.05)
    yield engine
    await engine.dispose()


async def _kill_session(engine, lock: rw.WorkerLock) -> None:
    assert lock._conn is not None
    pid = (await lock._conn.execute(text("SELECT pg_backend_pid()"))).scalar()
    await lock._conn.commit()
    async with engine.connect() as conn:
        await conn.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
        await conn.commit()


async def test_second_worker_waits_until_the_first_one_ends(lock_engine):
    first, second = rw.WorkerLock(), rw.WorkerLock()
    stop = asyncio.Event()
    assert await first.wait(stop)
    waiting = asyncio.create_task(second.wait(stop))
    await asyncio.sleep(0.2)
    assert not waiting.done()
    await first.release()
    assert await asyncio.wait_for(waiting, timeout=5)
    await second.release()


async def test_waiting_worker_can_be_stopped(lock_engine):
    first, second = rw.WorkerLock(), rw.WorkerLock()
    stop = asyncio.Event()
    assert await first.wait(stop)
    waiting = asyncio.create_task(second.wait(stop))
    await asyncio.sleep(0.05)
    stop.set()
    assert await asyncio.wait_for(waiting, timeout=5) is False
    await first.release()


async def test_worker_takes_its_lock_back_after_a_lost_connection(lock_engine):
    lock, other, stop = rw.WorkerLock(), rw.WorkerLock(), asyncio.Event()
    assert await lock.wait(stop)
    guard = asyncio.create_task(lock.guard(stop))
    await _kill_session(lock_engine, lock)
    await asyncio.sleep(0.5)
    assert not guard.done() and await other.try_acquire() is False
    stop.set()
    await asyncio.wait_for(guard, timeout=5)
    await lock.release()


async def test_worker_survives_a_database_that_is_still_starting(lock_engine, monkeypatch):
    lock, stop, attempts, real = rw.WorkerLock(), asyncio.Event(), 0, rw.WorkerLock.try_acquire
    assert await lock.wait(stop)

    async def starting(self) -> bool:
        nonlocal attempts
        attempts += 1
        if attempts < 3:  # asyncpg's own error, which SQLAlchemy passes on as it is
            raise asyncpg.exceptions.CannotConnectNowError("the database system is starting up")
        return await real(self)

    monkeypatch.setattr(rw.WorkerLock, "try_acquire", starting)
    guard = asyncio.create_task(lock.guard(stop))
    await _kill_session(lock_engine, lock)
    async with asyncio.timeout(5):
        while attempts < 3 and not guard.done():
            await asyncio.sleep(0.02)
    assert not guard.done()
    stop.set()
    await asyncio.wait_for(guard, timeout=5)
    await lock.release()


async def test_worker_ends_when_another_one_took_over(lock_engine, monkeypatch):
    lock, other, stop = rw.WorkerLock(), rw.WorkerLock(), asyncio.Event()
    assert await lock.wait(stop)
    await _kill_session(lock_engine, lock)
    for _ in range(100):  # the server releases the lock once the session is gone
        if await other.try_acquire():
            break
        await asyncio.sleep(0.02)
    with pytest.raises(RuntimeError, match="another worker"):
        await asyncio.wait_for(lock.guard(stop), timeout=5)
    await other.release()


async def test_worker_waits_for_a_database_that_is_not_up_yet(lock_engine, monkeypatch):
    lock, attempts, real = rw.WorkerLock(), 0, rw.WorkerLock.try_acquire

    async def flaky(self) -> bool:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise ConnectionRefusedError
        return await real(self)

    monkeypatch.setattr(rw.WorkerLock, "try_acquire", flaky)
    assert await asyncio.wait_for(lock.wait(asyncio.Event()), timeout=5)
    assert attempts == 3
    await lock.release()


async def test_main_is_a_healthy_standby_until_it_gets_the_lock(lock_engine, tmp_path, monkeypatch):
    hb = tmp_path / "standby.heartbeat"
    monkeypatch.setattr(rw.settings, "worker_heartbeat_path", str(hb))
    monkeypatch.setattr(rw.settings, "worker_single_replica", True)
    started = asyncio.Event()

    async def run_loops(_stop: asyncio.Event, lock: rw.WorkerLock | None) -> int:
        assert lock is not None and lock._conn is not None
        started.set()
        return 0

    monkeypatch.setattr(rw, "_run_loops", run_loops)
    first = rw.WorkerLock()
    assert await first.wait(asyncio.Event())
    main = asyncio.create_task(rw.main())
    await asyncio.sleep(0.3)
    assert not started.is_set() and rw.check_heartbeat(hb)
    await first.release()
    assert await asyncio.wait_for(main, timeout=5) == 0
    assert started.is_set() and await first.try_acquire()  # main() gave it back
    await first.release()
