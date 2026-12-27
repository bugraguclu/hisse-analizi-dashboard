"""Last-good-copy store for live payloads with no dedicated table (``data_snapshots``).

Implements the store-first read-through of docs/data-platform.md §4.1::

    row = await repo.get(key)
    if row and age(row) <= max_age:            -> served_from="store"
        return row_payload, meta(store)
    try:
        fresh = await fetch_live(key)           # existing adapter call
        await repo.upsert(fresh); commit
        return fresh, meta(live)                -> served_from="live"
    except MarketDataError / httpx errors:
        if row:                                 -> served_from="stale", stale=True
            return row_payload, meta(stale, notes=["Sağlayıcıya ulaşılamadı; son kayıtlı veri"])
        raise

``None``/error payloads (an adapter's own ``{"error": ..., "error_status": ...}`` soft-fail
shape) are treated exactly like a raised exception for the store: never written, and
stale-served when a copy exists. When there is no copy either, the payload is returned
as-is — the existing error contract is preserved unchanged (the caller's router still
runs it through ``src.adapters.utils.upstream_failure``).
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Awaitable, Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import asyncpg
import httpx
import structlog
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.utils import MarketDataError, upstream_failure
from src.core.latency import PRICE_COPY_MAX_AGE, REFRESHING_NOTE
from src.core.meta import DataMeta, ServedFrom, as_of_label, with_meta
from src.core.time import utcnow
from src.db.models import DataSnapshot
from src.db.repositories.platform import SnapshotRepository
from src.db.session import async_session_factory

logger = structlog.get_logger(__name__)

SessionFactory = Callable[[], Any]
AsOfResolver = Callable[[dict[str, Any]], date | datetime | str | None] | date | datetime | str | None

_STALE_NOTE = "Sağlayıcıya ulaşılamadı; son kayıtlı veri gösteriliyor."
_STORE_TIMEOUT_SECONDS = 2.0

# Exceptions that mean "the live provider failed this time" (stale-serve candidates),
# as opposed to a bug in our own code (which should crash, not be swallowed).
_UPSTREAM_ERRORS: tuple[type[BaseException], ...] = (MarketDataError, httpx.HTTPError, TimeoutError)
# asyncpg errors reach us unwrapped while connecting (server starting up, too many clients).
_DB_ERRORS: tuple[type[BaseException], ...] = (
    SQLAlchemyError,
    asyncpg.PostgresError,
    asyncpg.InterfaceError,
    OSError,
    TimeoutError,
)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def json_safe(value: Any) -> Any:
    """Recursively coerce ``value`` into JSONB-safe types.

    ``dict``/``list``/``tuple``/``set`` recurse, ``date``/``datetime`` -> ISO string,
    ``Decimal`` -> ``float``, non-finite ``float`` (NaN/Inf) -> ``None``. Everything else
    passes through unchanged.
    """
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _is_failure_payload(payload: Any) -> bool:
    """``None``, non-dict, or an adapter ``{"error": ...}`` dict — never stored."""
    if payload is None or not isinstance(payload, dict):
        return True
    return upstream_failure(payload) is not None


def _is_client_error(payload: Any) -> bool:
    failure = upstream_failure(payload)
    return failure is not None and 400 <= failure[0] < 500


def _strip_meta(payload: dict[str, Any]) -> dict[str, Any]:
    if "meta" not in payload:
        return payload
    return {k: v for k, v in payload.items() if k != "meta"}


def _resolve_as_of(resolver: AsOfResolver, payload: dict[str, Any]) -> str | None:
    if resolver is None:
        return None
    raw = resolver(payload) if callable(resolver) else resolver
    return as_of_label(raw)


def _resolve_source_url(source_url: str | None, payload: dict[str, Any]) -> str | None:
    if source_url:
        return source_url
    raw = payload.get("source_url")
    return str(raw) if isinstance(raw, str) and raw else None


def _store_meta(
    row: DataSnapshot,
    fallback_source: str,
    payload: dict[str, Any],
    *,
    source_url: str | None = None,
    as_of: AsOfResolver = None,
    delay_seconds: int | None = None,
    notes: Sequence[str] = (),
) -> DataMeta:
    return DataMeta(
        source=row.source or fallback_source,
        source_url=_resolve_source_url(source_url, payload),
        as_of=_resolve_as_of(as_of, payload),
        fetched_at=_aware_utc(row.fetched_at),
        served_from="store",
        stale=False,
        delay_seconds=delay_seconds,
        notes=list(notes),
    )


def _stale_meta(
    row: DataSnapshot,
    fallback_source: str,
    payload: dict[str, Any] | None = None,
    *,
    source_url: str | None = None,
    as_of: AsOfResolver = None,
    delay_seconds: int | None = None,
    notes: Sequence[str] = (),
) -> DataMeta:
    data = payload if payload is not None else (row.payload if isinstance(row.payload, dict) else {})
    merged_notes = [_STALE_NOTE, *(n for n in notes if n != _STALE_NOTE)]
    return DataMeta(
        source=row.source or fallback_source,
        source_url=_resolve_source_url(source_url, data),
        as_of=_resolve_as_of(as_of, data),
        fetched_at=_aware_utc(row.fetched_at),
        served_from="stale",
        stale=True,
        delay_seconds=delay_seconds,
        notes=merged_notes,
    )


def _live_meta(
    fresh: dict[str, Any],
    *,
    source: str,
    now: datetime,
    source_url: str | None = None,
    as_of: AsOfResolver = None,
    delay_seconds: int | None = None,
    notes: Sequence[str] = (),
    stale: bool = False,
) -> DataMeta:
    inner = fresh.get("meta") if isinstance(fresh.get("meta"), dict) else None
    meta_source = source
    meta_url = _resolve_source_url(source_url, fresh)
    meta_as_of = _resolve_as_of(as_of, fresh)
    meta_delay = delay_seconds
    meta_notes = list(notes)
    meta_served: ServedFrom = "stale" if stale else "live"
    meta_stale = stale
    meta_fetched = now
    if inner is not None:
        if isinstance(inner.get("source"), str) and inner["source"]:
            meta_source = inner["source"]
        if meta_url is None and isinstance(inner.get("source_url"), str) and inner["source_url"]:
            meta_url = inner["source_url"]
        if meta_as_of is None and inner.get("as_of"):
            meta_as_of = as_of_label(inner.get("as_of"))
        if meta_delay is None and isinstance(inner.get("delay_seconds"), int):
            meta_delay = inner["delay_seconds"]
        inner_notes = inner.get("notes")
        if isinstance(inner_notes, list):
            for n in inner_notes:
                if isinstance(n, str) and n not in meta_notes:
                    meta_notes.append(n)
        inner_served = inner.get("served_from")
        if inner_served in ("live", "store", "stale") and not stale:
            meta_served = inner_served
            meta_stale = bool(inner.get("stale")) or inner_served == "stale"
        raw_fetched = inner.get("fetched_at")
        if isinstance(raw_fetched, str):
            try:
                meta_fetched = _aware_utc(datetime.fromisoformat(raw_fetched))
            except ValueError:
                pass
    return DataMeta(
        source=meta_source,
        source_url=meta_url,
        as_of=meta_as_of,
        fetched_at=meta_fetched,
        served_from=meta_served,
        stale=meta_stale,
        delay_seconds=meta_delay,
        notes=meta_notes,
    )


async def _safe_rollback(session: AsyncSession) -> None:
    try:
        if hasattr(session, "rollback"):
            await session.rollback()
    except Exception:
        pass


async def _release_read_tx(session: AsyncSession) -> None:
    """Release an idle read-only transaction before awaiting slow network I/O.

    Commit, not rollback: a rollback expires the rows already read, and serving them as the
    stale copy after a failed live call would then query the database again.
    """
    try:
        if (
            hasattr(session, "in_transaction")
            and session.in_transaction()
            and not (session.new or session.dirty or session.deleted)
        ):
            await session.commit()
    except Exception:
        await _safe_rollback(session)


def _stored_usable(payload: Any, is_valid: Callable[[dict[str, Any]], bool] | None) -> bool:
    """A stored copy is served only if it would still pass the live-payload validation."""
    if not isinstance(payload, dict) or _is_failure_payload(payload):
        return False
    if is_valid is None:
        return True
    try:
        return bool(is_valid(payload))
    except Exception:
        return False


def _stored_fetched_at(meta: DataMeta, now: datetime) -> datetime:
    """When the payload was really fetched: an inner store-served copy keeps its own age."""
    fetched = meta.fetched_at
    if isinstance(fetched, datetime) and _aware_utc(fetched) <= now:
        return _aware_utc(fetched)
    return now


async def get_or_fetch(
    session: AsyncSession,
    key: str,
    fetch: Callable[[], Awaitable[dict[str, Any]]],
    *,
    kind: str,
    source: str,
    max_age: timedelta,
    ttl: timedelta | None = None,
    source_url: str | None = None,
    as_of: AsOfResolver = None,
    delay_seconds: int | None = None,
    notes: Sequence[str] = (),
    is_valid: Callable[[dict[str, Any]], bool] | None = None,
) -> tuple[dict[str, Any], DataMeta]:
    """Store-first read-through for one snapshot ``key`` (see module docstring).

    ``max_age`` decides whether the stored copy is fresh enough to skip the live fetch.
    ``ttl`` (optional) sets ``expires_at`` for informational/purge purposes only — it does
    NOT gate the stale-serve fallback, which always uses whatever copy is on file
    regardless of age (a very old copy is still better than a hard failure).
    """
    repo = SnapshotRepository(session)
    row = await repo.get(key)
    now = utcnow()
    if row is not None and not _stored_usable(row.payload, is_valid):
        logger.info("snapshot_stored_invalid_ignored", key=key, kind=kind)
        row = None

    if row is not None and (now - _aware_utc(row.fetched_at)) <= max_age:
        return row.payload, _store_meta(
            row, source, row.payload, source_url=source_url, as_of=as_of, delay_seconds=delay_seconds, notes=notes
        )

    try:
        fresh = await fetch()
    except _UPSTREAM_ERRORS as exc:
        if isinstance(exc, MarketDataError) and 400 <= exc.status_code < 500:
            raise
        if row is not None:
            logger.info("snapshot_stale_serve", key=key, kind=kind, error=str(exc))
            return row.payload, _stale_meta(
                row, source, source_url=source_url, as_of=as_of, delay_seconds=delay_seconds, notes=notes
            )
        raise

    if _is_failure_payload(fresh):
        if row is not None and not _is_client_error(fresh):
            logger.info("snapshot_stale_serve_error_payload", key=key, kind=kind)
            return row.payload, _stale_meta(
                row, source, source_url=source_url, as_of=as_of, delay_seconds=delay_seconds, notes=notes
            )
        # No fallback copy (or 4xx client error): preserve the existing error contract unchanged.
        return fresh, DataMeta(source=source, fetched_at=now, served_from="live")

    if is_valid is not None and not is_valid(fresh):
        if row is not None:
            logger.info("snapshot_stale_serve_invalid_payload", key=key, kind=kind)
            return row.payload, _stale_meta(
                row, source, source_url=source_url, as_of=as_of, delay_seconds=delay_seconds, notes=notes
            )
        clean_invalid = _strip_meta(fresh)
        return clean_invalid, _live_meta(
            fresh,
            source=source,
            now=now,
            source_url=source_url,
            as_of=as_of,
            delay_seconds=delay_seconds,
            notes=notes,
            stale=True,
        )

    clean = _strip_meta(fresh)
    expires_at = now + ttl if ttl else None
    meta = _live_meta(
        fresh,
        source=source,
        now=now,
        source_url=source_url,
        as_of=as_of,
        delay_seconds=delay_seconds,
        notes=notes,
    )
    if meta.stale:
        # The fetcher itself fell back to an older copy: serve it as stale, but never
        # re-stamp it in the store as freshly fetched.
        return clean, meta
    await repo.upsert(
        key,
        kind=kind,
        payload=json_safe(clean),
        source=meta.source,
        fetched_at=_stored_fetched_at(meta, now),
        expires_at=expires_at,
    )
    await session.commit()
    return clean, meta


async def read_through(
    key: str,
    fetch: Callable[[], Awaitable[dict[str, Any]]],
    *,
    kind: str,
    source: str,
    max_age: timedelta,
    ttl: timedelta | None = None,
    session: AsyncSession | None = None,
    session_factory: SessionFactory | None = None,
    source_url: str | None = None,
    as_of: AsOfResolver = None,
    delay_seconds: int | None = None,
    notes: Sequence[str] = (),
    is_valid: Callable[[dict[str, Any]], bool] | None = None,
    transform_stored: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    store_timeout: float = _STORE_TIMEOUT_SECONDS,
    copy_wait: float | None = None,
) -> dict[str, Any]:
    """DB-resilient store-first read-through returning ``with_meta(payload, meta)``.

    Degrades gracefully to live-only when PostgreSQL is unavailable or times out,
    never caches ``None`` / error / invalid payloads, releases read transactions
    before awaiting upstream network calls, and preserves upstream error shapes when
    neither live nor store has data.

    ``copy_wait`` (visitor requests, see ``src.core.latency``): with a stored copy at most a day
    old, wait only this long for ``fetch`` and then serve the copy as ``stale`` + ``refreshing``.
    What ``fetch`` calls must be a shared ``@cached`` adapter: its fetch goes on in the
    background, and the next request finds the result and stores it.
    """
    factory = session_factory or async_session_factory
    cached_row: tuple[dict[str, Any], datetime, str | None] | None = None
    db_ok = True

    async def _load() -> tuple[dict[str, Any], datetime, str | None] | None:
        if session is not None:
            loaded = await SnapshotRepository(session).get(key)
        else:
            async with factory() as own:
                loaded = await SnapshotRepository(own).get(key)
        if loaded is None or not isinstance(loaded.payload, dict):
            return None
        # Materialize plain values BEFORE releasing the read transaction (rollback expires ORM instances).
        return loaded.payload, _aware_utc(loaded.fetched_at), loaded.source

    try:
        cached_row = await asyncio.wait_for(_load(), timeout=store_timeout)
    except _DB_ERRORS as exc:
        db_ok = False
        if session is not None:
            await _safe_rollback(session)
        logger.debug("snapshot_read_unavailable", key=key, kind=kind, error=f"{type(exc).__name__}: {exc}"[:200])

    now = utcnow()
    if cached_row is not None and not _stored_usable(cached_row[0], is_valid):
        logger.info("snapshot_stored_invalid_ignored", key=key, kind=kind)
        cached_row = None
    if cached_row is not None:
        raw_payload, cached_fetched_at, cached_source = cached_row
        if (now - cached_fetched_at) <= max_age:
            stored_payload = transform_stored(raw_payload) if transform_stored else raw_payload
            return with_meta(
                stored_payload,
                DataMeta(
                    source=cached_source or source,
                    source_url=_resolve_source_url(source_url, stored_payload),
                    as_of=_resolve_as_of(as_of, stored_payload),
                    fetched_at=cached_fetched_at,
                    served_from="store",
                    stale=False,
                    delay_seconds=delay_seconds,
                    notes=list(notes),
                ),
                now,
            )

    if session is not None and db_ok:
        await _release_read_tx(session)

    def _stale_response(refreshing: bool = False) -> dict[str, Any]:
        assert cached_row is not None
        raw_payload, cached_fetched_at, cached_source = cached_row
        stale_now = utcnow()
        stored_payload = transform_stored(raw_payload) if transform_stored else raw_payload
        reason = REFRESHING_NOTE if refreshing else _STALE_NOTE
        merged_notes = [reason, *(n for n in notes if n != reason)]
        return with_meta(
            stored_payload,
            DataMeta(
                source=cached_source or source,
                source_url=_resolve_source_url(source_url, stored_payload),
                as_of=_resolve_as_of(as_of, stored_payload),
                fetched_at=cached_fetched_at,
                served_from="stale",
                stale=True,
                delay_seconds=delay_seconds,
                notes=merged_notes,
                refreshing=refreshing,
            ),
            stale_now,
        )

    has_recent_copy = cached_row is not None and now - cached_row[1] <= PRICE_COPY_MAX_AGE
    budget = asyncio.timeout(copy_wait if has_recent_copy else None)
    try:
        async with budget:
            fresh = await fetch()
    except _UPSTREAM_ERRORS as exc:
        if budget.expired():  # only this request stops waiting; the shared adapter fetch goes on
            if session is not None:
                await _safe_rollback(session)
            logger.info("snapshot_copy_served_early", key=key, kind=kind)
            return _stale_response(refreshing=True)
        if isinstance(exc, MarketDataError) and 400 <= exc.status_code < 500:
            raise
        if cached_row is not None:
            logger.info("snapshot_stale_serve", key=key, kind=kind, error=str(exc))
            return _stale_response()
        raise

    if _is_failure_payload(fresh):
        if cached_row is not None and not _is_client_error(fresh):
            logger.info("snapshot_stale_serve_error_payload", key=key, kind=kind)
            return _stale_response()
        return fresh

    if is_valid is not None and not is_valid(fresh):
        if cached_row is not None:
            logger.info("snapshot_stale_serve_invalid_payload", key=key, kind=kind)
            return _stale_response()
        clean_invalid = _strip_meta(fresh)
        return with_meta(
            clean_invalid,
            _live_meta(
                fresh,
                source=source,
                now=now,
                source_url=source_url,
                as_of=as_of,
                delay_seconds=delay_seconds,
                notes=notes,
                stale=True,
            ),
            now,
        )

    clean = _strip_meta(fresh)
    written_at = utcnow()
    meta = _live_meta(
        fresh,
        source=source,
        now=written_at,
        source_url=source_url,
        as_of=as_of,
        delay_seconds=delay_seconds,
        notes=notes,
    )

    if db_ok and not meta.stale:
        expires_at = written_at + ttl if ttl else None
        safe_payload = json_safe(clean)
        stored_at = _stored_fetched_at(meta, written_at)

        async def _save() -> None:
            if session is not None:
                await SnapshotRepository(session).upsert(
                    key,
                    kind=kind,
                    payload=safe_payload,
                    source=meta.source,
                    fetched_at=stored_at,
                    expires_at=expires_at,
                )
                await session.commit()
                return
            async with factory() as own:
                await SnapshotRepository(own).upsert(
                    key,
                    kind=kind,
                    payload=safe_payload,
                    source=meta.source,
                    fetched_at=stored_at,
                    expires_at=expires_at,
                )
                await own.commit()

        try:
            await asyncio.wait_for(_save(), timeout=store_timeout)
        except _DB_ERRORS as exc:
            if session is not None:
                await _safe_rollback(session)
            logger.warning("snapshot_write_failed", key=key, kind=kind, error=f"{type(exc).__name__}: {exc}"[:200])

    return with_meta(clean, meta, written_at)


async def put(
    session: AsyncSession,
    key: str,
    payload: dict[str, Any],
    *,
    kind: str,
    source: str,
    ttl: timedelta | None = None,
) -> DataSnapshot:
    """Force-write the store without a read-through fetch (e.g. a worker priming a key).

    Raises ``ValueError`` for a ``None``/error-shaped payload — those are never stored
    (see module docstring); callers that already checked should not hit this.
    """
    if _is_failure_payload(payload):
        raise ValueError("failure payloads (None / {'error': ...}) are never stored")
    now = utcnow()
    expires_at = now + ttl if ttl else None
    row = await SnapshotRepository(session).upsert(
        key, kind=kind, payload=json_safe(_strip_meta(payload)), source=source, fetched_at=now, expires_at=expires_at
    )
    await session.commit()
    return row


async def get(session: AsyncSession, key: str) -> DataSnapshot | None:
    return await SnapshotRepository(session).get(key)


async def purge_expired(session: AsyncSession, *, grace: timedelta | None = None) -> int:
    """Delete snapshots expired for longer than ``grace`` (default ``QUALITY_SNAPSHOT_PURGE_GRACE_DAYS``).

    A snapshot past ``expires_at`` is still served (flagged ``stale``) by
    :func:`get_or_fetch` — this only reclaims keys nobody has successfully refreshed in a
    long time. Commits.
    """
    from src.core.config import settings  # local: config.py is edited by every workstream

    grace = grace if grace is not None else timedelta(days=settings.quality_snapshot_purge_grace_days)
    deleted = await SnapshotRepository(session).purge_expired(before=utcnow() - grace)
    await session.commit()
    return deleted
