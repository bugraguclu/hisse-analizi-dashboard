"""Device API, alert evaluation and push delivery against a real PostgreSQL schema.

Skipped when TEST_DATABASE_URL is unreachable (see tests/conftest.py).
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.adapters.price import ISTANBUL_TZ
from src.api import routers_me
from src.api.app import app
from src.core.config import settings
from src.core.device import device_key_hash
from src.core.enums import Severity
from src.core.mutations import IDEMPOTENCY_KEY_HEADER, IDEMPOTENT_REPLAY_HEADER
from src.db.models import AlertDelivery, AlertRule, Base, Company, Device, PriceBar, PushSubscription, Quote, StockNote
from src.db.session import get_db
from src.services import alert_service
from src.services.alert_service import KapEvent, enqueue_kap_alerts, evaluate_quote_rules
from src.services.push_service import PushService, SendResult

KEY = "k" * 43
OTHER_KEY = "o" * 43
ENDPOINT = "https://fcm.googleapis.com/fcm/send/test-endpoint"
SUB = {"endpoint": ENDPOINT, "keys": {"p256dh": "B" * 87, "auth": "a" * 22}, "locale": "tr"}
# A Tuesday inside the session (Istanbul).
SESSION_NOW = datetime(2026, 11, 24, 14, 30, tzinfo=ISTANBUL_TZ)


@pytest.fixture
async def pg(pg_url, monkeypatch):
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

    monkeypatch.setattr(settings, "vapid_public_key", "BPUBLIC")
    monkeypatch.setattr(settings, "vapid_private_key", "PRIVATE")
    monkeypatch.setattr(alert_service, "_ranges", {})  # process memory of the evaluator
    app.dependency_overrides[get_db] = override_db
    async with sessions() as db:
        db.add_all(
            [
                Company(ticker="THYAO", legal_name="Türk Hava Yolları A.O.", display_name="Türk Hava Yolları"),
                Company(ticker="GARAN", legal_name="Garanti BBVA", display_name="Garanti BBVA"),
                Company(ticker="OLDCO", legal_name="Old", display_name="Old", is_active=False),
            ]
        )
        await db.commit()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield SimpleNamespace(client=client, sessions=sessions)
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await admin.dispose()


def headers(key: str = KEY, idem: str | None = None) -> dict[str, str]:
    out = {"X-Device-Key": key}
    if idem:
        out[IDEMPOTENCY_KEY_HEADER] = idem
    return out


async def count(sessions, model, *where) -> int:
    async with sessions() as db:
        return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


# --- API -------------------------------------------------------------------------------

async def test_push_config_reports_disabled_without_keys(pg, monkeypatch):
    assert (await pg.client.get("/push/config")).json() == {"enabled": True, "vapid_public_key": "BPUBLIC", "price_delay_minutes": 15}
    monkeypatch.setattr(settings, "vapid_private_key", "")
    assert (await pg.client.get("/push/config")).json()["enabled"] is False
    response = await pg.client.put("/me/push/subscription", json=SUB, headers=headers())
    assert response.status_code == 503


async def test_device_key_is_required_and_reads_do_not_create_devices(pg):
    assert (await pg.client.get("/me/alerts")).status_code == 401
    assert (await pg.client.get("/me/alerts", headers={"X-Device-Key": "bad"})).status_code == 401
    assert (await pg.client.get("/me/alerts", headers=headers())).json() == []
    assert await count(pg.sessions, Device) == 0


async def test_subscription_register_rejects_foreign_endpoints_and_moves_between_devices(pg):
    bad = {**SUB, "endpoint": "https://169.254.169.254/latest/meta-data"}
    assert (await pg.client.put("/me/push/subscription", json=bad, headers=headers())).status_code == 422
    for endpoint in (
        "https://127.0.0.1\\.fcm.googleapis.com/x",  # the HTTP client would connect to 127.0.0.1
        "https://fcm.googleapis.com:abc/x",
        "https://fcm.googleapis.com:99999/x",
        "https://fcm.googleapis.com/\x00",
    ):
        response = await pg.client.put("/me/push/subscription", json={**SUB, "endpoint": endpoint}, headers=headers())
        assert response.status_code == 422, endpoint
    assert await count(pg.sessions, PushSubscription) == 0
    first = await pg.client.put("/me/push/subscription", json=SUB, headers=headers())
    assert first.status_code == 200 and first.json()["subscriptions"] == 1
    again = await pg.client.put("/me/push/subscription", json=SUB, headers=headers(OTHER_KEY))
    assert again.json()["id"] == first.json()["id"]
    async with pg.sessions() as db:
        owner = (await db.execute(select(Device.key_hash).join(PushSubscription, PushSubscription.device_id == Device.id))).scalar_one()
    assert owner == device_key_hash(OTHER_KEY)
    assert (await pg.client.request("DELETE", "/me/push/subscription", json={"endpoint": ENDPOINT}, headers=headers(OTHER_KEY))).status_code == 204
    assert await count(pg.sessions, PushSubscription) == 0


async def test_rule_crud_is_idempotent_and_conflict_checked(pg):
    body = {"ticker": "thyao", "kind": "price_above", "threshold": 312.5, "repeat": "rearm"}
    created = await pg.client.post("/me/alerts", json=body, headers=headers(idem="create-0001"))
    assert created.status_code == 201, created.text
    rule = created.json()
    assert rule["ticker"] == "THYAO" and rule["state"] == "pending" and rule["version"] == 1

    replay = await pg.client.post("/me/alerts", json=body, headers=headers(idem="create-0001"))
    assert replay.status_code == 201 and replay.json() == rule and replay.headers[IDEMPOTENT_REPLAY_HEADER] == "true"
    clash = await pg.client.post("/me/alerts", json={**body, "threshold": 1}, headers=headers(idem="create-0001"))
    assert clash.status_code == 409 and clash.json()["code"] == "request_conflict"
    assert await count(pg.sessions, AlertRule) == 1

    update_body = {**body, "threshold": 320, "version": 1}
    updated = await pg.client.put(f"/me/alerts/{rule['id']}", json=update_body, headers=headers(idem="update-0001"))
    assert updated.status_code == 200 and updated.json()["version"] == 2 and updated.json()["threshold"] == 320
    # The same request replayed (lost response) returns the original result, not a conflict.
    replayed = await pg.client.put(f"/me/alerts/{rule['id']}", json=update_body, headers=headers(idem="update-0001"))
    assert replayed.status_code == 200 and replayed.json()["version"] == 2
    # A different edit based on the old version is a conflict carrying the current rule.
    stale = await pg.client.put(f"/me/alerts/{rule['id']}", json={**update_body, "threshold": 330}, headers=headers(idem="update-0002"))
    assert stale.status_code == 409
    assert stale.json()["code"] == "version_conflict" and stale.json()["current"]["threshold"] == 320

    other_device = await pg.client.get("/me/alerts", headers=headers(OTHER_KEY))
    assert other_device.json() == []
    assert (await pg.client.delete(f"/me/alerts/{rule['id']}?version=1", headers=headers())).status_code == 409
    assert (await pg.client.delete(f"/me/alerts/{rule['id']}?version=2", headers=headers(idem="delete-0001"))).status_code == 204
    assert (await pg.client.delete(f"/me/alerts/{rule['id']}?version=2", headers=headers(idem="delete-0001"))).status_code == 204
    gone = await pg.client.put(f"/me/alerts/{rule['id']}", json={**update_body, "version": 2}, headers=headers())
    assert gone.status_code == 409 and gone.json()["current"] is None


async def test_of_two_simultaneous_edits_of_one_version_only_one_is_saved(pg, monkeypatch):
    rule = (await pg.client.post("/me/alerts", json={"ticker": "THYAO", "kind": "price_above", "threshold": 300}, headers=headers())).json()
    await pg.client.put("/me/notes/THYAO", json={"text": "ilk", "base_version": None}, headers=headers())
    both_read = asyncio.Barrier(2)

    def slow(original):
        """Hold every reader until both have the old version (or the second is kept waiting by the lock)."""

        async def wrapper(*args, **kwargs):
            found = await original(*args, **kwargs)
            try:
                await asyncio.wait_for(both_read.wait(), 1)
            except (TimeoutError, asyncio.BrokenBarrierError):
                pass
            return found

        return wrapper

    monkeypatch.setattr(routers_me, "_rule_with_company", slow(routers_me._rule_with_company))
    monkeypatch.setattr(routers_me, "_note", slow(routers_me._note))
    edits = [
        pg.client.put(
            f"/me/alerts/{rule['id']}",
            json={"ticker": "THYAO", "kind": "price_above", "threshold": threshold, "version": 1},
            headers=headers(),
        )
        for threshold in (310, 320)
    ]
    results = await asyncio.gather(*edits)
    assert sorted(r.status_code for r in results) == [200, 409]
    saved = next(r.json()["threshold"] for r in results if r.status_code == 200)
    assert (await pg.client.get("/me/alerts", headers=headers())).json()[0]["threshold"] == saved

    both_read = asyncio.Barrier(2)
    edit, removal = await asyncio.gather(
        pg.client.put("/me/notes/THYAO", json={"text": "yeni", "base_version": 1}, headers=headers()),
        pg.client.delete("/me/notes/THYAO?base_version=1", headers=headers()),
    )
    assert (edit.status_code, removal.status_code) in ((200, 409), (409, 204))


async def test_client_generated_ids_and_validation(pg):
    rule_id = str(uuid.uuid4())
    body = {"id": rule_id, "ticker": "GARAN", "kind": "kap", "min_severity": "HIGH"}
    first = await pg.client.post("/me/alerts", json=body, headers=headers())
    # Retried without the receipt (e.g. it expired): the same id answers with the same rule.
    second = await pg.client.post("/me/alerts", json=body, headers=headers())
    assert first.status_code == second.status_code == 201 and first.json()["id"] == second.json()["id"] == rule_id
    assert (await pg.client.post("/me/alerts", json=body, headers=headers(OTHER_KEY))).json()["code"] == "id_taken"
    assert (await pg.client.post("/me/alerts", json={"ticker": "NOPE", "kind": "kap"}, headers=headers())).status_code == 404
    assert (await pg.client.post("/me/alerts", json={"ticker": "OLDCO", "kind": "kap"}, headers=headers())).status_code == 404
    assert (await pg.client.post("/me/alerts", json={"ticker": "GARAN", "kind": "price_above"}, headers=headers())).status_code == 422
    for threshold in ("0.00001", "999999.99999", "-1e999999"):  # 0 and 1,000,000 once rounded to the stored 4 decimals
        body = {"ticker": "GARAN", "kind": "price_above", "threshold": threshold}
        assert (await pg.client.post("/me/alerts", json=body, headers=headers())).status_code == 422
    assert (
        await pg.client.post("/me/alerts", json={"ticker": "GARAN", "kind": "change_pct", "threshold": 80}, headers=headers())
    ).status_code == 422


async def test_items_on_a_delisted_stock_can_still_be_changed_and_removed(pg):
    note = {"text": "eski not", "base_version": None}
    assert (await pg.client.put("/me/notes/GARAN", json=note, headers=headers())).status_code == 200
    rule = {"ticker": "GARAN", "kind": "kap"}
    created = (await pg.client.post("/me/alerts", json=rule, headers=headers())).json()
    async with pg.sessions() as db:
        await db.execute(update(Company).where(Company.ticker == "GARAN").values(is_active=False))
        await db.commit()

    off = await pg.client.put(
        f"/me/alerts/{created['id']}", json={**rule, "enabled": False, "version": 1}, headers=headers()
    )
    assert off.status_code == 200 and off.json()["state"] == "disabled"
    edited = await pg.client.put("/me/notes/GARAN", json={"text": "yeni", "base_version": 1}, headers=headers())
    assert edited.status_code == 200 and edited.json()["version"] == 2
    assert (await pg.client.delete("/me/notes/GARAN?base_version=2", headers=headers())).status_code == 204
    assert await count(pg.sessions, StockNote) == 0
    # Nothing new can be put on it.
    assert (await pg.client.put("/me/notes/GARAN", json=note, headers=headers())).status_code == 404
    assert (await pg.client.post("/me/alerts", json=rule, headers=headers())).status_code == 404


async def test_rule_limit(pg, monkeypatch):
    monkeypatch.setattr(settings, "alerts_max_rules_per_device", 1)
    assert (await pg.client.post("/me/alerts", json={"ticker": "GARAN", "kind": "kap"}, headers=headers())).status_code == 201
    over = await pg.client.post("/me/alerts", json={"ticker": "THYAO", "kind": "kap"}, headers=headers())
    assert over.status_code == 409 and over.json()["code"] == "limit_reached"


async def test_forget_device_erases_everything(pg):
    await pg.client.put("/me/push/subscription", json=SUB, headers=headers())
    await pg.client.post("/me/alerts", json={"ticker": "GARAN", "kind": "kap"}, headers=headers())
    assert (await pg.client.delete("/me", headers=headers())).status_code == 204
    assert await count(pg.sessions, AlertRule) == await count(pg.sessions, PushSubscription) == await count(pg.sessions, Device) == 0


# --- Evaluation + delivery ---------------------------------------------------------------

async def _quote(
    sessions, last: str, change: str = "1.0", *, fetched_at: datetime | None = None, session_date=None,
    prev_close: str | None = None,
) -> None:
    async with sessions() as db:
        company_id = (await db.execute(select(Company.id).where(Company.ticker == "THYAO"))).scalar_one()
        await db.merge(
            Quote(
                symbol="THYAO",
                company_id=company_id,
                last=Decimal(last),
                prev_close=Decimal(prev_close) if prev_close else None,
                change_pct=Decimal(change),
                source="test",
                session_date=session_date or SESSION_NOW.date(),
                fetched_at=fetched_at or SESSION_NOW,
                quote_time=SESSION_NOW - timedelta(minutes=15),
            )
        )
        await db.commit()


async def _day(sessions, last: str, *, high: str | None = None, low: str | None = None, minute: int = 0, symbol: str = "THYAO", prev_close: str | None = None) -> datetime:
    """A quote of SESSION_NOW's session, `minute` minutes in; returns the moment it was fetched."""
    moment = SESSION_NOW + timedelta(minutes=minute)
    async with sessions() as db:
        company_id = (await db.execute(select(Company.id).where(Company.ticker == symbol))).scalar_one_or_none()
        await db.execute(text("DELETE FROM quotes WHERE symbol = :s"), {"s": symbol})
        db.add(
            Quote(
                symbol=symbol, company_id=company_id, last=Decimal(last), change_pct=Decimal("1"), source="test",
                high=Decimal(high or last), low=Decimal(low or last), prev_close=Decimal(prev_close) if prev_close else None,
                session_date=SESSION_NOW.date(), fetched_at=moment, quote_time=moment - timedelta(minutes=15),
            )
        )
        await db.commit()
    return moment


