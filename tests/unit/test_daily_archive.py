"""Daily archive: days that could not be collected."""

from datetime import date

import pytest

from src.adapters.utils import MarketDataError
from src.services import archive


async def test_a_failed_archive_day_is_marked_and_not_filled_with_the_previous_day(pg_session, monkeypatch):
    from scripts.export_archive import fill_gaps

    monday, tuesday, wednesday, thursday = (date(2026, 12, day) for day in (14, 15, 16, 17))
    rows = [{"symbol": "THYAO", "close": 300.5}]
    state = {"down": False}

    async def screener(_):
        if state["down"]:
            raise RuntimeError("provider down")
        return rows

    monkeypatch.setitem(archive.DATASETS, "screener", screener)
    await archive.run_daily(pg_session, monday, ["screener"])
    state["down"] = True
    await archive.run_daily(pg_session, monday, ["screener"])  # a later failure keeps the day's copy
    outcome = await archive.run_daily(pg_session, tuesday, ["screener"])
    assert archive.failed_datasets(outcome) == ["screener"]
    days = await archive.load(pg_session, "screener")
    assert days == [(monday, rows), (tuesday, [])]
    assert [day for day, filled in fill_gaps(days, wednesday) if filled] == [monday]
    assert (await archive.summary(pg_session))[0]["days"] == 1

    # A retry on the same day clears the marker, even when the content did not change.
    state["down"] = False
    assert await archive.run_daily(pg_session, tuesday, ["screener"]) == {"screener": "unchanged"}
    assert await archive.load(pg_session, "screener") == [(monday, rows)]

    # After a lost day the next copy is stored in full.
    state["down"] = True
    await archive.run_daily(pg_session, wednesday, ["screener"])
    state["down"] = False
    assert await archive.run_daily(pg_session, thursday, ["screener"]) == {"screener": "stored"}


async def test_a_later_copy_equal_to_the_previous_day_replaces_the_earlier_one(pg_session):
    monday, tuesday = date(2026, 12, 14), date(2026, 12, 15)
    await archive.store(pg_session, "screener", monday, [{"close": 100}])
    await archive.store(pg_session, "screener", tuesday, [{"close": 90}])
    assert await archive.store(pg_session, "screener", tuesday, [{"close": 100}]) == "unchanged"
    assert await archive.load(pg_session, "screener") == [(monday, [{"close": 100}])]


async def test_a_filled_export_covers_unchanged_days_at_both_ends(pg_session):
    from scripts.export_archive import load_filled

    monday, tuesday, wednesday, thursday, friday = (date(2026, 12, day) for day in range(14, 19))
    holders = [{"ticker": "THYAO", "share_pct": 49}]
    await archive.store(pg_session, "shareholders", monday, holders)  # unchanged for the rest of the week
    await archive.store(pg_session, "screener", friday, [{"close": 100}])
    assert await load_filled(pg_session, "shareholders", wednesday, None) == [
        (day, holders) for day in (wednesday, thursday, friday)
    ]
    assert await load_filled(pg_session, "shareholders", None, tuesday) == [(monday, holders), (tuesday, holders)]


async def test_a_provider_error_payload_counts_as_a_failed_dataset(monkeypatch):
    from src.adapters import macro_markets

    async def failing():
        return {"instruments": [], "error": "TradingView yanıt vermedi", "error_status": 503}

    monkeypatch.setattr(macro_markets, "get_market_snapshot", failing)
    with pytest.raises(MarketDataError, match="yanıt vermedi"):
        await archive.DATASETS["macro_markets"](None)
