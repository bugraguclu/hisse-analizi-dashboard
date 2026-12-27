"""/events paging against PostgreSQL: the windowed "newest" page must equal grouping every row.

Skipped when TEST_DATABASE_URL is unreachable (see tests/conftest.py).
"""

import random
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from src.core.enums import EventCategory, Severity
from src.db import repository
from src.db.repository import (
    EventFilters,
    NormalizedEventRepository,
    build_event_count_query,
    build_event_page_query,
    newest_page_keys,
)
from tests.unit.kap_event_fixtures import add_company, add_event, kap_source, kap_url

START = datetime(2026, 9, 1, 9, 0, tzinfo=UTC)
TICKERS = ["AKBNK", "GARAN", "SISE", "THYAO"]


async def _seed(session, rng: random.Random) -> None:
    source = await kap_source(session)
    companies = [await add_company(session, ticker) for ticker in TICKERS]
    for index in range(60):
        # Few distinct timestamps: many ties, also at the window's edge.
        published = START + timedelta(minutes=rng.randrange(12))
        for company in rng.sample(companies, rng.choice([1, 1, 2, 4])):
            late = timedelta(minutes=rng.choice([0, 0, 0, 5]))  # rows of one disclosure may differ
            event = await add_event(session, source, company, url=kap_url(index), published_at=published + late)
            event.severity = rng.choice(list(Severity))
            event.category = rng.choice(list(EventCategory)[:3])
            if rng.random() < 0.15:
                event.event_url = None  # a row without a URL is its own disclosure
    await session.commit()


@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_windowed_newest_page_equals_the_full_grouping(pg_session, monkeypatch, seed):
    monkeypatch.setattr(repository, "WINDOW_MIN_ROWS", 3)  # force cut-off windows and growth
    monkeypatch.setattr(repository, "WINDOW_ROWS_PER_DISCLOSURE", 1)
    monkeypatch.setattr(repository, "WINDOW_GROWTH", 2)
    await _seed(pg_session, random.Random(seed))
    repo = NormalizedEventRepository(pg_session)

    for filters in (
        None,
        EventFilters(tickers=["GARAN", "THYAO"]),
        EventFilters(severities=[Severity.HIGH]),
        EventFilters(ticker="SISE", categories=[EventCategory.OTHER]),
        EventFilters(search="yok böyle bir şey"),
    ):
        for limit, offset in ((1, 0), (7, 0), (7, 7), (20, 30), (50, 0), (200, 0), (5, 500)):
            full = (await pg_session.execute(build_event_page_query(filters, limit=limit, offset=offset))).scalars().all()
            page = await repo.get_page(filters, limit=limit, offset=offset)
            assert [event.id for event in page] == list(full), (filters, limit, offset)


async def test_each_facet_ignores_its_own_filter(pg_session):
    await _seed(pg_session, random.Random(4))
    repo = NormalizedEventRepository(pg_session)

    async def count(**filters) -> int:
        return await repo.count(EventFilters(**filters))

    for categories, severities in (([], []), ([EventCategory.DIVIDEND], [Severity.HIGH]), ([], [Severity.WATCH])):
        shared = {"tickers": ["GARAN", "SISE"]}
        facets = await repo.facets(
            EventFilters(categories=categories, severities=severities, **shared), tickers=["THYAO", "garan"]
        )
        assert facets.total == await count(categories=categories, severities=severities, **shared)
        for category in EventCategory:
            assert facets.categories[category.name] == await count(categories=[category], severities=severities, **shared)
        for severity in Severity:
            assert facets.severities[severity.name] == await count(categories=categories, severities=[severity], **shared)
        assert facets.tickers == {
            ticker: await count(categories=categories, severities=severities, ticker=ticker) for ticker in ("THYAO", "GARAN")
        }


async def test_count_is_the_number_of_disclosures(pg_session):
    source = await kap_source(pg_session)
    a, b = await add_company(pg_session, "AKBNK"), await add_company(pg_session, "GARAN")
    await add_event(pg_session, source, a, url=kap_url(1), published_at=START)
    await add_event(pg_session, source, b, url=kap_url(1), published_at=START)
    await add_event(pg_session, source, a, url=kap_url(2), published_at=START)
    assert (await pg_session.execute(build_event_count_query())).scalar_one() == 2


def test_rows_sharing_the_cut_off_timestamp_are_not_trusted():
    window = [("a", START + timedelta(minutes=1)), ("b", START), ("c", START)]
    assert newest_page_keys(window, 1, complete=False) == ["a"]
    assert newest_page_keys(window, 2, complete=False) is None  # another row at START may be missing
    assert newest_page_keys(window, 2, complete=True) == ["a", "b", "c"]  # tie: the page query decides
    assert newest_page_keys(window, 9, complete=True) == ["a", "b", "c"]
    assert newest_page_keys([], 5, complete=True) == []


def test_page_query_can_be_restricted_to_keys():
    row_id = uuid.uuid4()
    sql = str(build_event_page_query(keys=[kap_url(1), str(row_id)]))
    assert "normalized_events.event_url IN" in sql
    assert "normalized_events.event_url IS NULL AND normalized_events.id IN" in sql


async def test_search_finds_a_ticker_typed_with_a_dotted_capital_i(pg_session):
    source = await kap_source(pg_session)
    company = await add_company(pg_session, "ISCTR")
    company.display_name = "Banka"
    event = await add_event(pg_session, source, company, url=kap_url(1), published_at=START)
    await pg_session.commit()
    for term in ("ISCTR", "isctr", "İSCTR", "ısctr"):
        page = await NormalizedEventRepository(pg_session).get_page(EventFilters(search=term), limit=5, offset=0)
        assert [row.id for row in page] == [event.id], term
