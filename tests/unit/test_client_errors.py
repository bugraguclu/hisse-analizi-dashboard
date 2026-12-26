"""Browser error reports: redaction, what is stored, and the limits that keep the table small.

The database tests are skipped when TEST_DATABASE_URL is unreachable (see tests/conftest.py).
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from scripts import client_error_report
from src.adapters.price import ISTANBUL_TZ
from src.api.app import app
from src.api.routers_client_errors import MAX_BODY_BYTES, browser_family, clean_frame, redact_message
from src.core.config import settings
from src.db.models import ClientError
from src.db.repositories.retention import RetentionRepository
from src.db.session import get_db

CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
FRAME = "/_next/static/chunks/0a~b_c.1.js:1:234"


# The same pairs are checked against the browser's redactMessage in dashboard/src/lib/client-errors.test.ts.
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("TypeError: Cannot read properties of undefined (reading 'price')",) * 2,
        ("Failed to execute 'insertBefore' on 'Node'",) * 2,
        ("Can't find variable: foo",) * 2,
        ("Unexpected token 'm', \"my note\" is not valid JSON", "Unexpected token 'm', \"…\" is not valid JSON"),
        ("bad value 'sold all my shares'", "bad value '…'"),
        (
            "Minified React error #418; visit https://react.dev/errors/418?args[]=text for",
            "Minified React error #418; visit <url> for",
        ),
        ("GET /api/events?q=thyao failed", "GET /api/events failed"),
        ("no user ali.veli@example.com here", "no user <email> here"),
        ("Bearer abc.def refused, token=xyz", "Bearer <token> refused, token=<token>"),
        ("key 4eef0646-8800-4551-bc2c-4730aafe1503", "key <token>"),
        ("call +90 532 123 45 67 now", "call <n> now"),
        ("first line\nsecond line", "first line"),
        ("a\x00b\x1b[31mc \ud800", "a b [31mc ?"),
    ],
)
def test_redact_message(raw: str, expected: str) -> None:
    assert redact_message(raw) == expected
    assert redact_message(expected) == expected


def test_redacted_message_is_bounded() -> None:
    assert len(redact_message("ab " * 5000)) <= 300


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        (FRAME, FRAME),
        ("inline:3:7", "inline:3:7"),
        ("digest:2338210442", "digest:2338210442"),
        ("/hisse/THYAO?q=1:1:2", ""),
        ("https://evil.example/a.js:1:2", ""),
        (FRAME + "\n", ""),
        ("/_next/" + "a" * 300 + ":1:2", ""),
    ],
)
def test_clean_frame(raw: str, stored: str) -> None:
    assert clean_frame(raw) == stored


@pytest.mark.parametrize(
    ("ua", "family"),
    [
        (CHROME, "Chrome"),
        (CHROME + " Edg/131.0", "Edge"),
        (CHROME + " OPR/115.0", "Opera"),
        ("Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1", "Safari"),
        ("Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 CriOS/131.0 Mobile/15E148 Safari/604.1", "Chrome"),
        ("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0", "Firefox"),
        ("something else", "diger"),
    ],
)
def test_browser_family(ua: str, family: str) -> None:
    assert browser_family(ua) == family


@pytest.fixture
async def pg(pg_factory, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_client_errors", "1000/minute")

    async def override_db():
        async with pg_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, pg_factory
    finally:
        app.dependency_overrides.pop(get_db, None)


async def _report(client: AsyncClient, ua: str = CHROME, **body) -> int:
    payload = {"kind": "error", "message": "x is null", "frame": FRAME, "path": "/", "version": "1.1.0", **body}
    response = await client.post("/client-errors", json=payload, headers={"user-agent": ua})
    return response.status_code


async def _rows(sessions) -> list[ClientError]:
    async with sessions() as db:
        return list((await db.scalars(select(ClientError).order_by(ClientError.first_seen))).all())


async def test_repeats_share_one_row(pg) -> None:
    client, sessions = pg
    assert await _report(client, path="/hisse/THYAO?q=secret") == 204
    first = (await _rows(sessions))[0]
    assert (first.count, first.kind, first.route, first.browser) == (1, "error", "/hisse/*", "Chrome")
    assert (first.message, first.frame, first.app_version) == ("x is null", FRAME, "1.1.0")

    assert await _report(client, ua="Gecko Firefox/133.0", kind="boundary", path="/tarama") == 204
    (row,) = await _rows(sessions)
    assert (row.count, row.kind, row.route, row.browser) == (2, "boundary", "/tarama", "Firefox")
    assert row.first_seen == first.first_seen and row.last_seen > first.last_seen


async def test_message_frame_and_version_tell_errors_apart(pg) -> None:
    client, sessions = pg
    await _report(client)
    await _report(client, message="y is null")
    await _report(client, frame="/_next/static/chunks/new.js:1:234")
    await _report(client, version="1.2.0")
    assert len(await _rows(sessions)) == 4


async def test_simultaneous_first_reports_make_one_row(pg) -> None:
    client, sessions = pg
    assert await asyncio.gather(*(_report(client) for _ in range(5))) == [204] * 5
    (row,) = await _rows(sessions)
    assert row.count == 5


async def test_daily_cap_drops_new_errors_but_counts_known_ones(pg, monkeypatch) -> None:
    client, sessions = pg
    monkeypatch.setattr(settings, "client_error_max_new_per_day", 2)
    async with sessions() as db:  # an error first seen yesterday does not use up today's room
        old = datetime.now(ISTANBUL_TZ) - timedelta(days=1)
        db.add(
            ClientError(
                fingerprint="0" * 32, kind="error", message="old", frame="", route="/", browser="Chrome",
                app_version="1", count=1, first_seen=old, last_seen=old,
            )
        )
        await db.commit()
    results = await asyncio.gather(*(_report(client, message=f"error {name}") for name in "abcdef"))
    assert results == [204] * 6
    rows = await _rows(sessions)
    assert len(rows) == 3
    assert await _report(client, message=rows[1].message) == 204
    assert sorted(row.count for row in await _rows(sessions)) == [1, 1, 2]


async def test_refused_and_ignored_requests_store_nothing(pg) -> None:
    client, sessions = pg
    assert await _report(client, ua="Googlebot/2.1") == 204
    assert await _report(client, kind="other") == 422
    assert await _report(client, version="1 2") == 422
    assert await _report(client, message="") == 422
    assert await _report(client, message="\x00\n") == 204
    assert await _report(client, frame="a" * (MAX_BODY_BYTES + 1)) == 413
    raw = json.dumps({"kind": "error", "message": "x", "version": "1"})
    for content_type, status in (("text/plain", 415), ("application/json", 422)):
        body = raw if status == 415 else "{nope"
        response = await client.post("/client-errors", content=body, headers={"user-agent": CHROME, "content-type": content_type})
        assert response.status_code == status
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(ClientError)) == 0


async def test_rate_limit(pg, monkeypatch) -> None:
    client, sessions = pg
    monkeypatch.setattr(settings, "rate_limit_client_errors", "3/minute;60/day")
    assert [await _report(client) for _ in range(5)] == [204, 204, 204, 429, 429]
    assert (await _rows(sessions))[0].count == 3


async def test_purge_and_report(pg, monkeypatch, capsys) -> None:
    client, sessions = pg
    await _report(client, path="/hisse/THYAO")
    now = datetime.now(ISTANBUL_TZ)
    async with sessions() as db:
        db.add(
            ClientError(
                fingerprint="0" * 32, kind="error", message="forgotten", frame="", route="/", browser="Chrome",
                app_version="1", count=1, first_seen=now - timedelta(days=60), last_seen=now - timedelta(days=31),
            )
        )
        await db.commit()
        assert await RetentionRepository(db).purge_client_errors(before=now - timedelta(days=30)) == 1
        await db.commit()

    monkeypatch.setattr(client_error_report, "async_session_factory", sessions)
    await client_error_report.report(days=7, limit=30)
    printed = capsys.readouterr().out
    assert "1 farklı tarayıcı hatası" in printed
    for part in ("x is null", FRAME, "/hisse/*", "Chrome", "1.1.0"):
        assert part in printed
    assert "forgotten" not in printed
