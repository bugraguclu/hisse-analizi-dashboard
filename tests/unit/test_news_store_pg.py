"""News store (articles / mentions / sources) and the daily archive against PostgreSQL."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select

from src.api import routers_news
from src.db.models import AnalystTarget, Company, DailyArchive, NewsArticle, NewsMention, NewsSource
from src.services import archive, news_service


def _company(ticker: str, name: str) -> Company:
    return Company(id=uuid.uuid4(), ticker=ticker, legal_name=name, display_name=name, is_active=True)


def _item(title: str, url: str, source: str = "CNBC-e", minutes_ago: int = 10) -> dict:
    return {
        "title": title,
        "url": url,
        "snippet": "",
        "source_name": source,
        "published_at": datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
    }


async def _count(session, model) -> int:
    return (await session.execute(select(func.count()).select_from(model))).scalar_one()


async def test_an_article_about_two_companies_is_stored_once_and_served_for_both(pg_session):
    thy, pegasus = _company("THYAO", "Türk Hava Yolları"), _company("PGSUS", "Pegasus")
    pg_session.add_all([thy, pegasus])
    await pg_session.flush()
    shared = _item("THY ve Pegasus kasım ayı yolcu sayılarını açıkladı", "https://news.google.com/rss/articles/SHARED")

    assert await news_service.store_items(pg_session, thy, [shared, _item("THY yeni hat açtı", "https://x/1")]) == 2
    assert await news_service.store_items(pg_session, pegasus, [shared]) == 1
    # A second poll adds nothing; the same headline under another URL is a copy.
    assert await news_service.store_items(pg_session, thy, [shared, _item("THY yeni hat açtı!", "https://x/2")]) == 0
    await pg_session.commit()

    assert await _count(pg_session, NewsArticle) == 2
    assert await _count(pg_session, NewsMention) == 3
    assert await _count(pg_session, NewsSource) == 1

    news = await news_service.get_news(pg_session, pegasus, hours=24)
    assert [n.title for n in news] == [shared["title"]]
    assert news[0].tickers == ["PGSUS", "THYAO"]
    assert news[0].source_name == "CNBC-e"

    latest, truncated = await news_service.get_latest(pg_session, hours=24)
    assert truncated is False
    assert {n.title for n in latest} == {shared["title"], "THY yeni hat açtı"}
    assert await news_service.get_news(pg_session, thy, hours=24, limit=1) != []


async def test_latest_news_reports_when_older_stories_are_left_out(pg_session, monkeypatch):
    thy = _company("THYAO", "Türk Hava Yolları")
    pg_session.add(thy)
    await pg_session.flush()
    titles = ["Kargo geliri arttı", "Yeni hat açıldı", "Pilot alımı başladı"]
    await news_service.store_items(
        pg_session, thy, [_item(t, f"https://x/{i}", minutes_ago=i + 1) for i, t in enumerate(titles)]
    )
    await pg_session.commit()

    stories, truncated = await news_service.get_latest(pg_session, hours=24, limit=3)
    assert ([s.title for s in stories], truncated) == (titles, False)
    stories, truncated = await news_service.get_latest(pg_session, hours=24, limit=2)
    assert ([s.title for s in stories], truncated) == (titles[:2], True)

    monkeypatch.setattr(news_service, "LATEST_MAX_ARTICLES", 2)  # fewer articles read than the window holds
    stories, truncated = await news_service.get_latest(pg_session, hours=24, limit=3)
    assert ([s.title for s in stories], truncated) == (titles[:2], True)

    body = await routers_news.get_latest_news(pg_session, hours=24, limit=3)
    assert (body["count"], body["truncated"]) == (2, True)


async def test_news_outside_the_window_is_not_served(pg_session):
    thy = _company("THYAO", "Türk Hava Yolları")
    pg_session.add(thy)
    await pg_session.flush()
    await news_service.store_items(pg_session, thy, [_item("Eski haber başlığı burada", "https://x/old", minutes_ago=60 * 72)])
    await pg_session.commit()

    assert await news_service.get_news(pg_session, thy, hours=48) == []
    assert len(await news_service.get_news(pg_session, thy, hours=168)) == 1


def test_pack_round_trips_and_shrinks_rows():
    rows = [
        {"symbol": f"S{i:03d}", "close": 12.3456789 + i, "pe": None if i % 7 == 0 else 8.5, "indices": ["XU100", "XU030"]}
        for i in range(600)
    ]
    payload, digest, raw_bytes = archive.pack(rows)

    restored = archive.unpack(payload)
    assert len(restored) == 600
    assert restored[1] == {"symbol": "S001", "close": 13.3457, "pe": 8.5, "indices": "XU100,XU030"}
    assert restored[0]["pe"] is None
    assert len(payload) < raw_bytes / 4
    assert archive.pack(rows)[1] == digest  # stable hash for identical content


def test_pack_handles_rows_with_different_keys():
    restored = archive.unpack(archive.pack([{"a": 1}, {"b": Decimal("2.50")}, {"a": 3, "c": date(2026, 12, 19)}])[0])
    assert restored == [
        {"a": 1, "b": None, "c": None},
        {"a": None, "b": 2.5, "c": None},
        {"a": 3, "b": None, "c": "2026-12-19"},
    ]


async def test_archive_skips_a_day_identical_to_the_previous_one(pg_session):
    monday, tuesday, wednesday = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)
    rows = [{"symbol": "THYAO", "close": 300.5}]

    assert await archive.store(pg_session, "screener", monday, rows) == "stored"
    assert await archive.store(pg_session, "screener", tuesday, rows) == "unchanged"
    assert await archive.store(pg_session, "screener", wednesday, [{"symbol": "THYAO", "close": 305}]) == "stored"
    assert await archive.store(pg_session, "screener", wednesday, [{"symbol": "THYAO", "close": 306}]) == "stored"
    assert await archive.store(pg_session, "screener", wednesday, []) == "empty"
    await pg_session.commit()

    assert await _count(pg_session, DailyArchive) == 2
    assert await archive.load(pg_session, "screener", start=tuesday) == [(wednesday, [{"symbol": "THYAO", "close": 306}])]
    summary = await archive.summary(pg_session)
    assert summary[0]["dataset"] == "screener" and summary[0]["days"] == 2


async def test_run_daily_archives_stored_tables_and_survives_a_failing_dataset(pg_session, monkeypatch):
    company = _company("THYAO", "Türk Hava Yolları")
    pg_session.add(company)
    await pg_session.flush()
    pg_session.add(AnalystTarget(company_id=company.id, source="isyatirim", target_mean=Decimal("412.5"), recommendation="AL"))
    await pg_session.commit()

    async def broken(_):
        raise RuntimeError("provider down")

    monkeypatch.setitem(archive.DATASETS, "screener", broken)
    outcome = await archive.run_daily(pg_session, date(2026, 12, 18), ["screener", "analyst_targets", "shareholders"])

    assert outcome == {"screener": "error: RuntimeError", "analyst_targets": "stored", "shareholders": "empty"}
    [(_, rows)] = await archive.load(pg_session, "analyst_targets")
    assert rows == [{"ticker": "THYAO", "source": "isyatirim", "target_mean": 412.5, "recommendation": "AL"}]
