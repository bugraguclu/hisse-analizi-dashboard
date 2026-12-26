"""Haber toplama worker'ı (Faz 2).

Her NEWS_POLL_INTERVAL_SECONDS'ta (varsayılan 15 dk, ±%10 jitter) çekirdek (BIST 100)
şirketlerin tümü ve evrenin geri kalanından sırayla NEWS_UNIVERSE_BATCH_SIZE şirket için
Google News RSS'i tarar; yeni haberleri dedup ile kaydeder. Tura en uzun süredir taranmamış
şirketle başlanır: Google 429 ile turu yarıda keserse atlananlar sonraki turda öne geçer.
Bir şirket bu süreçte ilk kez taranırken son 30 gün, sonraki turlarda son ``_REFRESH_DAYS``
gün istenir. Eş zamanlılık NEWS_FETCH_CONCURRENCY ile, tek şirket süresi
``_COMPANY_TIMEOUT`` ile sınırlıdır. Tüm tur başarısız olursa
(ör. veritabanı erişilemez) 1 dakikadan başlayıp aralığa kadar büyüyen
geri çekilmeyle yeniden denenir. İptal (shutdown) temiz biçimde yayılır.
"""

from __future__ import annotations

import asyncio
import random
import re
import time
from collections.abc import Mapping, Sequence

import structlog
from sqlalchemy import select

from src.adapters.news import NewsRateLimited, fold, news_names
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
_last_tried: dict[str, float] = {}  # son deneme zamanı; 429 yüzünden atlananlar yazılmaz


def longest_waiting(tickers: Sequence[str]) -> list[str]:
    """En uzun süredir denenmeyen önce; hiç denenmeyenler en başta, eşitlikte sıra korunur."""
    return sorted(tickers, key=lambda ticker: _last_tried.get(ticker, float("-inf")))


def exclusion_names(
    companies: Sequence[tuple[str, str]], aliases: Mapping[str, Sequence[str]] | None = None
) -> dict[str, list[str]]:
    """``{ticker: [longer names of OTHER companies that contain one of this company's names]}``.

    AKSA ("Aksa") → ["Aksa Enerji"], so Aksa Enerji headlines are not stored for AKSA. Every
    name a headline is matched by counts: ALARK is "Alarko Holding" but also "Alarko".
    """
    aliases = aliases or {}

    def words(name: str) -> str:
        return f" {re.sub(r'[^a-z0-9]+', ' ', fold(name)).strip()} "

    names = {ticker: [(n, words(n)) for n in news_names(ticker, name, aliases.get(ticker, ()))] for ticker, name in companies}
    every = [(ticker, name, key) for ticker, pairs in names.items() for name, key in pairs]
    result: dict[str, list[str]] = {}
    for ticker, pairs in names.items():
        own = {key for _, key in pairs}
        found = [
            name
            for other, name, key in every
            if other != ticker and any(mine in key for mine in own) and not any(key in mine for mine in own)
        ]
        result[ticker] = list(dict.fromkeys(found))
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
            by_ticker = {str(c.ticker): c for c in active}
            core = [t for t, c in by_ticker.items() if c.tracking_tier == "core"]
            rest = sorted(t for t, c in by_ticker.items() if c.tracking_tier != "core")
            batch = longest_waiting(rest)[: max(0, settings.news_universe_batch_size)]
            companies = [by_ticker[t] for t in longest_waiting(core + batch)]
            excluded = exclusion_names(
                [(t, str(c.display_name or t)) for t, c in by_ticker.items()],
                {t: [str(a) for a in c.aliases or []] for t, c in by_ticker.items()},
            )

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
                    reached = True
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
                        reached = False
                        limited.append(e.retry_after)
                    except Exception as e:
                        error_text = f"{type(e).__name__}: {e}"[:300]
                        failures[ticker] = error_text
                        logger.warning("news_poll_company_error", ticker=ticker, error=error_text)
                    if reached:
                        _last_tried[ticker] = time.monotonic()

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
    base = min(_COOLDOWN_MAX, float(settings.news_rate_limit_cooldown_seconds) * 2 ** min(max(0, streak - 1), 20))
    base = max(base, retry_after or 0.0, interval)
    return float(base * random.uniform(1, 1 + _JITTER))


def _next_delay(interval: float, consecutive_failures: int) -> float:
    base = interval
    if consecutive_failures:
        base = min(interval, _MIN_BACKOFF * 2 ** min(consecutive_failures - 1, 20))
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
