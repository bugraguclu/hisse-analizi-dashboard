"""Alert rule evaluation: turns quotes and new KAP disclosures into push deliveries.

Deliveries are written with ``INSERT ... ON CONFLICT (device_id, dedup_key) DO
NOTHING``; the dedup key names the triggering fact, so re-running an evaluation
(worker restart, retried outbox entry) never creates a second notification:

* price crossing — ``price:<rule>:<version>:<n>`` (n = the n-th crossing since it was saved)
* daily change   — ``change:<rule>:<version>:<session date>`` (at most once per session
  for the same condition; changing the condition starts over)
* KAP disclosure — ``kap:<normalized event id>`` (one notification per device, however
  many of its rules match)
* threshold rescaled after a split — ``adjust:<rule>:<session date>``

Price rules fire on a *crossing*. Saving a rule records which side of the threshold the
last stored quote is on (``armed``, :func:`initial_armed`), so a rule set in the evening
also fires when the next session opens beyond the threshold; without a stored quote the
first evaluation decides. A rule that starts beyond its threshold waits until the price
comes back. After it fired, a rule re-arms once the price has moved back by
``hysteresis_pct`` (``repeat='rearm'``) or stays done (``repeat='once'``).

Prices are the stored ~15 minute delayed quotes. Rules are evaluated from the opening
auction until shortly after the closing price arrived, and only on quotes of today's
session fetched within ``ALERTS_QUOTE_MAX_AGE_SECONDS``. A threshold touched between two
quotes is found through the session's high / low (:func:`_touched`). On the first session
after a split or capital increase the thresholds are rescaled with the price
(:func:`rescale_thresholds`) instead of firing on the new price basis.

Everything that fires is recorded in ``alert_deliveries``, which the site also lists;
without VAPID keys the row is written as ``skipped`` and only shown there.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.enums import SEVERITY_RANK, Severity
from src.db.models import AlertDelivery, AlertRule, Company, Device, PriceBar, Quote

logger = structlog.get_logger(__name__)

PRICE_KINDS = ("price_above", "price_below")
QUOTE_KINDS = (*PRICE_KINDS, "change_pct")
_MAX_TITLE = 200
_MAX_BODY = 500
# The closing price arrives with the run after SESSION_FINAL_TIME; a worker that starts
# later in the evening must not wake anybody up with it.
_CLOSING_GRACE = timedelta(hours=1)
# A stored close and today's reference price describe the same closing price: a larger
# difference means the price basis changed (split, rights or bonus issue).
_BASIS_TOLERANCE = Decimal("0.02")
_INDEX_TOLERANCE = Decimal("0.005")
_REFERENCE_INDEX = "XU100"

# --- Localized texts (the device's locale; Turkish fallback) -------------------------

_TEXTS: dict[str, dict[str, str]] = {
    "tr": {
        "price_above": "{ticker} {threshold} TL üstüne çıktı",
        "price_below": "{ticker} {threshold} TL altına indi",
        "change_up": "{ticker} günde %{change} yükseldi",
        "change_down": "{ticker} günde %{change} düştü",
        "price_body": "Son fiyat {price} TL · günlük {change} · 15 dk gecikmeli ({time})",
        "touch_body": "Gün içinde {extreme} TL görüldü · son fiyat {price} TL · 15 dk gecikmeli ({time})",
        "adjusted_title": "{ticker} alarmının eşiği güncellendi",
        "adjusted_body": "Bölünme veya sermaye artırımı fiyatı değiştirdi. Yeni eşik {new} TL (önceki {old} TL).",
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
        "touch_body": "Traded at {extreme} TRY today · last {price} TRY · 15 min delayed ({time})",
        "adjusted_title": "{ticker} alert threshold updated",
        "adjusted_body": "A split or capital increase changed the price. New threshold {new} TRY (was {old} TRY).",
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
        "touch_body": "{extreme} TRY atteint en séance · dernier {price} TRY · différé de 15 min ({time})",
        "adjusted_title": "Seuil de l'alerte {ticker} mis à jour",
        "adjusted_body": "Une division ou une augmentation de capital a modifié le cours. Nouveau seuil {new} TRY (ancien {old} TRY).",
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


def format_change(value: Decimal | float | None, locale: str) -> str:
    """Signed percentage as the site writes it: ``+%2,50`` (tr), ``+2.50%`` (en), ``+2,50 %`` (fr)."""
    if value is None:
        return "—"
    number = format_number(abs(float(value)), locale)
    sign = "" if not float(f"{float(value):.2f}") else "+" if value > 0 else "-"
    return f"{sign}%{number}" if locale not in ("en", "fr") else f"{sign}{number}{'%' if locale == 'en' else ' %'}"


def _clip(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


# --- Pure decision logic ---------------------------------------------------------------

@dataclass(frozen=True)
class PriceDecision:
    fire: bool
    armed: bool | None


def beyond(kind: str, threshold: Decimal, price: Decimal) -> bool:
    """Whether the price is at or past the threshold in the rule's direction."""
    return price >= threshold if kind == "price_above" else price <= threshold


