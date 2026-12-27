"""KAP content worker: stores every recent disclosure's full text in the background.

Until now a disclosure's text (and its PDF attachments' text) was fetched from KAP only
when someone opened it (``GET /events/{id}/content``). Search over disclosure texts
(src/services/kap_search.py) needs the text up front, so this loop walks the disclosures
published in the last ``KAP_CONTENT_LOOKBACK_DAYS`` that were never cached,
newest first, and stores them exactly as a view would (src/services/disclosure_content.py).

Politeness (kap.org.tr's WAF blocks an IP for minutes after ~100 requests / 2 min, and
the KAP poller in the same process must keep working):

* after each disclosure the loop waits ``KAP_CONTENT_REQUEST_INTERVAL_SECONDS`` per KAP
  request it cost (the disclosure page + each PDF read), ≈10 requests/minute by default;
* any KAP failure — or KAP's process-wide cool-down set by another caller — ends the
  cycle and pauses the loop for ``KAP_CONTENT_BLOCK_SECONDS``.

The queue is read again before every disclosure, so one published during a backlog goes
next and its alert can still wait for the AI verdict (``KAP_TRIAGE_HOLD_SECONDS``).

Per-disclosure failures are counted on its rows (``content_attempts``): a disclosure
whose page cannot be parsed, or whose attachments keep failing, is retried at most
``KAP_CONTENT_MAX_ATTEMPTS`` times, ``KAP_CONTENT_RETRY_HOURS`` apart, so it never
blocks the newest-first queue. A KAP outage is not the disclosure's fault and does not
count. While attachments are missing the readable part is stored as ``body_text`` so the
disclosure is searchable anyway.

Scanned attachments (no text layer) are read by the vision model before the content is
stored (:func:`ocr_scanned_attachments`): one more KAP download per scan, paced like any
other request. A scan that cannot be read keeps its ``no_text`` status. Content cached by
a view before the worker got to it is not revisited.
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.adapters import kap
from src.core.config import settings
from src.core.time import utcnow
from src.db.repository import NormalizedEventRepository
from src.db.session import async_session_factory
from src.services.assistant.llm import LLMError
from src.services.disclosure_content import blocks_to_text, store_content
from src.services.pdf_ocr import configured_vision_model, read_scans
from src.workers.polling_worker import sleep_or_stop

logger = structlog.get_logger(__name__)

Fetch = Callable[[str], Awaitable[kap.DisclosureContent]]
Pause = Callable[[float], Awaitable[None]]
#: (disclosure index, content) -> (content with scans read, KAP requests it cost)
Ocr = Callable[[str, kap.DisclosureContent], Awaitable[tuple[kap.DisclosureContent, int]]]

#: Scanned attachments read per disclosure (each costs a KAP download and model calls).
MAX_OCR_ATTACHMENTS = 2
#: This many disclosures in a row without an answer means KAP is down, not the disclosures.
MAX_UNAVAILABLE_IN_A_ROW = 3

# Attachment statuses that did not download anything.
_NO_DOWNLOAD = frozenset({"unsupported", "skipped"})


@dataclass
class CycleStats:
    queued: int = 0
    stored: int = 0
    copied: int = 0
    partial: int = 0
    failed: int = 0
    blocked: bool = False


def kap_requests(content: kap.DisclosureContent) -> int:
    """Upper bound of the KAP requests one content fetch made: the page plus each PDF."""
    return 1 + sum(1 for attachment in content.attachments if attachment.get("status") not in _NO_DOWNLOAD)


async def ocr_scanned_attachments(index: str, content: kap.DisclosureContent) -> tuple[kap.DisclosureContent, int]:
    """Read the disclosure's scanned attachments with the vision model (status ``ocr``)."""
    chat = configured_vision_model()
    if chat is None or not content.attachments_settled:
        return content, 0
    attachments: list[dict[str, Any]] = []
    requests = 0
    changed = False
    for attachment in content.attachments:
        if (
            attachment.get("status") == "no_text"
            and attachment.get("id")
            and requests < MAX_OCR_ATTACHMENTS
            and not kap.cooling_down()
        ):
            requests += 1
            text = ""
            try:
                pages = await kap.fetch_scanned_pages(index, str(attachment["id"]), max_pages=settings.kap_ocr_max_pages)
                text = await read_scans(chat, pages) if pages else ""
            except (kap.KapUnavailableError, kap.AttachmentError, LLMError) as e:
                logger.info("kap_ocr_failed", index=index, error=f"{type(e).__name__}: {e}"[:200])
            logger.info("kap_ocr", index=index, chars=len(text))
            if text:
                attachment = {**attachment, "status": "ocr", "text": text}
                changed = True
        attachments.append(attachment)
    return (dataclasses.replace(content, attachments=attachments) if changed else content), requests


