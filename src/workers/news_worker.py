"""Haber toplama worker'ı (Faz 2).

Her NEWS_POLL_INTERVAL_SECONDS'ta (varsayılan 15 dk, ±%10 jitter) çekirdek (BIST 100)
şirketlerin tümü ve evrenin geri kalanından sırayla NEWS_UNIVERSE_BATCH_SIZE şirket için
Google News RSS'i tarar; yeni haberleri dedup ile kaydeder. Bir şirket bu süreçte ilk kez
taranırken son 30 gün, sonraki turlarda son ``_REFRESH_DAYS`` gün istenir.
Eş zamanlılık NEWS_FETCH_CONCURRENCY ile, tek
şirket süresi ``_COMPANY_TIMEOUT`` ile sınırlıdır. Tüm tur başarısız olursa
(ör. veritabanı erişilemez) 1 dakikadan başlayıp aralığa kadar büyüyen
geri çekilmeyle yeniden denenir. İptal (shutdown) temiz biçimde yayılır.
"""

from __future__ import annotations

import asyncio
import random
import re

import structlog
from sqlalchemy import select

from src.adapters.news import NewsRateLimited, company_short_name, fold
from src.core.config import settings
from src.db.models import Company
from src.db.session import async_session_factory
from src.services import news_service
from src.services.ingestion import run_job, source_lock

logger = structlog.get_logger(__name__)

JOB_NEWS = "news"
_COMPANY_TIMEOUT = 120.0
_MIN_BACKOFF = 60.0
_JITTER = 0.1
_BACKFILL_DAYS = 30
_REFRESH_DAYS = 3  # worker'ın 3 günden kısa kesintileri boşluk bırakmaz; daha uzunu yeniden başlatmada 30 günle kapanır

_polled: set[str] = set()  # bu süreçte en az bir kez başarıyla taranan şirketler
_universe_cursor = 0


def take_universe_batch(tickers: list[str], size: int) -> list[str]:
    """Evrenin sıradaki ``size`` şirketi; her tur kaldığı yerden sürer ve sona gelince başa döner."""
    global _universe_cursor
    if size <= 0 or not tickers:
        return []
    start = _universe_cursor % len(tickers)
    batch = (tickers[start:] + tickers[:start])[: min(size, len(tickers))]
    _universe_cursor = (start + len(batch)) % len(tickers)
    return batch


def exclusion_names(companies: list[tuple[str, str]]) -> dict[str, list[str]]:
    """``{ticker: [longer names of OTHER companies that contain this company's name]}``.

    AKSA ("Aksa") → ["Aksa Enerji"], so Aksa Enerji headlines are not stored for AKSA.
    """
    folded = {ticker: fold(company_short_name(name)).strip() for ticker, name in companies}
    result: dict[str, list[str]] = {}
    for ticker, name in companies:
        own = folded[ticker]
        if not own:
            continue
        pattern = re.compile(rf"(?<![a-z0-9]){re.escape(own)}(?![a-z0-9])")
        result[ticker] = [
            other_name
            for other_ticker, other_name in companies
            if other_ticker != ticker and folded[other_ticker] != own and pattern.search(folded[other_ticker])
        ]
    return result


