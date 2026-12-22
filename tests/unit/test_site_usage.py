"""Cookieless usage counter: path folding, bot filter and the upserts against PostgreSQL.

The database tests are skipped when TEST_DATABASE_URL is unreachable (see tests/conftest.py).
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.api.app import app
from src.api.routers_stats import OTHER_PATH, fold_path, is_bot
from src.db.models import Base, SitePageView, SiteVisit
from src.db.session import get_db

BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
VISITOR = "0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize(
    ("path", "folded"),
    [
        ("/", "/"),
        ("", "/"),
        ("/tarama", "/tarama"),
        ("/tarama?x=1#y", "/tarama"),
        ("/hisse/THYAO", "/hisse/*"),
        ("/Hisse/THYAO/teknik", "/hisse/*"),
        ("/wp-admin/install.php", OTHER_PATH),
        ("/" + "a" * 400, OTHER_PATH),
    ],
)
def test_fold_path(path: str, folded: str) -> None:
    assert fold_path(path) == folded


@pytest.mark.parametrize(
    ("ua", "bot"),
    [(BROWSER, False), ("Googlebot/2.1", True), ("HeadlessChrome/120", True), ("rea-erisim-bekcisi", True), ("", True), (None, True)],
)
def test_is_bot(ua: str | None, bot: bool) -> None:
    assert is_bot(ua) is bot


@pytest.fixture
async def pg(pg_url):
    schema = f"t_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    admin = create_async_engine(pg_url)
    try:
        async with admin.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
    except Exception as e:
        await admin.dispose()
        pytest.skip(f"PostgreSQL test database unavailable: {type(e).__name__}")
    engine = create_async_engine(pg_url, connect_args={"server_settings": {"search_path": schema}})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_db():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, sessions
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await admin.dispose()


async def _hit(client: AsyncClient, ua: str = BROWSER, **body) -> int:
    payload = {"visitor": VISITOR, "kind": "pageview", "path": "/", "returning": False, **body}
    response = await client.post("/stats/hit", json=payload, headers={"user-agent": ua})
    return response.status_code


async def test_pageviews_and_pings_accumulate(pg) -> None:
    client, sessions = pg
    assert await _hit(client, path="/hisse/THYAO") == 204
    assert await _hit(client, path="/hisse/GARAN") == 204
    assert await _hit(client, path="/tarama") == 204
    # Pretend the first hit was 10 minutes ago, then ping three times.
    async with sessions() as db:
        await db.execute(update(SiteVisit).values(first_at=datetime.now().astimezone() - timedelta(minutes=10)))
        await db.commit()
    for _ in range(3):
        assert await _hit(client, kind="ping", path="/tarama") == 204

    async with sessions() as db:
        visit = (await db.execute(select(SiteVisit))).scalar_one()
        views = dict((await db.execute(select(SitePageView.path, SitePageView.views))).all())
    assert (visit.visitor, visit.pageviews, visit.active_minutes, visit.is_returning) == (VISITOR, 3, 3, False)
    assert views == {"/hisse/*": 2, "/tarama": 1}


async def test_pings_cannot_exceed_elapsed_minutes(pg) -> None:
    client, sessions = pg
    await _hit(client)
    for _ in range(5):
        await _hit(client, kind="ping")
    async with sessions() as db:
        visit = (await db.execute(select(SiteVisit))).scalar_one()
    assert visit.active_minutes == 1  # all within the first minute


async def test_bots_and_bad_ids_are_not_stored(pg) -> None:
    client, sessions = pg
    assert await _hit(client, ua="Googlebot/2.1") == 204
    assert await _hit(client, visitor="not-hex") == 422
    async with sessions() as db:
        assert (await db.execute(select(SiteVisit))).first() is None
        assert (await db.execute(select(SitePageView))).first() is None
