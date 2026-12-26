"""Backfill script: a KAP failure is waited out and the day retried (no network, no DB)."""

from datetime import date

from scripts import backfill_kap_summaries as backfill
from src.adapters.kap import KapUnavailableError
from src.core.config import settings


async def test_a_refused_day_is_retried_after_the_cooldown(monkeypatch):
    outcomes = [KapUnavailableError("WAF"), [{"disclosureIndex": 1}]]
    waits: list[float] = []

    async def fetch(since, until):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(backfill.kap, "fetch_disclosure_list", fetch)
    monkeypatch.setattr(backfill.asyncio, "sleep", sleep)

    assert await backfill._fetch_day(date(2026, 9, 22)) == [{"disclosureIndex": 1}]
    assert waits == [settings.fundamentals_kap_block_seconds + 5]
