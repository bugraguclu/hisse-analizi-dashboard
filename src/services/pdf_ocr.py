"""Text of scanned KAP attachments, read by a vision model.

About one in twenty KAP disclosures with a PDF attachment carries a scan without a text
layer (``no_text``): signed "Pay Alım Satım" forms, dividend tables, responsibility
statements. The content worker hands each full-page JPEG scan
(:func:`src.adapters.kap.fetch_scanned_pages`) to ``KAP_OCR_MODEL`` and stores the result
as the attachment's text with status ``ocr``, so the drawer shows it, search finds it and
the AI triage reads it. The text is a machine transcription: clients label it as such.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Sequence
from typing import Any, Protocol

import structlog

from src.core.config import settings
from src.services.assistant.llm import OpenAICompatibleChat, configured_model

logger = structlog.get_logger(__name__)

MAX_PAGE_CHARS = 8_000
MAX_TEXT_CHARS = 30_000  # same cap as a text-layer PDF (src/adapters/kap.py)

PROMPT = (
    "Bu taranmış KAP belgesinin metnini Türkçe karakterleriyle aynen yaz. Tabloları satır satır, "
    "hücreleri | ile ayırarak yaz. İmza, kaşe ve logo gibi görselleri atla. Yorum, özet veya açıklama "
    "ekleme; okuyamadığın yeri [okunamadı] diye işaretle."
)


class VisionChat(Protocol):
    model: str

    async def complete(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        max_tokens: int = ...,
        temperature: float = ...,
        response_format: dict[str, Any] | None = ...,
    ) -> str: ...


def configured_vision_model() -> OpenAICompatibleChat | None:
    """The OCR model, or None when OCR is off (no key or empty ``KAP_OCR_MODEL``)."""
    if not settings.kap_ocr_model:
        return None
    return configured_model(settings.kap_ocr_model, timeout_seconds=settings.kap_ocr_timeout_seconds)


_FENCE_RE = re.compile(r"^```[a-z]*\n|\n```$")


def _clean(text: str) -> str:
    text = _FENCE_RE.sub("", text.strip())
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_PAGE_CHARS]


async def read_scans(chat: VisionChat, pages: Sequence[bytes]) -> str:
    """Transcription of the scanned pages, pages separated by a blank line. Raises
    ``LLMError`` when the provider fails; an empty page answer is skipped."""
    parts: list[str] = []
    for jpeg in pages:
        image = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        messages = [
            {
                "role": "user",
                "content": [{"type": "text", "text": PROMPT}, {"type": "image_url", "image_url": {"url": image}}],
            }
        ]
        text = _clean(await chat.complete(messages, max_tokens=2500, temperature=0.0))
        if text:
            parts.append(text)
    return "\n\n".join(parts)[:MAX_TEXT_CHARS]
