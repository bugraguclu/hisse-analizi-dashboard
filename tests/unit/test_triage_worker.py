"""KAP triage worker and the alert hold (PostgreSQL-backed)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select, update

from src.adapters import kap
from src.adapters.base import RawEventData
from src.adapters.kap import DisclosureContent
from src.core.config import settings
from src.core.enums import OutboxStatus, Severity
from src.core.time import utcnow
from src.db.models import AlertDelivery, AlertRule, Device, EventOutbox, NormalizedEvent, Notification, NotificationRule
from src.services.assistant.llm import LLMError
from src.services.event_service import EventService
from src.services.notification_service import NotificationService
from src.workers import content_worker, triage_worker
from tests.unit.kap_event_fixtures import add_company, add_event, kap_source, kap_url

GENERAL = "Özel Durum Açıklaması (Genel)"


class FakeChat:
    model = "test-model"

    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)
        self.calls = 0

    async def complete_json(self, messages, schema, *, name="answer", max_tokens=400, temperature=0.0) -> str:
        self.calls += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)


async def _no_pause(seconds: float) -> None:
    return None


def _content(text: str) -> dict:
    return {"v": kap.CONTENT_FORMAT_VERSION, "blocks": [{"type": "text", "text": text}], "attachments": []}


async def _seed(factory, *, published_minutes_ago: float = 5, held: bool = True, outbox_status=OutboxStatus.PENDING):
    """One disclosure on two companies, its text cached, one outbox entry per row."""
    published = utcnow() - timedelta(minutes=published_minutes_ago)
    async with factory() as session:
        source = await kap_source(session)
        companies = [await add_company(session, "DOHOL"), await add_company(session, "DOGUB")]
        events = []
        for company in companies:
            event = await add_event(
                session, source, company, url=kap_url(1), published_at=published, title=GENERAL,
                excerpt="Kanal D Romanya Paylarının Satışı Hk.",
                content_json=_content("Bağlı ortaklığın payları 109.000.000 Euro bedel ile satılmıştır."),
            )
            event.severity = Severity.WATCH
            events.append(event)
            session.add(EventOutbox(
                normalized_event_id=event.id, payload_json={}, status=outbox_status,
                available_at=utcnow() + timedelta(minutes=5) if held else None,
            ))
        await session.commit()
        return [e.id for e in events], [c.id for c in companies]


async def _events(factory) -> list[NormalizedEvent]:
    async with factory() as session:
        return list((await session.execute(select(NormalizedEvent).order_by(NormalizedEvent.id))).scalars())


async def _cycle(factory, chat):
    return await triage_worker.run_triage_cycle(asyncio.Event(), chat=chat, pause=_no_pause, session_factory=factory)


HIGH = {"summary": "Kanal D Romanya payları 109.000.000 Euro bedelle satıldı.", "severity": "HIGH"}


async def test_verdict_is_applied_to_every_row_and_releases_the_held_alerts(pg_factory):
    await _seed(pg_factory)
    stats = await _cycle(pg_factory, FakeChat(HIGH))

    assert (stats.queued, stats.triaged, stats.changed, stats.released) == (1, 1, 1, 2)
    for event in await _events(pg_factory):
        assert event.severity == Severity.HIGH and event.triaged_at is not None
        assert event.severity_source == "ai"
        assert event.ai_summary == HIGH["summary"]
        assert event.triage_json["rule_severity"] == "WATCH" and event.triage_json["model"] == "test-model"
    async with pg_factory() as session:
        due = (await session.execute(select(func.count()).where(EventOutbox.available_at <= func.now()))).scalar_one()
    assert due == 2
    # Triaged once: the queue is empty now.
    assert (await _cycle(pg_factory, FakeChat(HIGH))).queued == 0


async def test_unusable_answers_count_and_end_with_the_rule_severity(pg_factory, monkeypatch):
    monkeypatch.setattr(settings, "kap_triage_max_attempts", 2)
    await _seed(pg_factory)
    chat = FakeChat("not json")
    for _ in range(2):
        stats = await _cycle(pg_factory, chat)
        assert stats.failed == 1
    assert (await _cycle(pg_factory, chat)).queued == 0
    for event in await _events(pg_factory):
        assert event.severity == Severity.WATCH and event.triaged_at is None and event.triage_attempts == 2
        assert event.severity_source == "rules"


async def test_provider_failure_pauses_without_counting(pg_factory):
    await _seed(pg_factory)
    stats = await _cycle(pg_factory, FakeChat(LLMError("llm_busy", 429)))
    assert stats.busy and stats.triaged == 0
    for event in await _events(pg_factory):
        assert event.triage_attempts == 0 and event.triaged_at is None


async def _seed_many(factory, *indexes: int) -> None:
    """One company, the first index newest."""
    async with factory() as session:
        source = await kap_source(session)
        company = await add_company(session, "THYAO")
        for offset, index in enumerate(indexes):
            await add_event(
                session, source, company, url=kap_url(index), published_at=utcnow() - timedelta(minutes=offset + 1),
                title=GENERAL, content_json=_content(f"Metin {index}"),
            )
        await session.commit()


async def _attempts(factory) -> dict[str, int]:
    return {event.event_url: event.triage_attempts for event in await _events(factory)}


INFO = {"summary": "", "severity": "INFO"}


@pytest.mark.parametrize(
    "failure", [LLMError("llm_bad_request", 400), LLMError("llm_timeout"), {"summary": "a\x00b", "severity": "HIGH"}]
)
async def test_a_disclosure_the_model_cannot_answer_does_not_hold_up_older_ones(pg_factory, failure):
    await _seed_many(pg_factory, 1, 2)
    stats = await _cycle(pg_factory, FakeChat(failure, INFO))

    assert stats.triaged == 1 and not stats.busy
    assert await _attempts(pg_factory) == {kap_url(1): 1, kap_url(2): 0}


async def test_several_unanswered_disclosures_in_a_row_are_the_providers_fault(pg_factory):
    await _seed_many(pg_factory, 1, 2, 3, 4)
    chat = FakeChat(LLMError("llm_unavailable", 503))
    stats = await _cycle(pg_factory, chat)

    assert stats.busy and chat.calls == triage_worker.MAX_UNANSWERED_IN_A_ROW
    assert set((await _attempts(pg_factory)).values()) == {0}


async def test_fixed_forms_are_settled_without_the_model(pg_factory):
    await _seed(pg_factory)
    async with pg_factory() as session:
        await session.execute(update(NormalizedEvent).values(title="Pay Bazında Devre Kesici Bildirimi"))
        await session.commit()
    chat = FakeChat(HIGH)
    stats = await _cycle(pg_factory, chat)
    assert stats.triaged == 1 and chat.calls == 0
    for event in await _events(pg_factory):
        assert event.severity == Severity.WATCH and event.severity_source == "form"


async def _push_rule(factory, company_id: uuid.UUID, min_severity: str) -> None:
    async with factory() as session:
        device = Device(key_hash=uuid.uuid4().hex * 2)
        session.add(device)
        await session.flush()
        session.add(AlertRule(device_id=device.id, company_id=company_id, kind="kap", min_severity=min_severity))
        await session.commit()


async def _deliveries(factory) -> int:
    async with factory() as session:
        return (await session.execute(select(func.count()).select_from(AlertDelivery))).scalar_one()


@pytest.fixture
def _push_on(monkeypatch):
    monkeypatch.setattr(settings, "vapid_public_key", "pub")
    monkeypatch.setattr(settings, "vapid_private_key", "priv")


async def test_a_late_verdict_that_raises_the_importance_still_pushes_once(pg_factory, _push_on):
    _, companies = await _seed(pg_factory, held=False, outbox_status=OutboxStatus.DONE)
    await _push_rule(pg_factory, companies[0], "HIGH")

    stats = await _cycle(pg_factory, FakeChat(HIGH))
    assert stats.released == 0 and stats.late_alerts == 1
    assert await _deliveries(pg_factory) == 1


async def test_a_disclosure_stored_silently_is_not_pushed_by_a_late_verdict(pg_factory, _push_on):
    """Published before the alert was saved: ingestion wrote no outbox entry for it."""
    _, companies = await _seed(pg_factory, held=False, outbox_status=OutboxStatus.DONE)
    async with pg_factory() as session:
        await session.execute(delete(EventOutbox))
        await session.commit()
    await _push_rule(pg_factory, companies[0], "INFO")

    assert (await _cycle(pg_factory, FakeChat(HIGH))).late_alerts == 0
    assert await _deliveries(pg_factory) == 0


async def test_a_late_verdict_that_raises_the_importance_also_reaches_email_rules_once(pg_factory, _push_on):
    _, companies = await _seed(pg_factory, held=False)
    await _push_rule(pg_factory, companies[0], "HIGH")
    async with pg_factory() as session:
        session.add(NotificationRule(company_id=companies[0], email="a@example.com", min_severity=Severity.HIGH))
        await session.commit()

    async def notify() -> dict[str, int]:
        async with pg_factory() as session:
            return await NotificationService(session).process_pending()

    assert (await notify())["notifications_sent"] == 0  # still WATCH: the hold ran out
    assert (await _cycle(pg_factory, FakeChat(HIGH))).late_alerts == 1
    stats = await notify()
    assert (stats["claimed"], stats["notifications_sent"], stats["push_enqueued"]) == (2, 1, 0)
    assert (await notify())["claimed"] == 0
    assert await _deliveries(pg_factory) == 1
    async with pg_factory() as session:
        assert (await session.execute(select(func.count()).select_from(Notification))).scalar_one() == 1


async def test_no_late_push_while_alerts_are_pending_or_the_disclosure_is_old(pg_factory, _push_on):
    _, companies = await _seed(pg_factory, held=False)  # pending: the notifier will use the new severity
    await _push_rule(pg_factory, companies[0], "HIGH")
    assert (await _cycle(pg_factory, FakeChat(HIGH))).late_alerts == 0
    assert await _deliveries(pg_factory) == 0


async def test_no_late_push_for_old_disclosures(pg_factory, _push_on):
    _, companies = await _seed(pg_factory, published_minutes_ago=600, held=False, outbox_status=OutboxStatus.DONE)
    await _push_rule(pg_factory, companies[0], "HIGH")
    assert (await _cycle(pg_factory, FakeChat(HIGH))).late_alerts == 0


async def test_no_late_push_when_the_verdict_lowers_the_importance(pg_factory, _push_on):
    _, companies = await _seed(pg_factory, held=False, outbox_status=OutboxStatus.DONE)
    await _push_rule(pg_factory, companies[0], "INFO")
    stats = await _cycle(pg_factory, FakeChat({"summary": "", "severity": "INFO"}))
    assert stats.changed == 1 and stats.late_alerts == 0


# --- ingestion: alerts wait for the verdict -------------------------------------------


def _raw(index: int, title: str) -> RawEventData:
    return RawEventData(
        external_id=str(index),
        canonical_url=kap_url(index),
        source_event_type="kap",
        title=title,
        summary=None,
        published_at=utcnow(),
        content_hash=f"hash-{index}",
        raw_payload_json={},
    )


async def test_ingestion_holds_alerts_only_for_content_dependent_forms(pg_factory, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "key")
    monkeypatch.setattr(settings, "kap_triage_enabled", True)
    async with pg_factory() as session:
        source = await kap_source(session)
        company = await add_company(session, "THYAO")
        await session.commit()
        stats = await EventService(session).process_raw_events(
            [_raw(1, GENERAL), _raw(2, "Pay Bazında Devre Kesici Bildirimi")], source, company
        )
        assert stats["outbox_created"] == 2
        rows = (
            await session.execute(
                select(NormalizedEvent.title, NormalizedEvent.triage_json, NormalizedEvent.triaged_at, EventOutbox.available_at)
                .join(EventOutbox, EventOutbox.normalized_event_id == NormalizedEvent.id)
            )
        ).all()
    by_title = {row.title: row for row in rows}
    held = by_title[GENERAL]
    assert held.triage_json is None and held.triaged_at is None
    assert held.available_at > utcnow() + timedelta(seconds=settings.kap_triage_hold_seconds - 30)
    fixed = by_title["Pay Bazında Devre Kesici Bildirimi"]
    assert fixed.triage_json == {"source": "form", "severity": "WATCH"} and fixed.triaged_at is not None
    assert fixed.available_at is None


async def test_ingestion_holds_nothing_without_a_model(pg_factory, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "nvidia_api_key", "")
    async with pg_factory() as session:
        source = await kap_source(session)
        company = await add_company(session, "THYAO")
        await session.commit()
        await EventService(session).process_raw_events([_raw(1, GENERAL)], source, company)
        assert (await session.execute(select(EventOutbox.available_at))).scalar_one() is None


# --- content worker: scanned attachments ----------------------------------------------


class FakeVision:
    model = "vision"

    def __init__(self, text: str | Exception) -> None:
        self.text = text

    async def complete(self, messages, *, max_tokens=400, temperature=0.0, response_format=None) -> str:
        assert messages[0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        if isinstance(self.text, Exception):
            raise self.text
        return self.text


def _scanned_content() -> DisclosureContent:
    return DisclosureContent(
        index="7",
        blocks=[{"type": "text", "text": "Açıklama ekte yer almaktadır."}],
        attachments=[{"name": "form.pdf", "id": "abc12345", "type": "pdf", "status": "no_text", "pages": 1}],
    )


async def test_scanned_attachments_are_read_by_the_vision_model(monkeypatch):
    monkeypatch.setattr(content_worker, "configured_vision_model", lambda: FakeVision("Ak Portföy fonları alış yaptı."))

    async def pages(index, obj_id, *, max_pages=3):
        return [b"\xff\xd8\xffjpeg"]

    monkeypatch.setattr(kap, "fetch_scanned_pages", pages)
    content, requests = await content_worker.ocr_scanned_attachments("7", _scanned_content())
    assert requests == 1
    assert content.attachments[0]["status"] == "ocr"
    assert content.attachments[0]["text"] == "Ak Portföy fonları alış yaptı."


async def test_unreadable_scans_keep_their_status(monkeypatch):
    monkeypatch.setattr(content_worker, "configured_vision_model", lambda: FakeVision(LLMError("llm_timeout")))

    async def pages(index, obj_id, *, max_pages=3):
        return [b"\xff\xd8\xffjpeg"]

    monkeypatch.setattr(kap, "fetch_scanned_pages", pages)
    content, requests = await content_worker.ocr_scanned_attachments("7", _scanned_content())
    assert requests == 1 and content.attachments[0]["status"] == "no_text"

    monkeypatch.setattr(content_worker, "configured_vision_model", lambda: None)  # OCR off
    content, requests = await content_worker.ocr_scanned_attachments("7", _scanned_content())
    assert requests == 0 and content.attachments[0]["status"] == "no_text"
