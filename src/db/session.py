import asyncio
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.config import settings



def _engine_options() -> dict[str, Any]:
    """Pool size and per-connection settings (PostgreSQL only; SQLite has neither)."""
    if not settings.database_url.startswith("postgresql"):
        return {}
    server_settings = {
        # JIT compilation only pays off for long analytical queries; on the API's short ones
        # it added 100-400 ms per call.
        "jit": "off",
        "application_name": "hisse-analizi",
    }
    if settings.db_statement_timeout_ms > 0:
        server_settings["statement_timeout"] = str(settings.db_statement_timeout_ms)
    return {
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_timeout": settings.db_pool_timeout_seconds,
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "connect_args": {"server_settings": server_settings},
    }


engine = create_async_engine(settings.database_url, echo=settings.db_echo, **_engine_options())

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