async def _saved_at(sessions, moment: datetime) -> None:
    async with sessions() as db:
        await db.execute(update(AlertRule).values(updated_at=moment))
        await db.commit()


async def _titles(sessions) -> list[str]:
    async with sessions() as db:
        return list((await db.execute(select(AlertDelivery.title).order_by(AlertDelivery.created_at))).scalars())


async def _add(pg, key: str = KEY, **rule) -> dict:
    response = await pg.client.post("/me/alerts", json={"ticker": "THYAO", **rule}, headers=headers(key))
    assert response.status_code == 201, response.text
    return response.json()


async def test_a_rule_set_in_the_evening_fires_when_the_next_session_opens_beyond_it(pg):
    await _quote(pg.sessions, "295", session_date=SESSION_NOW.date() - timedelta(days=1), fetched_at=SESSION_NOW - timedelta(hours=16))
    assert (await _add(pg, kind="price_above", threshold=300))["state"] == "armed"  # known at once, not "waiting for a price"
    await _quote(pg.sessions, "306")
    assert (await _evaluate(pg.sessions))["fired"] == 1


async def test_a_rule_already_beyond_its_threshold_says_so_and_waits_for_the_price_to_return(pg):
    await _quote(pg.sessions, "310")
    assert (await _add(pg, kind="price_above", threshold=300))["state"] == "waiting_reset"
    assert (await _evaluate(pg.sessions))["fired"] == 0
    await _quote(pg.sessions, "299.5")
    assert (await _evaluate(pg.sessions))["state_changes"] == 1
    await _quote(pg.sessions, "300.5")
    assert (await _evaluate(pg.sessions))["fired"] == 1


