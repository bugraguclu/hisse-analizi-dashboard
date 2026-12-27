"""Behaviour when the database is the bottleneck: connections are not hoarded, overload is a quick 503."""

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from src.adapters.utils import MarketDataError
from src.api.app import DATABASE_BUSY_DETAIL, app, database_busy_handler
from src.db.session import get_db
from src.services import macro_service, reference_service, snapshots
from tests.unit.kap_event_fixtures import add_company


class _Canceled(Exception):
    sqlstate = "57014"


class _Broken(Exception):
    sqlstate = "42P01"


@pytest.mark.parametrize("error", [PoolTimeoutError("QueuePool limit"), DBAPIError("SELECT 1", {}, _Canceled())])
def test_overload_answers_503_with_retry_after(error):
    app = FastAPI()
    app.add_exception_handler(PoolTimeoutError, database_busy_handler)
    app.add_exception_handler(DBAPIError, database_busy_handler)

    @app.get("/x")
    async def endpoint():
        raise error

    response = TestClient(app).get("/x")
    assert response.status_code == 503
    assert response.json() == {"detail": DATABASE_BUSY_DETAIL, "code": "database_busy"}
    assert response.headers["retry-after"] == "5"


def test_other_database_errors_stay_errors():
    app = FastAPI()
    app.add_exception_handler(DBAPIError, database_busy_handler)

    @app.get("/x")
    async def endpoint():
        raise DBAPIError("SELECT 1", {}, _Broken())

    assert TestClient(app, raise_server_exceptions=False).get("/x").status_code == 500


async def test_statement_timeout_has_the_expected_sqlstate(pg_session):
    await pg_session.execute(text("SET LOCAL statement_timeout = 20"))
    with pytest.raises(DBAPIError) as error:
        await pg_session.execute(text("SELECT pg_sleep(1)"))
    assert error.value.orig.sqlstate == "57014"


async def _connections_in_use_during(pg_session, monkeypatch, module, provider: str, call) -> int:
    """Pooled connections checked out by ``pg_session`` while ``provider`` is being awaited."""
    pool = pg_session.bind.pool
    seen: list[int] = []

    async def slow_provider(*_args, **_kwargs):
        await asyncio.sleep(0)
        seen.append(pool.checkedout())
        raise MarketDataError("yok", status_code=503)

    monkeypatch.setattr(module, provider, slow_provider)
    try:
        await call()
    except MarketDataError:
        pass
    assert seen, "the provider was not called"
    return max(seen)


@pytest.mark.parametrize(
    ("read", "provider"),
    [
        (reference_service.get_dividends, "fetch_sermaye"),
        (reference_service.get_recommendations, "fetch_sermaye"),
        (reference_service.get_holders, "fetch_holders"),
        (reference_service.get_price_targets, "fetch_price_targets"),
        (reference_service.get_earnings_dates, "resolve_member_oid"),
    ],
)
async def test_reference_reads_release_the_connection_while_a_provider_answers(pg_session, monkeypatch, read, provider):
    await add_company(pg_session, "THYAO")
    await pg_session.commit()
    in_use = await _connections_in_use_during(
        pg_session, monkeypatch, reference_service, provider, lambda: read(pg_session, "THYAO")
    )
    assert in_use == 0


@pytest.mark.parametrize(
    ("read", "provider"),
    [
        (macro_service.get_tcmb_store_first, "get_tcmb_rates"),
        (macro_service.get_policy_rate_store_first, "get_policy_rate"),
        (macro_service.get_inflation_store_first, "get_inflation"),
        (macro_service.get_fx_store_first, "get_fx_rates"),
    ],
)
async def test_macro_reads_release_the_connection_while_a_provider_answers(pg_session, monkeypatch, read, provider):
    in_use = await _connections_in_use_during(
        pg_session, monkeypatch, macro_service.macro_adapter, provider, lambda: read(pg_session)
    )
    assert in_use == 0


async def test_a_dead_connection_does_not_stop_the_live_macro_answer():
    class DownSession:
        new = dirty = deleted = ()

        def in_transaction(self):
            return True

        async def commit(self):
            raise ConnectionRefusedError("connection refused")

        rollback = commit

    await snapshots._release_read_tx(DownSession())  # must not raise


async def test_a_nul_in_a_parameter_is_the_clients_error(pg_session):
    app.dependency_overrides[get_db] = lambda: pg_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for path in ("/events?search=ab%00", "/events?source_code=kap%00", "/data/quality?check=a%00"):
                response = await client.get(path)
                assert (response.status_code, response.json()) == (400, {"detail": "Geçersiz istek."}), path
                await pg_session.rollback()
    finally:
        app.dependency_overrides.pop(get_db, None)
