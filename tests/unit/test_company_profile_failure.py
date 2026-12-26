"""KAP company profile: a failed request is not cached as "no profile" (no network)."""

import asyncio
from types import SimpleNamespace

import pytest
from borsapy._providers import kap as borsapy_kap

from src.adapters import fundamentals_snapshot as snapshot
from src.adapters.utils import MarketDataError, adapter_cache
from src.api import routers_fundamentals


class _Provider:
    def __init__(self):
        self.answers = [{}, {"sector": "ULAŞTIRMA", "market": "YILDIZ PAZAR"}]
        self.calls = 0

    def get_company_details(self, ticker):
        self.calls += 1
        return self.answers.pop(0)


@pytest.fixture
def provider(monkeypatch):
    adapter_cache.clear()
    fake = _Provider()
    monkeypatch.setattr(borsapy_kap, "get_kap_provider", lambda: fake)
    yield fake
    adapter_cache.clear()


async def test_failed_profile_is_not_cached(provider):
    with pytest.raises(MarketDataError):
        await snapshot._get_company_profile("THYAO")

    assert (await snapshot._get_company_profile("THYAO"))["market"] == "YILDIZ PAZAR"
    assert (await snapshot._get_company_profile("THYAO"))["market"] == "YILDIZ PAZAR"
    assert provider.calls == 2  # the good answer is cached


async def test_failed_profile_is_retried_after_a_short_pause(provider):
    assert await snapshot._profile_or_empty("THYAO") == {}
    assert await snapshot._profile_or_empty("THYAO") == {}
    assert provider.calls == 1  # no request per page view while KAP is down

    adapter_cache.invalidate("fund_profile_failed:THYAO")
    assert (await snapshot._profile_or_empty("THYAO"))["sector"] == "ULAŞTIRMA"


async def test_unresponsive_store_does_not_hold_back_the_live_answer(monkeypatch):
    rolled_back = []

    async def rollback():
        rolled_back.append(True)

    async def hang(self, key):
        await asyncio.sleep(30)

    monkeypatch.setattr(routers_fundamentals.SnapshotRepository, "get", hang)
    monkeypatch.setattr(routers_fundamentals.snapshots, "_STORE_TIMEOUT_SECONDS", 0.01)
    payload = {"ticker": "THYAO", "info": {"last_price": 300.0}}

    filled = await asyncio.wait_for(
        routers_fundamentals._with_stored_profile(SimpleNamespace(rollback=rollback), "THYAO", payload), timeout=5
    )
    assert filled["info"] == {"last_price": 300.0}
    assert rolled_back