async def test_the_closing_price_is_evaluated_but_nothing_later_in_the_evening(pg):
    await _quote(pg.sessions, "295")
    await _add(pg, kind="price_above", threshold=300)
    closing = SESSION_NOW.replace(hour=18, minute=30, second=5)
    late = SESSION_NOW.replace(hour=19, minute=31)
    await _quote(pg.sessions, "301", fetched_at=late)
    assert (await _evaluate(pg.sessions, late))["rules"] == 0
    await _quote(pg.sessions, "301", fetched_at=closing)
    assert (await _evaluate(pg.sessions, closing))["fired"] == 1


async def test_a_touch_no_quote_showed_fires_once_from_the_day_high(pg):
    await _day(pg.sessions, "298")
    await _add(pg, kind="price_above", threshold=300, repeat="rearm")
    await _saved_at(pg.sessions, SESSION_NOW - timedelta(days=1))
    now = await _day(pg.sessions, "297.5", high="300.25", minute=1)
    assert (await _evaluate(pg.sessions, now))["fired"] == 1
    async with pg.sessions() as db:
        body = (await db.execute(select(AlertDelivery.body))).scalar_one()
        await db.execute(update(AlertRule).values(updated_at=now))
        await db.commit()
    assert body == "Gün içinde 300,25 TL görüldü · son fiyat 297,50 TL · 15 dk gecikmeli (14:16)"
    for minute, price in ((2, "296"), (3, "296.5"), (4, "298")):  # re-armed; the same high is not news
        assert (await _evaluate(pg.sessions, await _day(pg.sessions, price, high="300.25", minute=minute)))["fired"] == 0