def initial_armed(kind: str, threshold: Decimal | None, last: Decimal | None) -> bool | None:
    """The state a rule is saved with; None when no quote is stored yet."""
    if kind not in PRICE_KINDS or threshold is None or last is None:
        return None
    return not beyond(kind, threshold, last)


def evaluate_price_rule(
    kind: str,
    threshold: Decimal,
    price: Decimal,
    *,
    armed: bool | None,
    repeat: str,
    trigger_count: int,
    hysteresis_pct: Decimal,
    touched: bool = False,
) -> PriceDecision:
    """Crossing detection with hysteresis (see the module docstring)."""
    condition = beyond(kind, threshold, price)
    if armed is None:
        # First look: remember the side, never fire just because the rule was created.
        return PriceDecision(fire=False, armed=not condition)
    if armed:
        fire = condition or touched
        return PriceDecision(fire=fire, armed=not fire)
    if trigger_count == 0:  # has not notified yet: any return arms it, there is no repetition to damp
        return PriceDecision(fire=False, armed=not condition)
    if repeat != "rearm":
        return PriceDecision(fire=False, armed=False)
    band = threshold * hysteresis_pct / Decimal(100)
    back = price <= threshold - band if kind == "price_above" else price >= threshold + band
    return PriceDecision(fire=False, armed=back)


@dataclass(frozen=True)
class SessionRange:
    """High and low of a symbol's session as of one evaluation."""

    session: date
    high: Decimal | None
    low: Decimal | None
    fetched_at: datetime


# Last evaluated range per symbol. Process memory on purpose: after a restart only a touch
# that no quote showed, on a rule changed the same day, can be missed.
_ranges: dict[str, SessionRange] = {}


def _touched(
    kind: str,
    threshold: Decimal,
    current: SessionRange,
    previous: SessionRange | None,
    *,
    rule_since: datetime,
    session_start: datetime,
) -> bool:
    """The threshold was traded after the rule took its current state, though no quote showed it."""
    extreme = current.high if kind == "price_above" else current.low
    if extreme is None or not beyond(kind, threshold, extreme):
        return False
    if rule_since < session_start:
        return True
    if previous is None or previous.session != current.session or previous.fetched_at < rule_since:
        return False
    before = previous.high if kind == "price_above" else previous.low
    return before is not None and not beyond(kind, threshold, before)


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
    """Insert a delivery; None when this fact was already enqueued (idempotent).

    Without VAPID keys nothing is sent: the row is ``skipped`` at once and only listed on the site.
    """
    sendable = settings.push_enabled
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
            status="pending" if sendable else "skipped",
            last_error=None if sendable else "push is not configured",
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


