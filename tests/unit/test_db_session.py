"""Unit tests for dialect-aware DB engine construction in ``src.db.session``."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from src.db import session as db_session


def test_build_engine_kwargs_omits_pg_only_options_for_sqlite():
    for url in ("sqlite+aiosqlite:///test.db", "sqlite+aiosqlite:///:memory:"):
        kwargs = db_session.build_engine_kwargs(url)
        assert kwargs["pool_pre_ping"] is True
        assert "pool_size" not in kwargs
        assert "max_overflow" not in kwargs
        assert "pool_timeout" not in kwargs
        assert "pool_recycle" not in kwargs
        assert kwargs["connect_args"] == {"server_settings": {"jit": "off", "application_name": "hisse-analizi"}}
        assert "poolclass" not in kwargs

    file_lock_kwargs = db_session.build_engine_kwargs("sqlite+aiosqlite:///test.db", for_locks=True)
    assert file_lock_kwargs["poolclass"] is NullPool

    mem_lock_kwargs = db_session.build_engine_kwargs("sqlite+aiosqlite:///:memory:", for_locks=True)
    assert "poolclass" not in mem_lock_kwargs


async def test_sqlite_memory_engine_executes_select_one():
    kwargs = db_session.build_engine_kwargs("sqlite+aiosqlite:///:memory:")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", **kwargs)
    try:
        async with engine.connect() as conn:
            result = (await conn.execute(text("SELECT 1"))).scalar_one()
        assert result == 1
    finally:
        await engine.dispose()


def test_build_engine_kwargs_applies_pool_and_timeouts_for_asyncpg(monkeypatch):
    monkeypatch.setattr(db_session.settings, "db_pool_size", 12)
    monkeypatch.setattr(db_session.settings, "db_max_overflow", 18)
    monkeypatch.setattr(db_session.settings, "db_pool_timeout_seconds", 45.0)
    monkeypatch.setattr(db_session.settings, "db_pool_recycle_seconds", 600)
    monkeypatch.setattr(db_session.settings, "db_command_timeout_seconds", 25.0)
    monkeypatch.setattr(db_session.settings, "db_statement_timeout_ms", 19000)

    url = "postgresql+asyncpg://hisse:hisse@localhost:5432/hisse_analizi"
    kwargs = db_session.build_engine_kwargs(url)
    assert kwargs["pool_size"] == 12
    assert kwargs["max_overflow"] == 18
    assert kwargs["pool_timeout"] == 45.0
    assert kwargs["pool_recycle"] == 600
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["connect_args"] == {
        "command_timeout": 25.0,
        "server_settings": {"jit": "off", "application_name": "hisse-analizi", "statement_timeout": "19000"},
    }

    lock_kwargs = db_session.build_engine_kwargs(url, for_locks=True)
    assert lock_kwargs["poolclass"] is NullPool
    assert lock_kwargs["pool_pre_ping"] is True
    assert "pool_size" not in lock_kwargs
    assert "max_overflow" not in lock_kwargs
    assert "pool_timeout" not in lock_kwargs
    assert lock_kwargs["connect_args"] == {
        "command_timeout": 25.0,
        "server_settings": {"jit": "off", "application_name": "hisse-analizi", "statement_timeout": "19000"},
    }


def test_build_engine_kwargs_omits_zero_timeouts_on_asyncpg(monkeypatch):
    monkeypatch.setattr(db_session.settings, "db_command_timeout_seconds", 0.0)
    monkeypatch.setattr(db_session.settings, "db_statement_timeout_ms", 0)

    kwargs = db_session.build_engine_kwargs("postgresql+asyncpg://u:p@localhost:5432/db")
    assert kwargs["connect_args"] == {"server_settings": {"jit": "off", "application_name": "hisse-analizi"}}