async def test_a_high_from_before_the_rule_was_saved_does_not_fire(pg):
    now = await _day(pg.sessions, "298", high="304")
    await _add(pg, kind="price_above", threshold=300)
    await _saved_at(pg.sessions, now - timedelta(seconds=30))
    assert (await _evaluate(pg.sessions, now))["fired"] == 0
    assert (await _evaluate(pg.sessions, await _day(pg.sessions, "298.5", high="304", minute=1)))["fired"] == 0


async def test_a_touch_on_the_day_the_rule_was_saved_is_seen_between_two_quotes(pg):
    now = await _day(pg.sessions, "298", low="296")
    await _add(pg, kind="price_below", threshold=295)
    await _saved_at(pg.sessions, now - timedelta(seconds=30))
    assert (await _evaluate(pg.sessions, now))["fired"] == 0
    assert (await _evaluate(pg.sessions, await _day(pg.sessions, "297", low="294.5", minute=1)))["fired"] == 1


async def _basis(pg, *, index_prev: str = "10000", thyao_prev: str = "150", last: str = "152") -> datetime:
    """Yesterday's stored closes were 300 (THYAO) and 10000 (XU100); today's quotes restate them."""
    yesterday = SESSION_NOW.date() - timedelta(days=1)
    async with pg.sessions() as db:
        for symbol, close in (("THYAO", "300"), ("XU100", "10000")):
            db.add(PriceBar(symbol=symbol, interval="1d", bar_date=yesterday, close=Decimal(close), source="test", is_final=True))
        await db.commit()
    await _day(pg.sessions, "10010", symbol="XU100", prev_close=index_prev)
    return await _day(pg.sessions, last, prev_close=thyao_prev)


async def test_a_split_rescales_the_threshold_instead_of_firing(pg):
    await _day(pg.sessions, "300")
    rule = await _add(pg, kind="price_below", threshold=280)
    await _add(pg, OTHER_KEY, kind="price_above", threshold=310, enabled=False)
    await _saved_at(pg.sessions, SESSION_NOW - timedelta(days=1))
    now = await _basis(pg)  # one bonus share for each: 300 became 150
    assert (await _evaluate(pg.sessions, now))["fired"] == 0
    async with pg.sessions() as db:  # stamped with the evaluation's clock, so the next minute does not halve it again
        assert set((await db.execute(select(AlertRule.updated_at))).scalars()) == {now}
    assert (await _evaluate(pg.sessions, now + timedelta(minutes=1)))["fired"] == 0
    listed = (await pg.client.get("/me/alerts", headers=headers())).json()[0]
    assert (listed["threshold"], listed["version"], listed["state"]) == (140.0, rule["version"] + 1, "armed")
    assert (await pg.client.get("/me/alerts", headers=headers(OTHER_KEY))).json()[0]["threshold"] == 155.0
    assert await _titles(pg.sessions) == ["THYAO alarmının eşiği güncellendi"]  # the switched-off rule is corrected quietly
    assert (await _evaluate(pg.sessions, await _day(pg.sessions, "139.5", prev_close="150", minute=2)))["fired"] == 1


async def test_a_gap_in_the_archive_is_not_taken_for_a_split(pg):
    await _day(pg.sessions, "300")
    await _add(pg, kind="price_above", threshold=310)
    await _saved_at(pg.sessions, SESSION_NOW - timedelta(days=1))
    now = await _basis(pg, index_prev="10400", thyao_prev="330", last="331")  # the index moved too: a session is missing
    assert (await _evaluate(pg.sessions, now))["fired"] == 1
    assert (await pg.client.get("/me/alerts", headers=headers())).json()[0]["threshold"] == 310.0