def evaluation_window(now_istanbul: datetime) -> tuple[datetime, datetime] | None:
    """Opening auction … an hour after the session became final (the closing price); None at weekends."""
    from src.adapters.price import SESSION_FINAL_TIME
    from src.services import market_service as ms

    day = now_istanbul.date()
    if not ms.is_weekday(day):
        return None

    def at(moment: time) -> datetime:
        return datetime.combine(day, moment, tzinfo=now_istanbul.tzinfo)

    return at(ms.session_open_time()), at(SESSION_FINAL_TIME) + _CLOSING_GRACE


async def rescale_thresholds(session: AsyncSession, now_istanbul: datetime, session_start: datetime, fresh_after: datetime) -> int:
    """Move price thresholds to the new price basis after a split or capital increase (no commit).

    TradingView restates the previous close on the first session of the new basis while the
    stored bar still holds the old one, so their ratio is the factor. BIST 100 must agree with
    its own stored bar of the same day, otherwise a session is missing in the archive and the
    ratio would be an ordinary price move. Rules saved today already use the new basis, and a
    rescaled rule counts as saved today: nothing is rescaled twice.
    """
    today = now_istanbul.date()
    quotes = {
        symbol: (company_id, Decimal(prev_close))
        for symbol, company_id, prev_close in (
            await session.execute(
                select(Quote.symbol, Company.id, Quote.prev_close)
                .outerjoin(Company, Company.ticker == Quote.symbol)
                .where(
                    Quote.session_date == today,
                    Quote.fetched_at >= fresh_after,
                    Quote.prev_close > 0,
                    or_(
                        Quote.symbol == _REFERENCE_INDEX,
                        Company.id.in_(
                            select(AlertRule.company_id).where(AlertRule.kind.in_(PRICE_KINDS), AlertRule.updated_at < session_start)
                        ),
                    ),
                )
            )
        ).all()
    }
    if _REFERENCE_INDEX not in quotes or len(quotes) < 2:
        return 0
    bars = {
        symbol: (bar_date, Decimal(close))
        for symbol, bar_date, close in (
            await session.execute(
                select(PriceBar.symbol, PriceBar.bar_date, PriceBar.close)
                .distinct(PriceBar.symbol)
                .where(
                    PriceBar.symbol.in_(list(quotes)),
                    PriceBar.interval == "1d",
                    PriceBar.is_final.is_(True),
                    PriceBar.close > 0,
                    PriceBar.bar_date < today,
                    PriceBar.bar_date >= today - timedelta(days=14),
                )
                .order_by(PriceBar.symbol, PriceBar.bar_date.desc())
            )
        ).all()
    }
    index_bar = bars.get(_REFERENCE_INDEX)
    if index_bar is None or abs(quotes[_REFERENCE_INDEX][1] / index_bar[1] - 1) > _INDEX_TOLERANCE:
        return 0

    rescaled = 0
    for symbol, (company_id, prev_close) in quotes.items():
        bar = bars.get(symbol)
        if company_id is None or bar is None or bar[0] != index_bar[0]:
            continue
        factor = prev_close / bar[1]
        if abs(factor - 1) <= _BASIS_TOLERANCE:
            continue
        rows = (
            await session.execute(
                select(AlertRule, Device.locale)
                .join(Device, Device.id == AlertRule.device_id)
                .where(
                    AlertRule.company_id == company_id,
                    AlertRule.kind.in_(PRICE_KINDS),
                    AlertRule.threshold.is_not(None),
                    AlertRule.updated_at < session_start,
                )
            )
        ).all()
        for rule, locale in rows:
            old = Decimal(rule.threshold)
            new = max(Decimal("0.01"), round(old * factor, 2))
            updated = await session.execute(
                update(AlertRule)
                .where(AlertRule.id == rule.id, AlertRule.version == rule.version)
                # The evaluation's own clock, not the database's: it is what marks the rule as done today.
                .values(threshold=new, version=AlertRule.version + 1, updated_at=now_istanbul)
                .returning(AlertRule.id)
                .execution_options(synchronize_session=False)
            )
            if updated.scalar_one_or_none() is None:
                continue
            rescaled += 1
            if not rule.enabled or (rule.repeat == "once" and rule.trigger_count > 0):
                continue  # will not notify anyway: correct the number quietly
            await enqueue_delivery(
                session,
                device_id=rule.device_id,
                rule_id=rule.id,
                dedup_key=f"adjust:{rule.id}:{today.isoformat()}",
                kind="adjusted",
                ticker=symbol,
                title=text(locale, "adjusted_title", ticker=symbol),
                body=text(locale, "adjusted_body", old=format_number(old, locale), new=format_number(new, locale)),
                url="/alarmlar",
                ttl_seconds=settings.push_ttl_kap_seconds,
            )
    if rescaled:
        logger.info("alert_thresholds_rescaled", rules=rescaled)
    return rescaled