async def _poll_once() -> int:
    async with source_lock(JOB_NEWS) as acquired:
        if not acquired:
            logger.info("news_poll_skipped_locked")
            return 0
        async with run_job(JOB_NEWS, scope="core") as run:
            async with async_session_factory() as session:
                active = list(
                    (
                        await session.execute(
                            select(Company).where(Company.is_active.is_(True)).order_by(Company.ticker)
                        )
                    )
                    .scalars()
                    .all()
                )
            # Çekirdek (BIST 100) her tur; evrenin geri kalanı (~500 şirket) küçük dilimlerle sırayla taranır.
            companies = [c for c in active if c.tracking_tier == "core"]
            rest = {str(c.ticker): c for c in active if c.tracking_tier != "core"}
            companies += [rest[t] for t in take_universe_batch(sorted(rest), settings.news_universe_batch_size)]
            excluded = exclusion_names([(str(c.ticker), str(c.display_name or c.ticker)) for c in active])

            sem = asyncio.Semaphore(max(1, settings.news_fetch_concurrency))
            counts: list[int] = []
            failures: dict[str, str] = {}
            limited: list[float | None] = []  # Google News 429'da ısrar ediyor: kalan şirketler bu tur atlanır

            async def _one(company: Company) -> None:
                ticker = str(company.ticker)
                if limited:
                    return
                async with sem:
                    if limited:
                        return
                    try:
                        async with async_session_factory() as session:
                            # Company nesnesini bu session'a bağla
                            attached = await session.get(Company, company.id)
                            if attached is not None:
                                days = _REFRESH_DAYS if ticker in _polled else _BACKFILL_DAYS
                                added = await asyncio.wait_for(
                                    news_service.ingest_for_company(
                                        session, attached, excluded.get(ticker, []), days=days
                                    ),
                                    timeout=_COMPANY_TIMEOUT,
                                )
                                _polled.add(ticker)
                                counts.append(added)
                    except asyncio.CancelledError:
                        raise
                    except NewsRateLimited as e:
                        limited.append(e.retry_after)
                    except Exception as e:
                        error_text = f"{type(e).__name__}: {e}"[:300]
                        failures[ticker] = error_text
                        logger.warning("news_poll_company_error", ticker=ticker, error=error_text)

            await asyncio.gather(*(_one(c) for c in companies))
            total_new = sum(counts)
            run.items_total = len(companies)
            run.items_failed = len(companies) - len(counts)  # 429 yüzünden atlananlar dahil
            run.items_ok = len(counts)
            run.details = {
                "new_items": total_new,
                "skipped_rate_limited": len(companies) - len(counts) - len(failures) if limited else 0,
                "failed_tickers": sorted(failures)[:20],
                **({"sample_error": next(iter(failures.values()))} if failures else {}),
            }
            logger.info(
                "news_poll_cycle_done",
                companies=len(companies),
                ok=run.items_ok,
                failed=run.items_failed,
                new_items=total_new,
                rate_limited=bool(limited),
            )
            if companies and not limited and len(failures) == len(companies):
                raise RuntimeError(
                    f"all {len(companies)} companies failed; first error: {next(iter(failures.values()))}"
                )
        # run_job dışında: tur kısmen başarılı kaydedilir, döngü yalnızca molaya girer.
        if limited:
            raise NewsRateLimited(max((x for x in limited if x is not None), default=None))
        return total_new


_COOLDOWN_MAX = 4 * 3600.0


def _cooldown(interval: float, streak: int, retry_after: float | None) -> float:
    """429 molası: ilk ``news_rate_limit_cooldown_seconds``, her ardışık 429 turunda ikiye katlanır (en çok 4 sa);
    sunucunun Retry-After süresinden ve normal aralıktan kısa olmaz."""
    base = min(_COOLDOWN_MAX, float(settings.news_rate_limit_cooldown_seconds) * 2 ** max(0, streak - 1))
    base = max(base, retry_after or 0.0, interval)
    return float(base * random.uniform(1, 1 + _JITTER))


def _next_delay(interval: float, consecutive_failures: int) -> float:
    base = interval
    if consecutive_failures:
        base = min(interval, _MIN_BACKOFF * 2 ** (consecutive_failures - 1))
    return max(1.0, base * random.uniform(1 - _JITTER, 1 + _JITTER))


async def news_loop(stop_event: asyncio.Event | None = None) -> None:
    """Sürekli haber toplama döngüsü (``stop_event`` set edilince ya da iptalde durur)."""
    if not settings.news_poll_enabled:
        logger.info("news_worker_disabled")
        return

    interval = float(max(60, settings.news_poll_interval_seconds))
    logger.info("news_worker_started", interval_s=interval)
    failures = 0
    rate_limited = 0
    try:
        while stop_event is None or not stop_event.is_set():
            try:
                await _poll_once()
                failures = rate_limited = 0
                delay = _next_delay(interval, 0)
            except asyncio.CancelledError:
                raise
            except NewsRateLimited as e:
                rate_limited += 1
                delay = _cooldown(interval, rate_limited, e.retry_after)
                logger.warning("news_rate_limited_cooldown", delay_s=round(delay), streak=rate_limited)
            except Exception as e:
                failures += 1
                logger.error("news_poll_cycle_error", error=f"{type(e).__name__}: {e}", failures=failures)
                delay = _next_delay(interval, failures)
            if stop_event is None:
                await asyncio.sleep(delay)
            else:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
    except asyncio.CancelledError:
        logger.info("news_worker_stopped")
        raise
    logger.info("news_worker_stopped")