async def test_without_push_keys_a_fired_alert_is_still_listed(pg, monkeypatch):
    monkeypatch.setattr(settings, "vapid_private_key", "")
    await _quote(pg.sessions, "295")
    await _add(pg, kind="price_above", threshold=300, locale="en")
    await _quote(pg.sessions, "301.25", "-2.5")
    assert (await _evaluate(pg.sessions))["fired"] == 1
    delivery = (await pg.client.get("/me/alerts/deliveries", headers=headers())).json()[0]
    assert delivery["status"] == "skipped" and delivery["title"] == "THYAO rose above 300.00 TRY"
    assert "day -2.50%" in delivery["body"]


async def test_two_matching_kap_rules_notify_once_and_show_when_they_fired(pg):
    await _add(pg, kind="kap")
    await _add(pg, kind="kap", min_severity="HIGH")
    async with pg.sessions() as db:
        company_id = (await db.execute(select(Company.id).where(Company.ticker == "THYAO"))).scalar_one()
        event = KapEvent(id=uuid.uuid4(), company_id=company_id, ticker="THYAO", title="Pay geri alımı", excerpt=None, severity=Severity.HIGH)
        assert await enqueue_kap_alerts(db, event) == 1
        await db.commit()
    first = (await pg.client.get("/me/alerts", headers=headers())).json()[0]
    assert first["last_triggered_at"] is not None and first["trigger_count"] == 1


async def test_a_kap_alert_that_fired_keeps_the_time_it_was_saved(pg):
    """The KAP poller skips disclosures published before that time (polling_worker._kap_alerts_since)."""
    await _add(pg, kind="kap")
    saved = SESSION_NOW - timedelta(days=2)
    async with pg.sessions() as db:
        await db.execute(update(AlertRule).values(updated_at=saved))
        company_id = (await db.execute(select(AlertRule.company_id))).scalar_one()
        event = KapEvent(id=uuid.uuid4(), company_id=company_id, ticker="THYAO", title="Pay geri alımı", excerpt=None, severity=Severity.HIGH)
        assert await enqueue_kap_alerts(db, event) == 1
        await db.commit()
        assert (await db.execute(select(AlertRule.updated_at))).scalar_one() == saved


async def _evaluate(sessions, now: datetime = SESSION_NOW) -> dict[str, int]:
    async with sessions() as db:
        return await evaluate_quote_rules(db, now)


async def test_price_rule_fires_once_per_crossing_without_duplicates(pg):
    await pg.client.put("/me/push/subscription", json=SUB, headers=headers())
    await pg.client.post("/me/alerts", json={"ticker": "THYAO", "kind": "price_above", "threshold": 300}, headers=headers())

    await _quote(pg.sessions, "295")
    assert (await _evaluate(pg.sessions))["fired"] == 0  # first look arms the rule
    await _quote(pg.sessions, "301.25", "2.5")
    assert (await _evaluate(pg.sessions))["fired"] == 1
    assert (await _evaluate(pg.sessions))["fired"] == 0  # same quote, next minute
    async with pg.sessions() as db:
        delivery = (await db.execute(select(AlertDelivery))).scalar_one()
        rule = (await db.execute(select(AlertRule))).scalar_one()
    assert delivery.title == "THYAO 300,00 TL üstüne çıktı"
    assert "301,25 TL" in delivery.body and "15 dk gecikmeli" in delivery.body
    assert delivery.url == "/hisse/THYAO"
    assert rule.trigger_count == 1 and rule.armed is False and rule.version == 1  # worker state does not bump version

    listed = (await pg.client.get("/me/alerts", headers=headers())).json()
    assert listed[0]["state"] == "done"


@pytest.mark.parametrize("repeat", ["once", "rearm"])
async def test_a_rule_saved_again_after_firing_notifies_again(pg, repeat):
    rule = {"ticker": "THYAO", "kind": "price_above", "threshold": 300, "repeat": repeat}
    created = (await pg.client.post("/me/alerts", json=rule, headers=headers())).json()
    for version in (1, 2):
        await _quote(pg.sessions, "295")
        await _evaluate(pg.sessions)
        await _quote(pg.sessions, "301")
        assert (await _evaluate(pg.sessions))["fired"] == 1
        assert await count(pg.sessions, AlertDelivery) == version
        if version == 1:
            saved = await pg.client.put(f"/me/alerts/{created['id']}", json={**rule, "version": 1}, headers=headers())
            assert saved.status_code == 200, saved.text


async def test_price_rules_are_quiet_outside_the_session_and_on_stale_quotes(pg):
    await pg.client.post("/me/alerts", json={"ticker": "THYAO", "kind": "price_below", "threshold": 300}, headers=headers())
    await _quote(pg.sessions, "310")
    await _evaluate(pg.sessions)
    await _quote(pg.sessions, "290")
    assert (await _evaluate(pg.sessions, SESSION_NOW.replace(hour=20)))["rules"] == 0  # after the session
    assert (await _evaluate(pg.sessions, SESSION_NOW + timedelta(days=4)))["rules"] == 0  # Saturday
    await _quote(pg.sessions, "290", fetched_at=SESSION_NOW - timedelta(hours=1))
    assert (await _evaluate(pg.sessions))["rules"] == 0  # stale quote
    await _quote(pg.sessions, "290", session_date=SESSION_NOW.date() - timedelta(days=1))
    assert (await _evaluate(pg.sessions))["rules"] == 0  # holiday: yesterday's session