async def evaluate_quote_rules(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Evaluate price and daily-change rules against today's stored quotes; commits."""
    stats = {"rules": 0, "fired": 0, "state_changes": 0, "conflicts": 0}
    now_istanbul = _istanbul(now)
    window = evaluation_window(now_istanbul)
    if window is None or not window[0] <= now_istanbul < window[1]:
        return stats
    session_start = window[0]
    today = now_istanbul.date()
    fresh_after = now_istanbul - timedelta(seconds=settings.alerts_quote_max_age_seconds)
    if await rescale_thresholds(session, now_istanbul, session_start, fresh_after):
        await session.commit()
        session.expire_all()
    rows = (
        await session.execute(
            select(
                AlertRule,
                Company.ticker,
                Device.locale,
                Quote.last,
                Quote.change_pct,
                Quote.quote_time,
                Quote.fetched_at,
                Quote.high,
                Quote.low,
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

    seen = dict(_ranges)
    for rule, ticker, locale, last, change_pct, quote_time, fetched_at, high, low in rows:
        stats["rules"] += 1
        current = SessionRange(today, high, low, fetched_at)
        _ranges[ticker] = current
        price = Decimal(last)
        values: dict[str, Any] = {"armed": rule.armed, "updated_at": now_istanbul}
        fire = False
        dedup = ""
        title = ""
        touched_only = False
        if rule.kind in PRICE_KINDS and rule.threshold is not None:
            threshold = Decimal(rule.threshold)
            touched = _touched(
                rule.kind, threshold, current, seen.get(ticker), rule_since=rule.updated_at, session_start=session_start
            )
            decision = evaluate_price_rule(
                rule.kind,
                threshold,
                price,
                armed=rule.armed,
                repeat=rule.repeat,
                trigger_count=rule.trigger_count,
                hysteresis_pct=Decimal(rule.hysteresis_pct),
                touched=touched,
            )
            touched_only = decision.fire and not beyond(rule.kind, threshold, price)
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
            "touch_body" if touched_only else "price_body",
            price=format_number(price, locale),
            change=format_change(change_pct, locale),
            extreme=format_number(high if rule.kind == "price_above" else low, locale),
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
    rows = (
        await session.execute(
            select(AlertRule.id, AlertRule.device_id, AlertRule.min_severity, Device.locale)
            .join(Device, Device.id == AlertRule.device_id)
            .where(AlertRule.company_id == event.company_id, AlertRule.kind == "kap", AlertRule.enabled.is_(True))
            .order_by(AlertRule.created_at)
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
            dedup_key=f"kap:{event.id}",
            kind="kap",
            ticker=event.ticker,
            title=text(locale, "kap_title", ticker=event.ticker),
            body=body,
            url=f"/events?ticker={event.ticker}&event={event.id}",
            ttl_seconds=settings.push_ttl_kap_seconds,
        )
        if delivery is not None:
            created += 1
            await session.execute(
                update(AlertRule)
                .where(AlertRule.id == rule_id)
                # updated_at stays the time the user saved the rule: the KAP poller skips what was
                # published before it, so moving it here would silence the next disclosures.
                .values(
                    trigger_count=AlertRule.trigger_count + 1, last_triggered_at=func.now(), updated_at=AlertRule.updated_at
                )
                .execution_options(synchronize_session=False)
            )
    return created
