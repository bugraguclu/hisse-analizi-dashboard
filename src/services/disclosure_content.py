"""Storing a KAP disclosure's full text (shared by ``GET /events/{id}/content`` and the
background content worker).

The content is cached on every company row of the disclosure (``content_json`` for the
display blocks, ``body_text`` as plain text incl. PDF attachment texts). ``body_text``
feeds the generated ``search_tsv`` column, so storing the content is also what makes a
disclosure's text searchable (src/services/kap_search.py).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from src.adapters.kap import DisclosureContent

MAX_BODY_TEXT = 20_000


class ContentStore(Protocol):
    async def save_content(
        self,
        event_url: str,
        content: dict[str, Any],
        body_text: str | None,
        fetched_at: datetime,
        summary: str | None = None,
    ) -> None: ...


def blocks_to_text(blocks: list[dict[str, Any]], attachments: list[dict[str, Any]] | None = None) -> str:
    """Plain-text rendition of content blocks and attachment texts (``body_text``, shown
    by simpler clients and indexed for search)."""
    parts: list[str] = []
    for block in blocks:
        if block["type"] in ("heading", "text"):
            parts.append(block["text"])
        elif block["type"] == "field":
            parts.append(f"{block['label']}: {block['value']}")
        elif block["type"] == "table":
            parts.append("\n".join(" | ".join(cell for cell in row) for row in block["rows"]))
    files = [
        f"[{attachment.get('name') or 'Ek'}]\n{attachment['text']}"
        for attachment in attachments or []
        if attachment.get("text")
    ]
    body, attached = "\n\n".join(parts), "\n\n".join(files)
    if not attached or not body:
        return (body or attached)[:MAX_BODY_TEXT]
    # A long disclosure must not push its attachments out of the (searchable) text: the
    # blocks keep at least half of the budget, the attachments get the rest.
    body = body[: max(MAX_BODY_TEXT - len(attached) - 2, MAX_BODY_TEXT // 2)]
    return f"{body}\n\n{attached}"[:MAX_BODY_TEXT]


async def store_content(repo: ContentStore, event_url: str, content: DisclosureContent, fetched_at: datetime) -> bool:
    """Cache ``content`` on the disclosure's rows; False (nothing stored) while an attachment
    failed for a passing reason, so a later view or worker cycle retries instead of keeping
    the gap forever. The caller commits."""
    if not content.attachments_settled:
        return False
    payload = content.to_json()
    await repo.save_content(
        event_url,
        payload,
        blocks_to_text(payload["blocks"], payload["attachments"]) or None,
        fetched_at,
        summary=content.summary,
    )
    return True
