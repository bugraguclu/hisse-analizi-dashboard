"""Provenance / freshness metadata attached to API payloads (``meta`` block).

Every payload that leaves the data platform should say where its data came
from and how fresh it is. The block is *additive*: existing response fields are
never renamed or removed, ``meta`` is simply merged in.

    {"meta": {"source": "tradingview", "source_url": ..., "as_of": "2026-09-22",
              "fetched_at": "2026-09-22T18:31:04+03:00", "age_seconds": 41,
              "stale": false, "delay_seconds": 900, "served_from": "store"}}

``served_from`` is ``"live"`` (fetched from the provider for this request),
``"store"`` (the persisted copy, fresh within the dataset's policy) or
``"stale"`` (persisted copy served because the provider failed / the copy is
older than its policy — ``stale`` is then ``true``). ``refreshing: true`` is added when that copy
was served because the provider is slow and its answer is still on the way: ask again shortly.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Literal

ServedFrom = Literal["live", "store", "stale"]

DATA_META_HEADER = "X-Data-Meta"


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class DataMeta:
    source: str
    fetched_at: datetime
    source_url: str | None = None
    as_of: str | None = None  # ISO date / period label the data describes
    served_from: ServedFrom = "live"
    stale: bool = False
    delay_seconds: int | None = None  # provider delay (e.g. 900 for the free TradingView feed)
    notes: list[str] = field(default_factory=list)
    refreshing: bool = False  # the newer answer is being fetched right now

    def age_seconds(self, now: datetime | None = None) -> int:
        current = _aware_utc(now) if now is not None else datetime.now(timezone.utc)
        return max(0, int((current - _aware_utc(self.fetched_at)).total_seconds()))

    def to_dict(self, now: datetime | None = None) -> dict[str, Any]:
        data = asdict(self)
        if not self.refreshing:
            del data["refreshing"]  # only sent when it says something
        data["fetched_at"] = self.fetched_at.isoformat()
        data["age_seconds"] = self.age_seconds(now)
        return data


def as_of_label(value: date | datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    if len(text) >= 10 and text[4:5] == "-" and text[7:8] == "-":
        return text[:10]
    return text


def with_meta(payload: dict[str, Any], meta: DataMeta, now: datetime | None = None) -> dict[str, Any]:
    """Return ``payload`` with the ``meta`` block merged in (existing keys untouched)."""
    return {**payload, "meta": meta.to_dict(now)}


def meta_header(meta: DataMeta, now: datetime | None = None) -> str:
    """ASCII-safe JSON for the ``X-Data-Meta`` response header (used by list endpoints)."""
    return json.dumps(meta.to_dict(now), ensure_ascii=True, separators=(",", ":"), default=str)


def apply_meta_headers(response: Any, meta: DataMeta | None, now: datetime | None = None) -> None:
    """Attach ``X-Data-Meta`` and ``X-Data-*`` provenance headers to a FastAPI/Starlette response."""
    if meta is None:
        return
    headers = response.headers
    headers[DATA_META_HEADER] = meta_header(meta, now)
    headers["X-Data-Source"] = meta.source
    headers["X-Data-Served-From"] = meta.served_from
    headers["X-Data-Stale"] = "true" if meta.stale else "false"
    if meta.as_of:
        headers["X-Data-As-Of"] = meta.as_of
    if meta.delay_seconds is not None:
        headers["X-Data-Delay-Seconds"] = str(meta.delay_seconds)