async def test_daily_change_rule_fires_at_most_once_per_session(pg):
    await pg.client.post(
        "/me/alerts", json={"ticker": "THYAO", "kind": "change_pct", "threshold": 3, "direction": "down"}, headers=headers()
    )
    await _quote(pg.sessions, "290", "-2")
    assert (await _evaluate(pg.sessions))["fired"] == 0
    await _quote(pg.sessions, "285", "-3.4")
    assert (await _evaluate(pg.sessions))["fired"] == 1
    await _quote(pg.sessions, "280", "-5")
    assert (await _evaluate(pg.sessions, SESSION_NOW + timedelta(minutes=5)))["fired"] == 0
    async with pg.sessions() as db:
        title = (await db.execute(select(AlertDelivery.title))).scalar_one()
    assert title == "THYAO günde %3,40 düştü"


async def test_a_daily_change_rule_starts_over_only_when_its_condition_changes(pg):
    rule = {"ticker": "THYAO", "kind": "change_pct", "threshold": 3, "direction": "down"}
    created = (await pg.client.post("/me/alerts", json=rule, headers=headers())).json()
    await _quote(pg.sessions, "285", "-3.4")
    assert (await _evaluate(pg.sessions))["fired"] == 1
    path = f"/me/alerts/{created['id']}"
    assert (await pg.client.put(path, json={**rule, "version": 1}, headers=headers())).status_code == 200
    assert (await _evaluate(pg.sessions, SESSION_NOW + timedelta(minutes=5)))["fired"] == 0  # saved as it was
    assert (await pg.client.put(path, json={**rule, "threshold": 5, "version": 2}, headers=headers())).status_code == 200
    await _quote(pg.sessions, "278", "-5.5")
    assert (await _evaluate(pg.sessions, SESSION_NOW + timedelta(minutes=10)))["fired"] == 1
    assert await count(pg.sessions, AlertDelivery) == 2


class RacingSession:
    """Delegates to a real session, but lets a user edit land right before the evaluator's UPDATE."""

    def __init__(self, db, sessions):
        self.db, self.sessions, self.raced = db, sessions, False

    async def execute(self, statement, *args, **kwargs):
        if not self.raced and getattr(statement, "is_update", False) and statement.table.name == "alert_rules":
            self.raced = True
            async with self.sessions() as other:
                await other.execute(update(AlertRule).values(version=AlertRule.version + 1, threshold=Decimal("400")))
                await other.commit()
        return await self.db.execute(statement, *args, **kwargs)

    async def commit(self):
        await self.db.commit()


async def test_concurrent_user_edit_wins_over_the_evaluator(pg):
    await pg.client.post("/me/alerts", json={"ticker": "THYAO", "kind": "price_above", "threshold": 300}, headers=headers())
    await _quote(pg.sessions, "295")
    await _evaluate(pg.sessions)  # armed
    await _quote(pg.sessions, "305")
    async with pg.sessions() as db:
        stats = await evaluate_quote_rules(RacingSession(db, pg.sessions), SESSION_NOW)  # type: ignore[arg-type]
    assert stats == {"rules": 1, "fired": 0, "state_changes": 0, "conflicts": 1}
    assert await count(pg.sessions, AlertDelivery) == 0
    async with pg.sessions() as db:
        rule = (await db.execute(select(AlertRule))).scalar_one()
    assert rule.version == 2 and rule.threshold == Decimal("400") and rule.trigger_count == 0


async def test_kap_alerts_respect_severity_and_are_idempotent(pg):
    await pg.client.post("/me/alerts", json={"ticker": "THYAO", "kind": "kap", "min_severity": "WATCH"}, headers=headers())
    await pg.client.post("/me/alerts", json={"ticker": "THYAO", "kind": "kap"}, headers=headers(OTHER_KEY))
    async with pg.sessions() as db:
        company_id = (await db.execute(select(Company.id).where(Company.ticker == "THYAO"))).scalar_one()
    info = KapEvent(id=uuid.uuid4(), company_id=company_id, ticker="THYAO", title="Özel Durum", excerpt="Uçak alımı", severity=Severity.INFO)
    high = KapEvent(id=uuid.uuid4(), company_id=company_id, ticker="THYAO", title="Pay geri alımı", excerpt=None, severity=Severity.HIGH)
    async with pg.sessions() as db:
        assert await enqueue_kap_alerts(db, info) == 1  # only the unfiltered rule
        assert await enqueue_kap_alerts(db, high) == 2
        assert await enqueue_kap_alerts(db, high) == 0  # retried outbox entry
        await db.commit()
        rows = (await db.execute(select(AlertDelivery).where(AlertDelivery.dedup_key.like("%" + str(high.id))))).scalars().all()
    assert {r.url for r in rows} == {f"/events?ticker=THYAO&event={high.id}"}
    assert all(r.title == "THYAO · yeni KAP bildirimi" and r.body.startswith("Önemli: Pay geri alımı") for r in rows)


class FakeSender:
    def __init__(self, *outcomes: str):
        self.outcomes = list(outcomes)
        self.calls: list[str] = []

    async def __call__(self, target, payload, ttl, topic):
        self.calls.append(target.endpoint)
        outcome = self.outcomes.pop(0) if self.outcomes else "sent"
        status = {"sent": 201, "gone": 410, "rejected": 400, "retry": 503}[outcome]
        return SendResult(outcome, status, None if outcome == "sent" else f"HTTP {status}")  # type: ignore[arg-type]


