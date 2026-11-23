"""Tests for worker liveness heartbeat and shutdown hooks (src.workers.run_workers)."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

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
