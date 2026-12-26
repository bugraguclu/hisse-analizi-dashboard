"""Unit tests for the last-good-copy snapshot store (``src.services.snapshots``).

``json_safe`` is pure (no DB). ``get_or_fetch``/``put``/``purge_expired`` are exercised
against real PostgreSQL (``pg_session``) with a monkeypatched ``fetch`` callable per
docs/data-platform.md §4.1 — hit / miss / stale / error-payload-not-stored.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import asyncpg
import pytest

from src.adapters.utils import MarketDataError
from src.core.time import utcnow
from src.db.repositories.platform import SnapshotRepository
from src.services import snapshots

# ---------------------------------------------------------------------------
# json_safe (pure)
# ---------------------------------------------------------------------------


def test_json_safe_converts_dates_decimal_and_nan():
    value = {
        "d": date(2026, 9, 22),
        "dt": datetime(2026, 9, 22, 18, 30),
        "dec": Decimal("133.10"),
        "nan": float("nan"),
        "inf": float("inf"),
        "neg_inf": float("-inf"),
        "nested_list": [Decimal("1.5"), {"x": float("nan")}],
        "ok_int": 42,
        "ok_none": None,
        "ok_str": "hello",
    }

    result = snapshots.json_safe(value)

    assert result["d"] == "2026-09-22"
    assert result["dt"] == "2026-09-22T18:30:00"
    assert result["dec"] == 133.10
    assert result["nan"] is None
    assert result["inf"] is None
    assert result["neg_inf"] is None
    assert result["nested_list"] == [1.5, {"x": None}]
    assert result["ok_int"] == 42
    assert result["ok_none"] is None
    assert result["ok_str"] == "hello"


def test_json_safe_recurses_into_tuples_and_sets():
    assert snapshots.json_safe((Decimal("2"), Decimal("3"))) == [2.0, 3.0]
    assert snapshots.json_safe({1, 2}) in ([1, 2], [2, 1])  # set order is not guaranteed


def test_json_safe_dict_keys_become_strings():
    assert snapshots.json_safe({1: "a", 2: "b"}) == {"1": "a", "2": "b"}


# ---------------------------------------------------------------------------
# get_or_fetch: store-first read-through (pg_session)
# ---------------------------------------------------------------------------


async def test_get_or_fetch_live_miss_then_store_hit(pg_session):
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        return {"value": 42}

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "test:key1", fetch, kind="test", source="unittest", max_age=timedelta(hours=1)
    )
    assert payload == {"value": 42}
    assert meta.served_from == "live"
    assert meta.stale is False
    assert calls == 1

    payload2, meta2 = await snapshots.get_or_fetch(
        pg_session, "test:key1", fetch, kind="test", source="unittest", max_age=timedelta(hours=1)
    )
    assert payload2 == {"value": 42}
    assert meta2.served_from == "store"
    assert calls == 1  # fetch not called again: the store copy is fresh enough


async def test_a_write_is_visible_to_a_session_that_read_the_old_copy(pg_session):
    await snapshots.put(pg_session, "test:reread", {"value": "old"}, kind="test", source="unittest")
    held = await snapshots.get(pg_session, "test:reread")
    assert held is not None and held.payload == {"value": "old"}
    row = await snapshots.put(pg_session, "test:reread", {"value": "new"}, kind="test", source="unittest")
    assert row.payload == {"value": "new"}
    assert (await snapshots.get(pg_session, "test:reread")).payload == {"value": "new"}


async def test_get_or_fetch_refetches_live_once_the_store_copy_is_too_old(pg_session):
    await snapshots.put(pg_session, "test:key2", {"value": "old"}, kind="test", source="unittest")

    async def fetch():
        return {"value": "fresh"}

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "test:key2", fetch, kind="test", source="unittest", max_age=timedelta(seconds=0)
    )
    assert payload == {"value": "fresh"}
    assert meta.served_from == "live"


async def test_get_or_fetch_falls_back_to_stale_on_market_data_error(pg_session):
    await snapshots.put(pg_session, "test:key3", {"value": "cached"}, kind="test", source="unittest")

    async def failing_fetch():
        raise MarketDataError("Sağlayıcı kapalı", status_code=503)

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "test:key3", failing_fetch, kind="test", source="unittest", max_age=timedelta(seconds=0)
    )
    assert payload == {"value": "cached"}
    assert meta.served_from == "stale"
    assert meta.stale is True
    assert meta.notes and "kayıtlı veri" in meta.notes[0]


async def test_get_or_fetch_raises_when_store_empty_and_fetch_fails(pg_session):
    async def failing_fetch():
        raise MarketDataError("Sağlayıcı kapalı", status_code=503)

    with pytest.raises(MarketDataError):
        await snapshots.get_or_fetch(
            pg_session, "test:missing", failing_fetch, kind="test", source="unittest", max_age=timedelta(hours=1)
        )


async def test_get_or_fetch_never_stores_an_error_payload(pg_session):
    async def error_fetch():
        return {"error": "geçici sorun", "error_status": 503}

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "test:key4", error_fetch, kind="test", source="unittest", max_age=timedelta(hours=1)
    )
    assert payload == {"error": "geçici sorun", "error_status": 503}
    assert meta.served_from == "live"  # existing error contract preserved, nothing stored

    calls = 0

    async def good_fetch():
        nonlocal calls
        calls += 1
        return {"value": "now ok"}

    payload2, meta2 = await snapshots.get_or_fetch(
        pg_session, "test:key4", good_fetch, kind="test", source="unittest", max_age=timedelta(hours=1)
    )
    assert payload2 == {"value": "now ok"}
    assert meta2.served_from == "live"
    assert calls == 1  # confirms the earlier error payload was never persisted as a "store" copy


async def test_get_or_fetch_error_payload_falls_back_to_stale_when_a_copy_exists(pg_session):
    await snapshots.put(pg_session, "test:key5", {"value": "cached"}, kind="test", source="unittest")

    async def error_fetch():
        return {"error": "geçici sorun", "error_status": 502}

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "test:key5", error_fetch, kind="test", source="unittest", max_age=timedelta(seconds=0)
    )
    assert payload == {"value": "cached"}
    assert meta.served_from == "stale"
    assert meta.stale is True


async def test_get_or_fetch_none_payload_is_treated_as_failure(pg_session):
    await snapshots.put(pg_session, "test:key6", {"value": "cached"}, kind="test", source="unittest")

    async def none_fetch():
        return None

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "test:key6", none_fetch, kind="test", source="unittest", max_age=timedelta(seconds=0)
    )
    assert payload == {"value": "cached"}
    assert meta.served_from == "stale"


# ---------------------------------------------------------------------------
# put / get / purge_expired
# ---------------------------------------------------------------------------


async def test_put_rejects_failure_payloads(pg_session):
    with pytest.raises(ValueError):
        await snapshots.put(pg_session, "test:bad", {"error": "x", "error_status": 500}, kind="test", source="unittest")
    with pytest.raises(ValueError):
        await snapshots.put(pg_session, "test:bad2", None, kind="test", source="unittest")  # type: ignore[arg-type]


async def test_put_then_get_round_trip(pg_session):
    row = await snapshots.put(pg_session, "test:key7", {"a": 1}, kind="ta_bundle", source="unittest", ttl=timedelta(days=1))
    assert row.key == "test:key7"
    assert row.kind == "ta_bundle"
    assert row.expires_at is not None

    fetched = await snapshots.get(pg_session, "test:key7")
    assert fetched is not None
    assert fetched.payload == {"a": 1}


async def test_purge_expired_removes_only_rows_past_the_grace_window(pg_session):
    await snapshots.put(pg_session, "test:exp1", {"v": 1}, kind="test", source="unittest", ttl=timedelta(days=-20))
    await snapshots.put(pg_session, "test:exp2", {"v": 2}, kind="test", source="unittest", ttl=timedelta(days=1))
    await snapshots.put(pg_session, "test:exp3", {"v": 3}, kind="test", source="unittest")  # never expires

    deleted = await snapshots.purge_expired(pg_session, grace=timedelta(days=1))

    assert deleted == 1
    assert await snapshots.get(pg_session, "test:exp1") is None
    assert await snapshots.get(pg_session, "test:exp2") is not None
    assert await snapshots.get(pg_session, "test:exp3") is not None


async def test_purge_expired_preserves_fundamentals_manifests_and_supports_now_grace_days(pg_session):
    await snapshots.put(
        pg_session,
        "fundamentals.statements:THYAO",
        {"periods": ["2026/06"]},
        kind="fundamentals.refresh",
        source="kap",
        ttl=timedelta(days=-30),
    )
    await snapshots.put(
        pg_session,
        "custom:refresh-kind",
        {"ok": True},
        kind="fundamentals.refresh",
        source="kap",
        ttl=timedelta(days=-30),
    )
    await snapshots.put(pg_session, "test:transient1", {"v": 1}, kind="test", source="unittest", ttl=timedelta(days=-30))
    await snapshots.put(pg_session, "test:transient2", {"v": 2}, kind="test", source="unittest", ttl=timedelta(days=-30))
    await snapshots.put(pg_session, "test:never", {"v": 3}, kind="test", source="unittest", ttl=None)

    repo = SnapshotRepository(pg_session)
    deleted_batch1 = await repo.purge_expired(now=utcnow(), grace_days=14, batch_size=1)
    assert deleted_batch1 == 1
    deleted_batch2 = await repo.purge_expired(now=utcnow(), grace_days=14, batch_size=5)
    assert deleted_batch2 == 1
    await pg_session.commit()

    assert await snapshots.get(pg_session, "fundamentals.statements:THYAO") is not None
    assert await snapshots.get(pg_session, "custom:refresh-kind") is not None
    assert await snapshots.get(pg_session, "test:never") is not None
    assert await snapshots.get(pg_session, "test:transient1") is None
    assert await snapshots.get(pg_session, "test:transient2") is None


# ---------------------------------------------------------------------------
# Inner stale meta is never re-stamped as fresh; invalid stored copies are not served
# ---------------------------------------------------------------------------


def _inner_stale_payload(fetched_at: datetime) -> dict:
    return {
        "value": 1,
        "meta": {
            "source": "tradingview",
            "served_from": "stale",
            "stale": True,
            "fetched_at": fetched_at.isoformat(),
            "notes": ["Sağlayıcıya ulaşılamadı; son kayıtlı veri"],
        },
    }


async def test_get_or_fetch_does_not_store_a_payload_whose_inner_meta_is_stale(pg_session):
    old = utcnow() - timedelta(hours=6)

    async def fetch():
        return _inner_stale_payload(old)

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "t:inner-stale", fetch, kind="t", source="tv", max_age=timedelta(minutes=5)
    )
    assert payload == {"value": 1}
    assert meta.stale is True and meta.served_from == "stale"
    assert await SnapshotRepository(pg_session).get("t:inner-stale") is None


async def test_read_through_never_relabels_inner_stale_payload_as_fresh_store(pg_session):
    old = utcnow() - timedelta(hours=6)
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        return _inner_stale_payload(old)

    first = await snapshots.read_through(
        "t:rt-inner-stale", fetch, kind="t", source="tv", max_age=timedelta(minutes=5), session=pg_session
    )
    assert first["meta"]["stale"] is True
    second = await snapshots.read_through(
        "t:rt-inner-stale", fetch, kind="t", source="tv", max_age=timedelta(minutes=5), session=pg_session
    )
    # Nothing was stored, so the second request does not get a "fresh store" label.
    assert second["meta"]["served_from"] != "store"
    assert second["meta"]["stale"] is True
    assert calls == 2


async def test_inner_store_copy_keeps_its_real_fetched_at(pg_session):
    inner_fetched = utcnow() - timedelta(minutes=3)

    async def fetch():
        return {"value": 2, "meta": {"served_from": "store", "stale": False, "fetched_at": inner_fetched.isoformat()}}

    await snapshots.get_or_fetch(pg_session, "t:inner-store", fetch, kind="t", source="tv", max_age=timedelta(minutes=5))
    row = await SnapshotRepository(pg_session).get("t:inner-store")
    assert row is not None
    assert abs((snapshots._aware_utc(row.fetched_at) - inner_fetched).total_seconds()) < 1


async def test_invalid_stored_copy_is_neither_served_fresh_nor_as_stale_fallback(pg_session):
    await snapshots.put(pg_session, "t:invalid", {"results": []}, kind="t", source="tv")

    def is_valid(p):
        return bool(p.get("results"))

    async def fetch_ok():
        return {"results": [1, 2]}

    payload, meta = await snapshots.get_or_fetch(
        pg_session, "t:invalid", fetch_ok, kind="t", source="tv", max_age=timedelta(hours=1), is_valid=is_valid
    )
    assert payload == {"results": [1, 2]} and meta.served_from == "live"

    await snapshots.put(pg_session, "t:invalid-rt", {"results": []}, kind="t", source="tv")

    async def fetch_down():
        raise MarketDataError("down", status_code=503)

    with pytest.raises(MarketDataError):
        await snapshots.read_through(
            "t:invalid-rt",
            fetch_down,
            kind="t",
            source="tv",
            max_age=timedelta(hours=1),
            session=pg_session,
            is_valid=is_valid,
        )


async def test_adhoc_search_and_filter_snapshots_are_purged_without_grace(pg_session):
    repo = SnapshotRepository(pg_session)
    now = utcnow()
    expired = now - timedelta(minutes=5)
    await repo.upsert("market.search:abc", kind="market.search", payload={"results": []}, source="tv",
                      fetched_at=expired, expires_at=expired)
    await repo.upsert("market.screener:f1", kind="market.screener.filtered", payload={"results": []}, source="tv",
                      fetched_at=expired, expires_at=expired)
    await repo.upsert("macro.calendar:x", kind="macro.calendar", payload={"calendar": []}, source="tv",
                      fetched_at=expired, expires_at=expired)
    await repo.upsert("market.screener:default", kind="market.screener", payload={"results": [1]}, source="tv",
                      fetched_at=expired, expires_at=expired)
    await pg_session.commit()

    deleted = await repo.purge_expired(now=now, grace_days=14)
    await pg_session.commit()
    assert deleted == 3
    assert await repo.get("market.screener:default") is not None  # regular kinds keep the grace window


@pytest.mark.parametrize("error", [asyncpg.TooManyConnectionsError("too many clients"), asyncpg.CannotConnectNowError("starting up")])
async def test_live_data_is_served_when_postgres_refuses_the_connection(error):
    def refusing_factory():
        raise error

    async def fetch():
        return {"value": 1}

    payload = await snapshots.read_through(
        "test:refused", fetch, kind="test", source="unittest", max_age=timedelta(hours=1), session_factory=refusing_factory
    )
    assert payload["value"] == 1 and payload["meta"]["served_from"] == "live"