async def _setup_delivery(pg, endpoints: list[str]) -> uuid.UUID:
    for endpoint in endpoints:
        await pg.client.put("/me/push/subscription", json={**SUB, "endpoint": endpoint}, headers=headers())
    async with pg.sessions() as db:
        device_id = (await db.execute(select(Device.id))).scalar_one()
        delivery_id = await alert_service.enqueue_delivery(
            db, device_id=device_id, rule_id=None, dedup_key="test:1", kind="test", ticker=None,
            title="T", body="B", url="/alarmlar", ttl_seconds=600,
        )
        await db.commit()
    assert delivery_id is not None
    return delivery_id


async def _process(pg, sender) -> dict[str, int]:
    async with pg.sessions() as db:
        return await PushService(db, sender=sender).process_pending()


async def _delivery(pg, delivery_id):
    async with pg.sessions() as db:
        return (await db.execute(select(AlertDelivery).where(AlertDelivery.id == delivery_id))).scalar_one()


async def test_push_retry_never_resends_to_a_subscription_that_already_got_it(pg):
    a, b = ENDPOINT + "-a", ENDPOINT + "-b"
    delivery_id = await _setup_delivery(pg, [a, b])
    sender = FakeSender("sent", "retry")
    stats = await _process(pg, sender)
    assert stats["retried"] == 1 and sender.calls == [a, b]
    row = await _delivery(pg, delivery_id)
    assert row.status == "pending" and row.attempts == 1 and row.available_at is not None and row.sent_count == 1

    async with pg.sessions() as db:  # make it due now
        await db.execute(update(AlertDelivery).values(available_at=None))
        await db.commit()
    sender2 = FakeSender("sent")
    await _process(pg, sender2)
    assert sender2.calls == [b], "the subscription that already received it is skipped"
    row = await _delivery(pg, delivery_id)
    assert row.status == "sent" and row.sent_count == 2
    assert await _process(pg, FakeSender()) == {"claimed": 0, "sent": 0, "retried": 0, "dead_lettered": 0, "skipped": 0, "subscriptions_removed": 0}


async def test_expired_subscriptions_are_removed_and_dead_letter_after_max_attempts(pg, monkeypatch):
    delivery_id = await _setup_delivery(pg, [ENDPOINT])
    stats = await _process(pg, FakeSender("gone"))
    assert stats["subscriptions_removed"] == 1 and await count(pg.sessions, PushSubscription) == 0
    assert (await _delivery(pg, delivery_id)).status == "failed"

    monkeypatch.setattr(settings, "push_max_attempts", 2)
    async with pg.sessions() as db:
        await db.execute(text("DELETE FROM alert_deliveries"))
        await db.commit()
    delivery_id = await _setup_delivery(pg, [ENDPOINT])
    await _process(pg, FakeSender("retry"))
    async with pg.sessions() as db:
        await db.execute(update(AlertDelivery).values(available_at=None))
        await db.commit()
    stats = await _process(pg, FakeSender("retry"))
    assert stats["dead_lettered"] == 1 and (await _delivery(pg, delivery_id)).status == "failed"


async def test_crash_mid_send_is_not_resent_and_expired_deliveries_are_dropped(pg):
    delivery_id = await _setup_delivery(pg, [ENDPOINT])
    async with pg.sessions() as db:  # a worker reserved the subscription, then died while sending
        sub_id = (await db.execute(select(PushSubscription.id))).scalar_one()
        await db.execute(
            update(AlertDelivery).values(
                status="processing", attempted_subscription_ids=[str(sub_id)], updated_at=func.now() - timedelta(minutes=10)
            )
        )
        await db.commit()
    sender = FakeSender()
    await _process(pg, sender)
    assert sender.calls == [] and (await _delivery(pg, delivery_id)).status in ("failed", "sent")

    async with pg.sessions() as db:
        await db.execute(text("DELETE FROM alert_deliveries"))
        await db.commit()
    delivery_id = await _setup_delivery(pg, [ENDPOINT])
    async with pg.sessions() as db:
        await db.execute(update(AlertDelivery).values(created_at=func.now() - timedelta(hours=1)))
        await db.commit()
    sender = FakeSender()
    await _process(pg, sender)
    assert sender.calls == [] and (await _delivery(pg, delivery_id)).last_error == "expired before it could be sent"


async def test_a_device_forgotten_during_a_batch_does_not_hold_up_the_others(pg):
    async with pg.sessions() as db:
        for number in range(3):
            device = Device(key_hash=str(number) * 64)
            db.add(device)
            await db.flush()
            db.add(PushSubscription(device_id=device.id, endpoint=f"{ENDPOINT}-{number}", p256dh="p", auth="a"))
            await alert_service.enqueue_delivery(
                db, device_id=device.id, rule_id=None, dedup_key="test:1", kind="test", ticker=None,
                title="T", body="B", url="/alarmlar", ttl_seconds=600,
            )
        await db.commit()
    calls: list[str] = []

    async def sender(target, payload, ttl, topic):
        if not calls:  # its owner and another one erase their data while the push is on its way
            number = int(target.endpoint[-1])
            async with pg.sessions() as db:
                await db.execute(delete(Device).where(Device.key_hash.in_([str(n) * 64 for n in (number, (number + 1) % 3)])))
                await db.commit()
        calls.append(target.endpoint)
        return SendResult("retry" if len(calls) == 1 else "sent", None, None)

    stats = await _process(pg, sender)
    assert len(calls) == 2 and (stats["claimed"], stats["sent"]) == (3, 1)