async def run_content_cycle(
    stop: asyncio.Event,
    *,
    fetch: Fetch = kap.fetch_disclosure_content,
    ocr: Ocr = ocr_scanned_attachments,
    pause: Pause | None = None,
    session_factory: async_sessionmaker[AsyncSession] = async_session_factory,
) -> CycleStats:
    """Fetch and store up to ``KAP_CONTENT_BATCH_SIZE`` queued disclosures (see the module docstring)."""
    pause = pause or (lambda seconds: sleep_or_stop(stop, seconds))
    stats = CycleStats()
    seen: set[str] = set()
    unavailable_in_a_row = 0

    while len(seen) < settings.kap_content_batch_size and not stop.is_set():
        url = await _next_queued(session_factory, seen)
        if url is None:
            break
        seen.add(url)
        stats.queued += 1
        async with session_factory() as session:
            repo = NormalizedEventRepository(session)
            if await repo.copy_sibling_content(url, kap.CONTENT_FORMAT_VERSION):
                await session.commit()
                stats.copied += 1
                continue

        index = kap.disclosure_id(url)
        if index is None:  # not a KAP disclosure page: nothing to fetch, ever
            await _mark_attempt(session_factory, url, attempts=settings.kap_content_max_attempts)
            stats.failed += 1
            continue
        if kap.cooling_down():
            stats.blocked = True
            break

        try:
            content = await fetch(index)
        except kap.KapUnavailableError as e:
            logger.warning("kap_content_prefetch_unavailable", index=index, error=str(e)[:200])
            unavailable_in_a_row += 1
            if kap.cooling_down() or unavailable_in_a_row >= MAX_UNAVAILABLE_IN_A_ROW:
                stats.blocked = True
                break
            # KAP answers, only not for this one: retry it later instead of holding up older ones.
            await _mark_attempt(session_factory, url, count=False)
            stats.failed += 1
            await pause(settings.kap_content_request_interval_seconds)
            continue
        except Exception as e:  # noqa: BLE001 - an unparseable disclosure must not stop the loop
            logger.warning("kap_content_prefetch_failed", index=index, error=f"{type(e).__name__}: {e}"[:200])
            await _mark_attempt(session_factory, url)
            stats.failed += 1
            await pause(settings.kap_content_request_interval_seconds)
            continue
        unavailable_in_a_row = 0
        try:
            content, scan_requests = await ocr(index, content)
            stored = await _store(session_factory, url, content)
        except Exception as e:  # noqa: BLE001 - e.g. text the database refuses: it would head the queue forever
            logger.warning("kap_content_store_failed", index=index, error=f"{type(e).__name__}: {e}"[:200])
            await _mark_attempt(session_factory, url)
            stats.failed += 1
            await pause(settings.kap_content_request_interval_seconds * kap_requests(content))
            continue
        if stored:
            stats.stored += 1
        else:
            stats.partial += 1
        if not content.attachments_settled:  # KAP failed a download: back off
            stats.blocked = True
            break
        await pause(settings.kap_content_request_interval_seconds * (kap_requests(content) + scan_requests))
    return stats


async def _store(session_factory: async_sessionmaker[AsyncSession], url: str, content: kap.DisclosureContent) -> bool:
    """Store the content; False when an attachment download failed now and only the readable
    part was kept (searchable) for a later retry of the whole disclosure."""
    async with session_factory() as session:
        repo = NormalizedEventRepository(session)
        stored = await store_content(repo, url, content, utcnow())
        if not stored:
            payload = content.to_json()
            body = blocks_to_text(payload["blocks"], payload["attachments"])
            if body:
                await repo.save_partial_body_text(url, body)
            # A download that KAP refused (WAF/5xx, now cooling down) is KAP's failure,
            # not the disclosure's: delay the retry without counting it.
            await repo.mark_content_attempt(url, utcnow(), count=not kap.cooling_down())
        await session.commit()
    return stored


async def _next_queued(session_factory: async_sessionmaker[AsyncSession], seen: set[str]) -> str | None:
    """Newest queued disclosure this cycle has not handled yet."""
    now = utcnow()
    async with session_factory() as session:
        urls = await NormalizedEventRepository(session).content_queue(
            since=now - timedelta(days=settings.kap_content_lookback_days),
            max_attempts=settings.kap_content_max_attempts,
            retry_before=now - timedelta(hours=settings.kap_content_retry_hours),
            limit=len(seen) + 1,
        )
    return next((url for url in urls if url not in seen), None)


async def _mark_attempt(
    session_factory: async_sessionmaker[AsyncSession], url: str, *, attempts: int | None = None, count: bool = True
) -> None:
    async with session_factory() as session:
        await NormalizedEventRepository(session).mark_content_attempt(url, utcnow(), attempts=attempts, count=count)
        await session.commit()


async def content_loop(stop: asyncio.Event | None = None) -> None:
    stop = stop or asyncio.Event()
    if not settings.kap_content_worker_enabled:
        logger.info("kap_content_worker_disabled")
        return
    logger.info(
        "kap_content_worker_started",
        lookback_days=settings.kap_content_lookback_days,
        interval_seconds=settings.kap_content_request_interval_seconds,
    )
    while not stop.is_set():
        try:
            stats = await run_content_cycle(stop)
        except Exception as e:  # noqa: BLE001 - e.g. the database is down; try again later
            logger.warning("kap_content_cycle_failed", error=f"{type(e).__name__}: {e}"[:300])
            await sleep_or_stop(stop, settings.kap_content_idle_seconds)
            continue
        if stats.queued:
            logger.info("kap_content_cycle", **vars(stats))
        if stats.blocked:
            await sleep_or_stop(stop, settings.kap_content_block_seconds)
        elif not stats.queued:
            await sleep_or_stop(stop, settings.kap_content_idle_seconds)
