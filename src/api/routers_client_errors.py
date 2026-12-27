"""Errors that visitors hit in the browser (``POST /client-errors``).

The dashboard (dashboard/src/lib/client-errors.ts) reports uncaught errors and the
crashes shown by app/error.tsx and global-error.tsx. ``client_errors`` keeps one row per
distinct error (message + top stack frame + app version; the frame names a
content-hashed chunk, so it changes with the build) and counts the repeats.
Read them with ``scripts/client_error_report.py``.

Nothing about the visitor is stored: no IP address, device key or user agent string
(only the browser family), and the page is folded to its section (``/hisse/*``). The
browser already strips quoted text, addresses, e-mails, tokens and long numbers from the
message; it is done again here because anyone can post to this endpoint.

The table stays small whatever is posted: per-client rate limit, body and field length
limits, at most CLIENT_ERROR_MAX_NEW_PER_DAY new rows a day (known errors keep counting),
and rows unseen for CLIENT_ERROR_RETENTION_DAYS are purged by the quality worker.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.price import ISTANBUL_TZ
from src.api.limiter import limiter
from src.api.routers_stats import fold_path, is_bot
from src.core.config import settings
from src.db.models import ClientError
from src.db.session import get_db

logger = structlog.get_logger(__name__)

client_errors_router = APIRouter(tags=["stats"])

DB = Annotated[AsyncSession, Depends(get_db)]

MAX_BODY_BYTES = 4096
MAX_MESSAGE_LENGTH = 300
_NEW_ERROR_LOCK = 0x636C6572  # advisory lock: the daily cap is checked by one request at a time

_FRAME = re.compile(
    r"(?:/_next/[A-Za-z0-9_./~%@()\[\]+-]{1,170}|inline):[0-9]{1,7}:[0-9]{1,7}|digest:[A-Za-z0-9_@-]{1,64}"
)
# First match wins: Edge and Opera also say "Chrome", Chrome also says "Safari".
_BROWSERS = (
    (re.compile(r"Edg(e|A|iOS)?/"), "Edge"),
    (re.compile(r"OPR/|Opera"), "Opera"),
    (re.compile(r"SamsungBrowser/"), "Samsung"),
    (re.compile(r"Firefox/|FxiOS/"), "Firefox"),
    (re.compile(r"Chrome/|CriOS/"), "Chrome"),
    (re.compile(r"Safari/"), "Safari"),
)
OTHER_BROWSER = "diger"

# Keep in step with redactMessage in dashboard/src/lib/client-errors.ts.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]+")
_URL = re.compile(r"[a-z-]{2,24}://\S+", re.I)
_QUERY = re.compile(r"\?[\w%.~\[\]-]+=[^\s\"'`)]*", re.A)
_EMAIL = re.compile(r"[^\s@\"'<>()]{1,64}@[^\s@\"'<>()]{1,255}")
_QUOTED_TEXT = re.compile(r"\"[^\"]*\"|“[^”]*”|«[^»]*»")
_QUOTED_NAME = re.compile(r"(^|\W)(['`])(.*?)\2(?!\w)", re.A)
_NAME = re.compile(r"[\w$.\[\]-]{1,40}", re.A)
_SECRET = re.compile(r"\b(bearer\s+|(?:token|api[_-]?key|secret|password|authorization)\s*[=:]\s*)\S+", re.I | re.A)
_LONG_RUN = re.compile(r"[A-Za-z0-9_+=-]{20,}")
_NUMBER = re.compile(r"\+?\d(?:[\s().:-]?\d){4,}", re.A)


def redact_message(raw: str) -> str:
    """First line of an error message without anything a visitor may have typed or been sent."""
    text = raw.strip().split("\n", 1)[0][:1000]
    text = text.encode("utf-8", "replace").decode("utf-8")  # lone surrogates cannot be stored
    text = _CONTROL.sub(" ", text)
    text = _URL.sub("<url>", text)
    text = _QUERY.sub("", text)
    text = _EMAIL.sub("<email>", text)
    text = _QUOTED_TEXT.sub('"…"', text)
    text = _QUOTED_NAME.sub(
        lambda m: m[0] if _NAME.fullmatch(m[3]) else f"{m[1]}{m[2]}…{m[2]}",
        text,
    )
    text = _SECRET.sub(r"\1<token>", text)
    text = _LONG_RUN.sub(lambda m: "<token>" if len(m[0]) >= 40 or re.search(r"[0-9]", m[0]) else m[0], text)
    text = _NUMBER.sub("<n>", text)
    return text[:MAX_MESSAGE_LENGTH].strip()


def clean_frame(raw: str) -> str:
    """Our own chunk with line and column (or the server error's digest); anything else is dropped."""
    return raw if _FRAME.fullmatch(raw) else ""


def browser_family(user_agent: str) -> str:
    return next((name for pattern, name in _BROWSERS if pattern.search(user_agent)), OTHER_BROWSER)


def error_fingerprint(message: str, frame: str, version: str) -> str:
    return hashlib.sha256("\0".join((message, frame, version)).encode()).hexdigest()[:32]


class ClientErrorIn(BaseModel):
    # boundary: the visitor saw app/error.tsx; global: the whole page was replaced (global-error.tsx)
    kind: Literal["error", "unhandledrejection", "boundary", "global"]
    message: str = Field(min_length=1, max_length=2000)
    frame: str = Field(default="", max_length=400)
    path: str = Field(default="/", max_length=512)
    version: str = Field(pattern=r"^[0-9A-Za-z.+-]{1,32}$")


async def _read_report(request: Request) -> ClientErrorIn:
    """The body, read by hand so an oversized one is refused before it is held in memory."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        # Also keeps other sites out: a cross-origin JSON post needs a CORS preflight.
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="JSON gövdesi bekleniyor.")
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="İstek gövdesi çok büyük.")
    try:
        return ClientErrorIn.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Geçersiz istek.") from exc


@client_errors_router.post("/client-errors", status_code=status.HTTP_204_NO_CONTENT, include_in_schema=False)
@limiter.limit(lambda: settings.rate_limit_client_errors)
async def record_client_error(request: Request, db: DB) -> Response:
    done = Response(status_code=status.HTTP_204_NO_CONTENT)
    user_agent = request.headers.get("user-agent")
    if user_agent is None or is_bot(user_agent):
        return done
    report = await _read_report(request)
    message = redact_message(report.message)
    if not message:
        return done
    frame = clean_frame(report.frame)
    fingerprint = error_fingerprint(message, frame, report.version)
    now = datetime.now(ISTANBUL_TZ)
    # Where it was seen last; first_seen and the fingerprinted fields never change.
    latest = {
        "kind": report.kind,
        "route": fold_path(report.path),
        "browser": browser_family(user_agent),
        "count": ClientError.count + 1,
        "last_seen": now,
    }

    known = await db.execute(
        update(ClientError)
        .where(ClientError.fingerprint == fingerprint)
        .values(latest)
        .returning(ClientError.fingerprint)
        .execution_options(synchronize_session=False)
    )
    if known.first() is None:
        await db.execute(select(func.pg_advisory_xact_lock(_NEW_ERROR_LOCK)))
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        new_today = await db.scalar(
            select(func.count()).select_from(ClientError).where(ClientError.first_seen >= midnight)
        )
        if (new_today or 0) >= settings.client_error_max_new_per_day:
            logger.warning("client_error_daily_cap", cap=settings.client_error_max_new_per_day)
            return done
        row = {
            **latest,
            "fingerprint": fingerprint,
            "message": message,
            "frame": frame,
            "app_version": report.version,
            "count": 1,
            "first_seen": now,
        }
        await db.execute(
            insert(ClientError).values(row).on_conflict_do_update(index_elements=["fingerprint"], set_=latest)
        )
        logger.warning("client_error_new", message=message, frame=frame, route=latest["route"], app_version=report.version)
    await db.commit()
    return done
