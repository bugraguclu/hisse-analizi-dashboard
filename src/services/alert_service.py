"""Alert rule evaluation: turns quotes and new KAP disclosures into push deliveries.

Deliveries are written with ``INSERT ... ON CONFLICT (device_id, dedup_key) DO
NOTHING``; the dedup key names the triggering fact, so re-running an evaluation
(worker restart, retried outbox entry) never creates a second notification:

* price crossing — ``price:<rule>:<version>:<n>`` (n = the n-th crossing since it was saved)
* daily change   — ``change:<rule>:<version>:<session date>`` (at most once per session
  for the same condition; changing the condition starts over)
* KAP disclosure — ``kap:<rule>:<normalized event id>``
* threshold moved to a new price basis — ``rebase:<rule>:<date of the last close on the old basis>``

Price rules fire on a *crossing*: a rule knows which side of the threshold the price
was on (``armed``, set from the stored quote when it is saved, otherwise on the first
evaluation) and fires only when it moves across. After a crossing the rule re-arms once
the price has moved back by ``hysteresis_pct`` (``repeat='rearm'``) or stays done
(``repeat='once'``). Prices are the stored ~15 minute delayed quotes; rules are evaluated
only during the session (plus ``CLOSING_GRACE``, because the closing price arrives after
it) and only on quotes of today's session fetched within ``ALERTS_QUOTE_MAX_AGE_SECONDS``.

A bonus/rights issue or split changes the price basis overnight: the provider's previous
close then differs from the close stored the day before. Open price thresholds are
multiplied by the same ratio and the user is told, instead of firing on a price that
nobody lost or gained (:func:`price_basis_ratio`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.enums import SEVERITY_RANK, Severity
from src.db.models import AlertDelivery, AlertRule, Company, Device, Quote
from src.db.repositories.market import MarketBarRepository

logger = structlog.get_logger(__name__)

PRICE_KINDS = ("price_above", "price_below")
QUOTE_KINDS = (*PRICE_KINDS, "change_pct")
_MAX_TITLE = 200
_MAX_BODY = 500
# The closing price is read at SESSION_FINAL_TIME; how long after it rules still run.
CLOSING_GRACE = timedelta(minutes=15)
# Rounding and small provider differences between two reads of the same close.
_BASIS_TOLERANCE = Decimal("0.03")
_DAILY_PRICE_LIMIT = Decimal("0.10")  # BIST: how far a price can move in one session

# --- Localized texts (the device's locale; Turkish fallback) -------------------------

_TEXTS: dict[str, dict[str, str]] = {
    "tr": {
        "price_above": "{ticker} {threshold} TL üstüne çıktı",
        "price_below": "{ticker} {threshold} TL altına indi",
        "change_up": "{ticker} günde %{change} yükseldi",
        "change_down": "{ticker} günde %{change} düştü",
        "price_body": "Son fiyat {price} TL · günlük {change} · 15 dk gecikmeli ({time})",
        "rebase_title": "{ticker} alarmının eşiği güncellendi",
        "rebase_body": "Sermaye artırımı veya bölünme nedeniyle hisse fiyatı yeniden belirlendi. Eşik {old} TL yerine artık {new} TL.",
        "kap_title": "{ticker} · yeni KAP bildirimi",
        "test_title": "Hisse Analizi bildirimi",
        "test_body": "Bildirimler bu cihazda çalışıyor.",
        "important": "Önemli",
    },
    "en": {
        "price_above": "{ticker} rose above {threshold} TRY",
        "price_below": "{ticker} fell below {threshold} TRY",
        "change_up": "{ticker} is up {change}% today",
        "change_down": "{ticker} is down {change}% today",
        "price_body": "Last {price} TRY · day {change} · 15 min delayed ({time})",
        "rebase_title": "{ticker} alert threshold updated",
        "rebase_body": "The share price was reset by a capital increase or split. The threshold is now {new} TRY instead of {old} TRY.",
        "kap_title": "{ticker} · new KAP disclosure",
        "test_title": "Hisse Analizi notification",
        "test_body": "Notifications work on this device.",
        "important": "Important",
    },
    "fr": {
        "price_above": "{ticker} au-dessus de {threshold} TRY",
        "price_below": "{ticker} sous {threshold} TRY",
        "change_up": "{ticker} en hausse de {change} % aujourd'hui",
        "change_down": "{ticker} en baisse de {change} % aujourd'hui",
        "price_body": "Dernier {price} TRY · jour {change} · différé de 15 min ({time})",
        "rebase_title": "Seuil de l'alerte {ticker} mis à jour",
        "rebase_body": "Le cours a été ajusté après une augmentation de capital ou une division. Le seuil est maintenant de {new} TRY au lieu de {old} TRY.",
        "kap_title": "{ticker} · nouvelle déclaration KAP",
        "test_title": "Notification Hisse Analizi",
        "test_body": "Les notifications fonctionnent sur cet appareil.",
        "important": "Important",
    },
}


def text(locale: str, key: str, **values: Any) -> str:
    table = _TEXTS.get(locale) or _TEXTS["tr"]
    return table[key].format(**values)


def format_number(value: Decimal | float | None, locale: str, digits: int = 2) -> str:
    """Locale decimal separator; missing values render as an em dash, never 0."""
    if value is None:
        return "—"
    formatted = f"{float(value):,.{digits}f}"
    if locale == "en":
        return formatted
    # tr/fr: 1.234,56 / 1 234,56
    grouped = formatted.replace(",", " " if locale == "fr" else "\u0007").replace(".", ",")
    return grouped.replace("\u0007", ".")


def format_change_percent(value: Decimal | float | None, locale: str) -> str:
    """Signed percentage as on the site: ``-%1,90``, ``-1.90%``, ``-1,90 %``; no sign for zero."""
    if value is None:
        return "—"
    rounded = round(float(value), 2)
    sign = "+" if rounded > 0 else "-" if rounded < 0 else ""
    number = format_number(abs(rounded), locale)
    if locale == "en":
        return f"{sign}{number}%"
    return f"{sign}{number} %" if locale == "fr" else f"{sign}%{number}"


def _clip(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


# --- Pure decision logic ---------------------------------------------------------------

@dataclass(frozen=True)
class PriceDecision:
    fire: bool
    armed: bool | None


def evaluate_price_rule(
    kind: str,
    threshold: Decimal,
    price: Decimal,
    *,
    armed: bool | None,
    repeat: str,
    trigger_count: int,
    hysteresis_pct: Decimal,
) -> PriceDecision:
    """Crossing detection with hysteresis (see the module docstring)."""
    above = kind == "price_above"
    condition = price >= threshold if above else price <= threshold
    if armed is None:
        # First look: remember the side, never fire just because the rule was created.
        return PriceDecision(fire=False, armed=not condition)
    if armed:
        return PriceDecision(fire=condition, armed=not condition)
    band = threshold * hysteresis_pct / Decimal(100)
    back = price <= threshold - band if above else price >= threshold + band
    may_rearm = repeat == "rearm" or trigger_count == 0
    return PriceDecision(fire=False, armed=bool(back and may_rearm))


def price_basis_ratio(stored_close: Decimal, bar_date: date, prev_close: Decimal, today: date) -> Decimal | None:
    """New/old price basis when ``prev_close`` cannot be the close stored for ``bar_date``.

    Weekdays without a stored bar (a holiday, or a missed run) widen the tolerance by the
    daily price limit, so an ordinary move is never taken for a capital increase.
    """
    if stored_close <= 0 or prev_close <= 0:
        return None
    between = (bar_date + timedelta(days=n) for n in range(1, (today - bar_date).days))
    unseen = sum(1 for day in between if day.weekday() < 5)
    tolerance = (1 + _BASIS_TOLERANCE) * (1 + _DAILY_PRICE_LIMIT) ** unseen
    ratio = prev_close / stored_close
    return ratio if ratio > tolerance or ratio < 1 / tolerance else None


def change_triggered(direction: str | None, threshold: Decimal, change_pct: Decimal) -> bool:
    if direction == "up":
        return change_pct >= threshold
    if direction == "down":
        return change_pct <= -threshold
    return abs(change_pct) >= threshold


def kap_rule_matches(min_severity: str | None, severity: Severity) -> bool:
    if not min_severity:
        return True
    wanted = Severity.__members__.get(min_severity, Severity.INFO)
    return SEVERITY_RANK.get(severity, 0) >= SEVERITY_RANK.get(wanted, 0)


# --- Delivery writes -------------------------------------------------------------------

async def enqueue_delivery(
    session: AsyncSession,
    *,
    device_id: uuid.UUID,
    rule_id: uuid.UUID | None,
    dedup_key: str,
    kind: str,
    ticker: str | None,
    title: str,
    body: str,
    url: str,
    ttl_seconds: int,
) -> uuid.UUID | None:
    """Insert a pending delivery; None when this fact was already enqueued (idempotent)."""
    stmt = (
        insert(AlertDelivery)
        .values(
            id=uuid.uuid4(),
            device_id=device_id,
            rule_id=rule_id,
            dedup_key=dedup_key[:200],
            kind=kind,
            ticker=ticker,
            title=_clip(title, _MAX_TITLE),
            body=_clip(body, _MAX_BODY),
            url=url[:500],
            ttl_seconds=ttl_seconds,
            status="pending",
            attempted_subscription_ids=[],
        )
        .on_conflict_do_nothing(constraint="uq_alert_deliveries_device_dedup")
        .returning(AlertDelivery.id)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def _istanbul(moment: datetime) -> datetime:
    from src.adapters.price import ISTANBUL_TZ

    aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)
    return aware.astimezone(ISTANBUL_TZ)


def _time_label(moment: datetime | None) -> str:
    if moment is None:
        return "—"
    return _istanbul(moment).strftime("%H:%M")


@dataclass(frozen=True)
class BasisChange:
    ratio: Decimal
    last_old_close: date


async def _basis_changes(session: AsyncSession, prev_closes: dict[str, Decimal], today: date) -> dict[str, BasisChange]:
    """The stocks whose price basis changed since their last stored close."""
    bars = await MarketBarRepository(session).last_final_bars(sorted(prev_closes), before=today)
    changes: dict[str, BasisChange] = {}
    for ticker, bar in bars.items():
        if bar.close is None:
            continue
        ratio = price_basis_ratio(Decimal(bar.close), bar.bar_date, prev_closes[ticker], today)
        if ratio is not None:
            changes[ticker] = BasisChange(ratio, bar.bar_date)
    return changes


def _rebase_key(rule: AlertRule, change: BasisChange) -> str:
    return f"rebase:{rule.id}:{change.last_old_close.isoformat()}"


async def _rebase_rule(
    session: AsyncSession, rule: AlertRule, ticker: str, locale: str, change: BasisChange
) -> bool:
    """Move an open price rule to the new basis and tell the user; False if it was edited meanwhile."""
    assert rule.threshold is not None
    old = Decimal(rule.threshold)
    new = max((old * change.ratio).quantize(Decimal("0.01")), Decimal("0.01"))
    updated = await session.execute(
        update(AlertRule)
        .where(AlertRule.id == rule.id, AlertRule.version == rule.version)
        .values(threshold=new, version=AlertRule.version + 1)
        .returning(AlertRule.id)
        .execution_options(synchronize_session=False)
    )
    if updated.scalar_one_or_none() is None:
        return False
    await enqueue_delivery(
        session,
        device_id=rule.device_id,
        rule_id=rule.id,
        dedup_key=_rebase_key(rule, change),
        kind=rule.kind,
        ticker=ticker,
        title=text(locale, "rebase_title", ticker=ticker),
        body=text(locale, "rebase_body", old=format_number(old, locale), new=format_number(new, locale)),
        url=f"/hisse/{ticker}",
        ttl_seconds=settings.push_ttl_kap_seconds,
    )
    return True


async def evaluate_quote_rules(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Evaluate price and daily-change rules against today's stored quotes; commits."""
    stats = {"rules": 0, "fired": 0, "state_changes": 0, "conflicts": 0}
    if not settings.push_enabled:
        return stats
    from src.adapters.price import SESSION_FINAL_TIME
    from src.services import market_service as ms

    now_istanbul = _istanbul(now)
    today = now_istanbul.date()
    session_open = datetime.combine(today, ms.session_open_time(), tzinfo=now_istanbul.tzinfo)
    session_end = datetime.combine(today, SESSION_FINAL_TIME, tzinfo=now_istanbul.tzinfo) + CLOSING_GRACE
    if not ms.is_weekday(today) or not session_open <= now_istanbul < session_end:
        return stats
    fresh_after = now_istanbul - timedelta(seconds=settings.alerts_quote_max_age_seconds)
    rows = (
        await session.execute(
            select(
                AlertRule, Company.ticker, Device.locale, Quote.last, Quote.prev_close, Quote.change_pct,
                Quote.quote_time, Quote.fetched_at,
            )
            .join(Company, Company.id == AlertRule.company_id)
            .join(Device, Device.id == AlertRule.device_id)
            .join(Quote, Quote.symbol == Company.ticker)
            .where(
                AlertRule.enabled.is_(True),
                AlertRule.kind.in_(QUOTE_KINDS),
                Quote.session_date == today,
                Quote.fetched_at >= fresh_after,
                Quote.last.is_not(None),
            )
        )
    ).all()

    def on_old_basis(rule: AlertRule) -> bool:
        """A threshold saved after today's open was chosen with the new price in view."""
        spent = rule.repeat == "once" and rule.trigger_count > 0
        return rule.kind in PRICE_KINDS and not spent and _istanbul(rule.updated_at) < session_open

    candidates = {row[0].id: row for row in rows if row.prev_close and on_old_basis(row[0])}
    changes = await _basis_changes(session, {r.ticker: Decimal(r.prev_close) for r in candidates.values()}, today)
    to_rebase = {rid: changes[row.ticker] for rid, row in candidates.items() if row.ticker in changes}
    if to_rebase:
        keys = [_rebase_key(candidates[rid][0], change) for rid, change in to_rebase.items()]
        query = select(AlertDelivery.rule_id).where(AlertDelivery.dedup_key.in_(keys))
        for rid in (await session.execute(query)).scalars():
            to_rebase.pop(rid, None)

    for rule, ticker, locale, last, _prev_close, change_pct, quote_time, fetched_at in rows:
        stats["rules"] += 1
        if rule.id in to_rebase:
            rebased = await _rebase_rule(session, rule, ticker, locale, to_rebase[rule.id])
            stats["state_changes" if rebased else "conflicts"] += 1
            continue
        price = Decimal(last)
        values: dict[str, Any] = {"armed": rule.armed}
        fire = False
        dedup = ""
        title = ""
        if rule.kind in PRICE_KINDS and rule.threshold is not None:
            decision = evaluate_price_rule(
                rule.kind,
                Decimal(rule.threshold),
                price,
                armed=rule.armed,
                repeat=rule.repeat,
                trigger_count=rule.trigger_count,
                hysteresis_pct=Decimal(rule.hysteresis_pct),
            )
            values["armed"] = decision.armed
            if decision.fire:
                fire = True
                # Saving a rule again resets trigger_count, so the version keeps the key unique.
                dedup = f"price:{rule.id}:{rule.version}:{rule.trigger_count + 1}"
                title = text(locale, rule.kind, ticker=ticker, threshold=format_number(rule.threshold, locale))
        elif rule.kind == "change_pct" and rule.threshold is not None and change_pct is not None:
            change = Decimal(change_pct)
            already_today = rule.last_triggered_at is not None and _istanbul(rule.last_triggered_at).date() == today
            if not already_today and change_triggered(rule.direction, Decimal(rule.threshold), change):
                fire = True
                dedup = f"change:{rule.id}:{rule.version}:{today.isoformat()}"
                key = "change_up" if change >= 0 else "change_down"
                title = text(locale, key, ticker=ticker, change=format_number(abs(change), locale))

        if not fire and values["armed"] == rule.armed:
            continue
        if fire:
            values.update(trigger_count=AlertRule.trigger_count + 1, last_triggered_at=now_istanbul)
        # Guard on version: a concurrent user edit wins and is evaluated next minute.
        updated = await session.execute(
            update(AlertRule)
            .where(AlertRule.id == rule.id, AlertRule.version == rule.version)
            .values(**values)
            .returning(AlertRule.id)
            .execution_options(synchronize_session=False)
        )
        if updated.scalar_one_or_none() is None:
            stats["conflicts"] += 1
            continue
        if not fire:
            stats["state_changes"] += 1
            continue
        body = text(
            locale,
            "price_body",
            price=format_number(price, locale),
            change=format_change_percent(change_pct, locale),
            time=_time_label(quote_time or fetched_at),
        )
        created = await enqueue_delivery(
            session,
            device_id=rule.device_id,
            rule_id=rule.id,
            dedup_key=dedup,
            kind=rule.kind,
            ticker=ticker,
            title=title,
            body=body,
            url=f"/hisse/{ticker}",
            ttl_seconds=settings.push_ttl_price_seconds,
        )
        if created is not None:
            stats["fired"] += 1
    await session.commit()
    return stats