async def test_a_backlog_is_sent_in_parallel_exactly_once_and_a_slow_endpoint_blocks_only_its_lane(pg, monkeypatch):
    await pg.client.put("/me/push/subscription", json=SUB, headers=headers())
    async with pg.sessions() as db:
        device_id = (await db.execute(select(Device.id))).scalar_one()
        for index in range(23):
            await alert_service.enqueue_delivery(
                db, device_id=device_id, rule_id=None, dedup_key=f"bulk:{index}", kind="test", ticker=None,
                title=str(index), body="B", url="/alarmlar", ttl_seconds=600,
            )
        await db.commit()
    sent: list[str] = []
    others_done = asyncio.Event()

    async def sender(target, payload, ttl, topic):
        title = json.loads(payload)["title"]
        if title == "0":  # unresponsive until every other lane is through
            await asyncio.wait_for(others_done.wait(), timeout=20)
        sent.append(title)
        if len(sent) >= 18:  # all but this lane's own batch
            others_done.set()
        return SendResult("sent", 201, None)

    import src.workers.push_worker as push_worker

    monkeypatch.setattr(push_worker, "async_session_factory", pg.sessions)
    monkeypatch.setattr(push_worker, "PushService", lambda db: PushService(db, sender=sender))
    monkeypatch.setattr(settings, "push_batch_size", 5)
    monkeypatch.setattr(settings, "push_concurrency", 3)
    assert await push_worker.process_push_backlog() == 23
    assert sorted(sent, key=int) == [str(index) for index in range(23)]
    assert await count(pg.sessions, AlertDelivery, AlertDelivery.status == "sent") == 23


async def test_test_push_endpoint_requires_a_subscription(pg, monkeypatch):
    assert (await pg.client.post("/me/push/test", headers=headers())).status_code == 409
    await pg.client.put("/me/push/subscription", json=SUB, headers=headers())
    sent: list[str] = []

    async def fake_process_once():
        async with pg.sessions() as db:
            await PushService(db, sender=FakeSender()).process_pending()
        sent.append("done")

    import src.workers.push_worker as push_worker

    monkeypatch.setattr(push_worker, "process_push_once", fake_process_once)
    response = await pg.client.post("/me/push/test", headers=headers())
    assert response.status_code == 202 and response.json()["subscriptions"] == 1
    deliveries = (await pg.client.get("/me/alerts/deliveries", headers=headers())).json()
    assert deliveries[0]["kind"] == "test" and deliveries[0]["status"] == "sent" and sent == ["done"]


# --- Stock notes -----------------------------------------------------------------------

async def test_notes_create_edit_conflict_and_delete(pg):
    created = await pg.client.put("/me/notes/thyao", json={"text": "Bilanço 12 Mart", "base_version": None}, headers=headers(idem="note-0001"))
    assert created.status_code == 200 and created.json()["version"] == 1 and created.json()["ticker"] == "THYAO"
    # Lost response → the outbox replays the same request: same answer, no second write.
    replay = await pg.client.put("/me/notes/THYAO", json={"text": "Bilanço 12 Mart", "base_version": None}, headers=headers(idem="note-0001"))
    assert replay.json() == created.json() and replay.headers[IDEMPOTENT_REPLAY_HEADER] == "true"

    # Another browser (same key, other edit) creating from scratch conflicts with the existing note.
    other = await pg.client.put("/me/notes/THYAO", json={"text": "Başka", "base_version": None}, headers=headers(idem="note-0002"))
    assert other.status_code == 409 and other.json()["current"]["text"] == "Bilanço 12 Mart"

    edited = await pg.client.put("/me/notes/THYAO", json={"text": "Bilanço 14 Mart", "base_version": 1}, headers=headers())
    assert edited.json()["version"] == 2
    stale = await pg.client.put("/me/notes/THYAO", json={"text": "eski", "base_version": 1}, headers=headers())
    assert stale.status_code == 409 and stale.json()["code"] == "version_conflict" and stale.json()["current"]["version"] == 2

    assert (await pg.client.get("/me/notes", headers=headers())).json()[0]["text"] == "Bilanço 14 Mart"
    assert (await pg.client.get("/me/notes", headers=headers(OTHER_KEY))).json() == []
    assert (await pg.client.delete("/me/notes/THYAO?base_version=1", headers=headers())).status_code == 409
    assert (await pg.client.delete("/me/notes/THYAO?base_version=2", headers=headers())).status_code == 204
    assert (await pg.client.delete("/me/notes/THYAO?base_version=2", headers=headers())).status_code == 204
    gone = await pg.client.put("/me/notes/THYAO", json={"text": "x", "base_version": 2}, headers=headers())
    assert gone.status_code == 409 and gone.json()["current"] is None


async def test_note_validation(pg):
    assert (await pg.client.put("/me/notes/NOPE", json={"text": "x"}, headers=headers())).status_code == 404
    assert (await pg.client.put("/me/notes/THYAO", json={"text": "   "}, headers=headers())).status_code == 422
    assert (await pg.client.put("/me/notes/THYAO", json={"text": "x" * 5001}, headers=headers())).status_code == 422
    assert (await pg.client.put("/me/notes/THYAO", json={"text": "x"})).status_code == 401
    pasted = await pg.client.put("/me/notes/THYAO", json={"text": "Bilanço\x00 12 Mart"}, headers=headers())
    assert pasted.status_code == 200 and pasted.json()["text"] == "Bilanço 12 Mart"
