"""OutboxRepository.purge_processed deletes in bounded batches (statement_timeout safe)."""

from __future__ import annotations

from datetime import timedelta

from src.core.enums import EventType, OutboxStatus, SourceKind
from src.core.time import utcnow
from src.db.models import Company, EventOutbox, NormalizedEvent, RawEvent, Source
from src.db.repository import OutboxRepository


async def test_purge_processed_deletes_every_old_done_row_in_batches(pg_session):
    old = utcnow() - timedelta(days=90)
    company = Company(ticker="THYAO", legal_name="THY", display_name="THY", tracking_tier="core")
    source = Source(code="kap", name="KAP", kind=SourceKind.KAP)
    pg_session.add_all([company, source])
    await pg_session.flush()

    outbox: list[EventOutbox] = []
    for i in range(5):
        raw = RawEvent(source_id=source.id, company_id=company.id, content_hash=f"h{i}", fetched_at=old, created_at=old)
        pg_session.add(raw)
        await pg_session.flush()
        norm = NormalizedEvent(
            raw_event_id=raw.id,
            company_id=company.id,
            event_type=EventType.KAP_DISCLOSURE,
            published_at=old,
            source_code="kap",
            dedup_key=f"d{i}",
            created_at=old,
        )
        pg_session.add(norm)
        await pg_session.flush()
        outbox.append(EventOutbox(normalized_event_id=norm.id, created_at=old, status=OutboxStatus.DONE, processed_at=old))
    # A recent DONE row stays.
    outbox[-1].processed_at = utcnow()
    pg_session.add_all(outbox)
    await pg_session.commit()

    deleted = await OutboxRepository(pg_session).purge_processed(30, batch_size=2)
    await pg_session.commit()
    assert deleted == 4