@dataclass(frozen=True)
class KapEvent:
    id: uuid.UUID
    company_id: uuid.UUID
    ticker: str
    title: str | None
    excerpt: str | None
    severity: Severity


async def enqueue_kap_alerts(session: AsyncSession, event: KapEvent) -> int:
    """Create deliveries for every enabled KAP rule matching this event (no commit)."""
    if not settings.push_enabled:
        return 0
    rows = (
        await session.execute(
            select(AlertRule.id, AlertRule.device_id, AlertRule.min_severity, Device.locale)
            .join(Device, Device.id == AlertRule.device_id)
            .where(AlertRule.company_id == event.company_id, AlertRule.kind == "kap", AlertRule.enabled.is_(True))
        )
    ).all()
    created = 0
    for rule_id, device_id, min_severity, locale in rows:
        if not kap_rule_matches(min_severity, event.severity):
            continue
        headline = (event.title or "").strip() or "—"
        if event.severity == Severity.HIGH:
            headline = f"{text(locale, 'important')}: {headline}"
        summary = (event.excerpt or "").strip()
        body = headline if not summary or summary.casefold() == headline.casefold() else f"{headline} — {summary}"
        delivery = await enqueue_delivery(
            session,
            device_id=device_id,
            rule_id=rule_id,
            dedup_key=f"kap:{rule_id}:{event.id}",
            kind="kap",
            ticker=event.ticker,
            title=text(locale, "kap_title", ticker=event.ticker),
            body=body,
            url=f"/events?ticker={event.ticker}&event={event.id}",
            ttl_seconds=settings.push_ttl_kap_seconds,
        )
        if delivery is not None:
            created += 1
    return created
