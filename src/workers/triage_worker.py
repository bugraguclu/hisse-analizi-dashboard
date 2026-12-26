"""KAP triage worker: the model reads each new disclosure and sets its importance.

Flow of a content-dependent disclosure (anything but the fixed forms in
``event_service.FIXED_FORM_SEVERITY``):

1. Ingestion stores it with the keyword rules' severity and holds its alert outbox entry
   for ``KAP_TRIAGE_HOLD_SECONDS``.
2. The content worker caches its full text (PDF attachments, scans read by the vision
   model).
3. This loop picks it up (newest first), asks the model (:mod:`src.services.kap_triage`)
   and stores the verdict on every company row; then it releases the held alerts, which
   go out with the model's severity.

If the model is down or slow, the hold simply expires and the alerts go out with the
rule severity; a later verdict that *raises* the importance still pushes to the rules it
now matches (once per rule, ``KAP_TRIAGE_LATE_ALERT_MINUTES``) and sends the outbox entry
through the notifier again for the e-mail rules. An answer out of schema
counts as an attempt (``KAP_TRIAGE_MAX_ATTEMPTS``); a provider failure (rate limit,
timeout) does not, and pauses the loop for ``KAP_TRIAGE_BUSY_SECONDS``. A disclosure the
provider refuses or times out on while it answers the next one is at fault itself: that
counts, so it cannot hold up the older ones for good.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.enums import SEVERITY_RANK, OutboxStatus
from src.core.time import utcnow
from src.db.models import EventOutbox
from src.db.repository import NormalizedEventRepository, OutboxRepository
from src.db.session import async_session_factory
from src.services.alert_service import KapEvent, enqueue_kap_alerts
from src.services.assistant.llm import LLMError, OpenAICompatibleChat, configured_model
from src.services.kap_triage import JsonChat, TriageError, TriageVerdict, triage, triage_input
from src.workers.polling_worker import sleep_or_stop

logger = structlog.get_logger(__name__)

Pause = Callable[[float], Awaitable[None]]

#: Provider failures that say nothing about the disclosure: stop at once.
_PROVIDER_DOWN = frozenset({"llm_busy", "llm_auth"})
#: This many disclosures in a row without an answer means the provider is down, not they.
MAX_UNANSWERED_IN_A_ROW = 3


@dataclass
class TriageStats:
    queued: int = 0
    triaged: int = 0
    changed: int = 0
    released: int = 0
    late_alerts: int = 0
    failed: int = 0
    busy: bool = False


def configured_triage_model() -> OpenAICompatibleChat | None:
    if not settings.kap_triage_active:
        return None
    return configured_model(
        settings.kap_triage_model,
        fallback_model=settings.kap_triage_fallback_model or None,
        timeout_seconds=settings.kap_triage_timeout_seconds,
    )


async def _requeue_alerts(session: AsyncSession, event_ids: Sequence[uuid.UUID]) -> None:
    """Process the finished outbox entries again; e-mails and pushes are unique per event."""
    await session.execute(
        update(EventOutbox)
        .where(EventOutbox.normalized_event_id.in_(event_ids), EventOutbox.status == OutboxStatus.DONE)
        .values(status=OutboxStatus.PENDING, attempts=0, available_at=func.now(), processed_at=None, last_error=None)
        .execution_options(synchronize_session=False)
    )


async def _mark_attempt(session_factory: async_sessionmaker[AsyncSession], url: str) -> None:
    async with session_factory() as session:
        await NormalizedEventRepository(session).mark_triage_attempt(url)
        await session.commit()


async def triage_disclosure(
    chat: JsonChat,
    url: str,
    *,
    session_factory: async_sessionmaker[AsyncSession] = async_session_factory,
    stats: TriageStats | None = None,
) -> TriageVerdict | None:
    """Triage one disclosure and apply the verdict (see the module docstring). Raises
    ``LLMError`` when the provider fails; returns None when the answer was unusable."""
    stats = stats or TriageStats()
    async with session_factory() as session:
        repo = NormalizedEventRepository(session)
        rows = await repo.triage_rows(url)
        content, body_text = await repo.cached_content(url)
    if not rows:
        return None
    first = rows[0]
    inp = triage_input(
        first.title,
        first.excerpt,
        [r.ticker for r in rows],
        content,
        body_text,
        companies=[r.company_name for r in rows],
    )
    try:
        verdict = await triage(chat, inp)
    except TriageError as e:
        logger.warning("kap_triage_unusable", url=url, error=str(e)[:200])
        await _mark_attempt(session_factory, url)
        stats.failed += 1
        return None

    old = first.severity
    # The severity it replaces (fixed form or keyword rules), kept for audits and evals.
    record = {**verdict.to_json(), "rule_severity": old.value}
    now = utcnow()
    async with session_factory() as session:
        await NormalizedEventRepository(session).save_triage(url, verdict.severity, record, now)
        outbox = OutboxRepository(session)
        ids = [r.id for r in rows]
        released = await outbox.release_held(ids)
        stats.released += released
        raised = SEVERITY_RANK.get(verdict.severity, 0) > SEVERITY_RANK.get(old, 0)
        recent = first.published_at >= now - timedelta(minutes=settings.kap_triage_late_alert_minutes)
        if raised and recent and not released and not await outbox.pending_for(ids):
            # The alerts already went out with the lower rule severity: push to the rules
            # the disclosure matches now (deduplicated per device and event).
            # A row without an entry was published before the alert was saved: it stays silent.
            announced = set(
                (
                    await session.execute(
                        select(EventOutbox.normalized_event_id).where(EventOutbox.normalized_event_id.in_(ids))
                    )
                ).scalars()
            )
            for row in (r for r in rows if r.id in announced):
                stats.late_alerts += await enqueue_kap_alerts(
                    session,
                    KapEvent(
                        id=row.id,
                        company_id=row.company_id,
                        ticker=row.ticker,
                        title=row.title,
                        excerpt=row.excerpt,
                        severity=verdict.severity,
                    ),
                )
            await _requeue_alerts(session, ids)
        await session.commit()
    stats.triaged += 1
    if verdict.severity != old:
        stats.changed += 1
    logger.info(
        "kap_triaged",
        url=url,
        source=verdict.source,
        severity=verdict.severity.value,
        rule_severity=old.value,
        released=released,
    )
    return verdict


async def run_triage_cycle(
    stop: asyncio.Event,
    *,
    chat: JsonChat,
    pause: Pause | None = None,
    session_factory: async_sessionmaker[AsyncSession] = async_session_factory,
) -> TriageStats:
    """Triage one batch of queued disclosures, newest first."""
    pause = pause or (lambda seconds: sleep_or_stop(stop, seconds))
    stats = TriageStats()
    async with session_factory() as session:
        urls = await NormalizedEventRepository(session).triage_queue(
            since=utcnow() - timedelta(hours=settings.kap_triage_lookback_hours),
            max_attempts=settings.kap_triage_max_attempts,
            limit=settings.kap_triage_batch_size,
        )
    stats.queued = len(urls)
    unanswered: list[str] = []
    for url in urls:
        if stop.is_set():
            break
        try:
            verdict = await triage_disclosure(chat, url, session_factory=session_factory, stats=stats)
        except LLMError as e:
            logger.warning("kap_triage_provider_failed", url=url, code=e.code, status=e.status)
            unanswered.append(url)
            if e.code in _PROVIDER_DOWN or len(unanswered) >= MAX_UNANSWERED_IN_A_ROW:
                break
            await pause(settings.kap_triage_interval_seconds)
            continue
        except Exception as e:  # noqa: BLE001 - e.g. an answer the database refuses must not stop the others
            logger.warning("kap_triage_failed", url=url, error=f"{type(e).__name__}: {e}"[:200])
            await _mark_attempt(session_factory, url)
            stats.failed += 1
            continue
        if verdict is None or verdict.source == "ai":
            for failed_url in unanswered:  # the provider does answer: these failed on their own
                await _mark_attempt(session_factory, failed_url)
            unanswered.clear()
            await pause(settings.kap_triage_interval_seconds)
    stats.busy = bool(unanswered)
    return stats


async def triage_loop(stop: asyncio.Event | None = None) -> None:
    stop = stop or asyncio.Event()
    chat = configured_triage_model()
    if chat is None:
        logger.info("kap_triage_disabled", enabled=settings.kap_triage_enabled)
        return
    logger.info("kap_triage_started", model=chat.model, hold_seconds=settings.kap_triage_hold_seconds)
    while not stop.is_set():
        try:
            stats = await run_triage_cycle(stop, chat=chat)
        except Exception as e:  # noqa: BLE001 - e.g. the database is down; try again later
            logger.warning("kap_triage_cycle_failed", error=f"{type(e).__name__}: {e}"[:300])
            await sleep_or_stop(stop, settings.kap_triage_busy_seconds)
            continue
        if stats.queued:
            logger.info("kap_triage_cycle", **vars(stats))
        if stats.busy:
            await sleep_or_stop(stop, settings.kap_triage_busy_seconds)
        elif not stats.queued:
            await sleep_or_stop(stop, settings.kap_triage_idle_seconds)
