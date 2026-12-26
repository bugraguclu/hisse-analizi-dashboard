import asyncio
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.core.config import settings


def build_engine_kwargs(database_url: str, *, for_locks: bool = False) -> dict[str, Any]:
    """Build dialect-appropriate kwargs for ``create_async_engine``.

    Pool sizing and asyncpg timeouts are applied only for PostgreSQL; SQLite test
    URLs (``sqlite+aiosqlite:///test.db`` / ``:memory:``) reject those arguments.
    """
    url = make_url(database_url)
    backend = url.get_backend_name()
    kwargs: dict[str, Any] = {
        "echo": settings.db_echo,
        "pool_pre_ping": True,
    }
    if backend == "sqlite":
        if for_locks and url.database not in (None, "", ":memory:"):
            kwargs["poolclass"] = NullPool
        return kwargs

    if backend == "postgresql" and "asyncpg" in url.drivername:
        connect_args: dict[str, Any] = {}
        if settings.db_command_timeout_seconds > 0:
            connect_args["command_timeout"] = settings.db_command_timeout_seconds
        # JIT compilation only pays off for long analytical queries; on the API's short ones
        # it added 100-400 ms per call.
        server_settings = {"jit": "off", "application_name": "hisse-analizi"}
        if settings.db_statement_timeout_ms > 0:
            server_settings["statement_timeout"] = str(int(settings.db_statement_timeout_ms))
        connect_args["server_settings"] = server_settings
        kwargs["connect_args"] = connect_args

    if for_locks:
        kwargs["poolclass"] = NullPool
    else:
        kwargs["pool_size"] = settings.db_pool_size
        kwargs["max_overflow"] = settings.db_max_overflow
        kwargs["pool_timeout"] = settings.db_pool_timeout_seconds
        kwargs["pool_recycle"] = settings.db_pool_recycle_seconds
    return kwargs


engine = create_async_engine(settings.database_url, **build_engine_kwargs(settings.database_url))
lock_engine = create_async_engine(settings.database_url, **build_engine_kwargs(settings.database_url, for_locks=True))

async_session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session


async def check_database(timeout_seconds: float = 2.0) -> bool:
    """Return True when ``SELECT 1`` succeeds within ``timeout_seconds``."""

    async def _ping() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    try:
        await asyncio.wait_for(_ping(), timeout=timeout_seconds)
    except Exception:
        return False
    return True


async def dispose_engine() -> None:
    """Close every pooled connection (graceful shutdown)."""
    await engine.dispose()
    await lock_engine.dispose()
