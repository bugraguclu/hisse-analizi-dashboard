"""Row builders for PostgreSQL-backed KAP event tests (search, content worker); the
``pg_factory`` fixture lives in tests/conftest.py."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import EventType, Severity, SourceKind
from src.db.models import Company, NormalizedEvent, RawEvent, Source


async def add_company(session: AsyncSession, ticker: str) -> Company:
    company = Company(ticker=ticker, legal_name=f"{ticker} A.Ş.", display_name=ticker, exchange="BIST")
    session.add(company)
    await session.flush()
    return company


async def kap_source(session: AsyncSession) -> Source:
    source = Source(code="kap", name="KAP", kind=SourceKind.KAP)
    session.add(source)
    await session.flush()
    return source


async def add_event(
    session: AsyncSession,
    source: Source,
    company: Company,
    *,
    url: str,
    published_at: datetime,
    title: str = "Özel Durum Açıklaması (Genel)",
    excerpt: str | None = None,
    body_text: str | None = None,
    content_json: dict[str, Any] | None = None,
) -> NormalizedEvent:
    digest = hashlib.sha256(f"{url}|{company.ticker}".encode()).hexdigest()
    raw = RawEvent(source_id=source.id, company_id=company.id, canonical_url=url, title=title, content_hash=digest)
    session.add(raw)
    await session.flush()
    event = NormalizedEvent(
        raw_event_id=raw.id,
        company_id=company.id,
        event_type=EventType.KAP_DISCLOSURE,
        title=title,
        excerpt=excerpt,
        body_text=body_text,
        content_json=content_json,
        content_fetched_at=published_at if content_json is not None else None,
        published_at=published_at,
        event_url=url,
        source_code="kap",
        severity=Severity.INFO,
        dedup_key=digest,
    )
    session.add(event)
    await session.flush()
    return event


def kap_url(index: int) -> str:
    return f"https://www.kap.org.tr/tr/Bildirim/{index}"
