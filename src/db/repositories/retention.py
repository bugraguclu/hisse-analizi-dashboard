"""Bounded table retention helpers used by ``quality_worker._housekeeping``.

Each method deletes at most ``batch_size`` rows per call so table locks and query
times stay bounded under ``statement_timeout``. Callers commit per batch.
"""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import CursorResult, delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import (
    AuditLog,
    ClientError,
    EventOutbox,
    IngestionRun,
    NewsArticle,
    NormalizedEvent,
    Notification,
    RawEvent,
)


class RetentionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def purge_ingestion_runs(self, *, before: datetime, batch_size: int = 1000) -> int:
        if batch_size <= 0:
            return 0
        victims = select(IngestionRun.id).where(IngestionRun.started_at < before).limit(batch_size)
        result = await self.session.execute(delete(IngestionRun).where(IngestionRun.id.in_(victims)))
        return cast(CursorResult, result).rowcount or 0

    async def purge_news_items(self, *, before: datetime, batch_size: int = 1000) -> int:
        if batch_size <= 0:
            return 0
        # Mentions go with their article (ON DELETE CASCADE).
        victims = select(NewsArticle.id).where(NewsArticle.created_at < before).limit(batch_size)
        result = await self.session.execute(delete(NewsArticle).where(NewsArticle.id.in_(victims)))
        return cast(CursorResult, result).rowcount or 0

    async def purge_normalized_events(self, *, before: datetime, batch_size: int = 1000) -> int:
        """Delete old ``normalized_events`` not referenced by ``event_outbox`` or ``notifications``."""
        if batch_size <= 0:
            return 0
        victims = (
            select(NormalizedEvent.id)
            .where(
                NormalizedEvent.created_at < before,
                ~exists().where(EventOutbox.normalized_event_id == NormalizedEvent.id),
                ~exists().where(Notification.normalized_event_id == NormalizedEvent.id),
            )
            .limit(batch_size)
        )
        result = await self.session.execute(delete(NormalizedEvent).where(NormalizedEvent.id.in_(victims)))
        return cast(CursorResult, result).rowcount or 0

    async def purge_raw_events(self, *, before: datetime, batch_size: int = 1000) -> int:
        """Delete old ``raw_events`` not referenced by any ``normalized_events`` row."""
        if batch_size <= 0:
            return 0
        victims = (
            select(RawEvent.id)
            .where(
                RawEvent.created_at < before,
                ~exists().where(NormalizedEvent.raw_event_id == RawEvent.id),
            )
            .limit(batch_size)
        )
        result = await self.session.execute(delete(RawEvent).where(RawEvent.id.in_(victims)))
        return cast(CursorResult, result).rowcount or 0

    async def purge_audit_logs(self, *, before: datetime, batch_size: int = 1000) -> int:
        if batch_size <= 0:
            return 0
        victims = select(AuditLog.id).where(AuditLog.created_at < before).limit(batch_size)
        result = await self.session.execute(delete(AuditLog).where(AuditLog.id.in_(victims)))
        return cast(CursorResult, result).rowcount or 0

    async def purge_client_errors(self, *, before: datetime, batch_size: int = 1000) -> int:
        if batch_size <= 0:
            return 0
        victims = select(ClientError.fingerprint).where(ClientError.last_seen < before).limit(batch_size)
        result = await self.session.execute(delete(ClientError).where(ClientError.fingerprint.in_(victims)))
        return cast(CursorResult, result).rowcount or 0
