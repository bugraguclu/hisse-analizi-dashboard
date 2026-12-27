"""Cookieless usage counter (``POST /stats/hit``).

The dashboard sends one ``pageview`` per route change and one ``ping`` per minute
while the tab is visible. The browser identifies itself with a random id it makes
anew every day (dashboard/src/lib/usage-beacon.ts), so the server can count daily
visitors and visible minutes but cannot follow anyone from one day to the next.
Nothing else about the request (IP address, user agent, device key) is stored.

Paths are folded to their page section (``/hisse/THYAO`` → ``/hisse/*``) so the
table cannot be filled with arbitrary strings. Bots and crawlers are ignored.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.price import ISTANBUL_TZ
from src.db.models import SitePageView, SiteVisit
from src.db.session import get_db

stats_router = APIRouter(tags=["stats"])

DB = Annotated[AsyncSession, Depends(get_db)]

# First path segments of the dashboard's pages (dashboard/src/app/*).
KNOWN_SECTIONS = frozenset(
    {
        "alarmlar",
        "analiz",
        "atlas",
        "endeks",
        "events",
        "gizlilik",
        "hisse",
        "makro",
        "offline",
        "rehber",
        "sayfalarim",
        "sektor",
        "tarama",
        "teknik",
        "temel",
    }
)
OTHER_PATH = "/diger"

_BOT_UA = re.compile(r"bot|crawl|spider|slurp|headless|lighthouse|preview|monitor|curl|wget|python|httpx|bekcisi", re.I)


class HitIn(BaseModel):
    visitor: str = Field(pattern=r"^[0-9a-f]{32}$")
    kind: Literal["pageview", "ping"] = "pageview"
    path: str = Field(default="/", max_length=512)
    returning: bool = False


def fold_path(path: str) -> str:
    """Page section of a dashboard path: ``/``, ``/tarama``, ``/hisse/*`` or ``/diger``."""
    clean = path.split("?", 1)[0].split("#", 1)[0]
    segments = [segment for segment in clean.split("/") if segment]
    if not segments:
        return "/"
    section = segments[0].lower()
    if section not in KNOWN_SECTIONS:
        return OTHER_PATH
    return f"/{section}/*" if len(segments) > 1 else f"/{section}"


def is_bot(user_agent: str | None) -> bool:
    return not user_agent or bool(_BOT_UA.search(user_agent))


@stats_router.post("/stats/hit", status_code=status.HTTP_204_NO_CONTENT, include_in_schema=False)
async def record_hit(request: Request, body: HitIn, db: DB) -> Response:
    if is_bot(request.headers.get("user-agent")):
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    now = datetime.now(ISTANBUL_TZ)
    day = now.date()
    is_view = body.kind == "pageview"

    visit = insert(SiteVisit).values(
        day=day,
        visitor=body.visitor,
        is_returning=body.returning,
        pageviews=1 if is_view else 0,
        active_minutes=0 if is_view else 1,
        first_at=now,
        last_at=now,
    )
    table = SiteVisit.__table__
    if is_view:
        update = {"pageviews": table.c.pageviews + 1, "last_at": now}
    else:
        # A ping is one visible minute; never count more minutes than have passed
        # since the first hit (a page cannot inflate its own time by pinging faster).
        elapsed = func.floor(func.extract("epoch", now - table.c.first_at) / 60) + 1
        update = {"active_minutes": func.least(table.c.active_minutes + 1, elapsed), "last_at": now}
    await db.execute(visit.on_conflict_do_update(index_elements=["day", "visitor"], set_=update))

    if is_view:
        view = insert(SitePageView).values(day=day, path=fold_path(body.path), views=1)
        await db.execute(
            view.on_conflict_do_update(
                index_elements=["day", "path"], set_={"views": SitePageView.__table__.c.views + 1}
            )
        )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
