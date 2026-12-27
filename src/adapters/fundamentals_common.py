"""Temel analiz adaptörünün ortak parçaları — sabitler, hata yardımcıları ve KAP şirket dizini.

``src.adapters.fundamentals`` bu modülü ve kardeş modülleri (``fundamentals_statements``,
``fundamentals_snapshot``, ``fundamentals_reference``) tek bir cephe (facade) olarak dışa açar.
"""

import asyncio
import contextlib
import re
import uuid
from datetime import datetime
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import httpx
import structlog

from src.adapters.financial_adapter import (
    IsYatirimError,
)
from src.adapters.utils import (
    MarketDataError,
    SymbolNotFoundError,
    cached,
    error_payload,
    get_http_client,
    run_sync,
)
from src.core.config import settings
from src.core.shared_store import KEY_PREFIX, SharedStore, StoreUnavailable, shared_store

logger = structlog.get_logger(__name__)


ISTANBUL_TZ = ZoneInfo("Europe/Istanbul")

# Cache lifetimes (seconds)
TTL_SNAPSHOT = 30               # live quote-driven fields (fast-info / info)
TTL_METRICS = 3600              # İş Yatırım company card (free float, foreign ratio)
TTL_STATEMENTS = 6 * 3600       # KAP summary + İş Yatırım statements (published quarterly)
TTL_REFERENCE = 6 * 3600        # dividends, capital increases, recommendations, holders, targets
TTL_CALENDAR = 3 * 3600         # expected financial-report dates
TTL_DISCLOSURES = 300           # latest KAP disclosures
TTL_PROFILE = 24 * 3600         # company profile (sector, website)
TTL_DIRECTORY = 24 * 3600       # KAP ticker → company page directory

KAP_BASE_URL = "https://www.kap.org.tr"
KAP_BIST_COMPANIES_URL = f"{KAP_BASE_URL}/tr/bist-sirketler"
_KAP_SUMMARY_PATH = "/sirket-bilgileri/ozet/"
_KAP_FINANCIAL_PATH = "/sirket-finansal-bilgileri/"
_TICKER_TOKEN_RE = re.compile(r"^[A-Z0-9]{2,8}$")
_PERIOD_LABEL_RE = re.compile(r"^\d{4}/\d{2}$")

_SOURCE_KAP = "KAP"
_SOURCE_ISY = "İş Yatırım"
_QUARTERS_FETCHED = 12

# User-facing (Turkish) error messages
_MSG_STATEMENTS = "Finansal tablolar şu anda alınamıyor"
_MSG_CASHFLOW = "Nakit akış tablosu şu anda alınamıyor"
_MSG_RATIOS = "Finansal oranlar şu anda hesaplanamıyor"
_MSG_QUOTE = "Piyasa verisi şu anda alınamıyor"
_MSG_REFERENCE = "Veri sağlayıcısına şu anda ulaşılamıyor"


def _today():
    return datetime.now(ISTANBUL_TZ).date()


_UNREACHABLE_ERRORS = (httpx.HTTPError, IsYatirimError, TimeoutError, ConnectionError)


def _failure(exc: BaseException, message: str, event: str, ticker: str, **payload: Any) -> dict[str, Any]:
    """Uniform adapter failure payload: logs the raw error, returns a short Turkish message.

    ``error_status``: the :class:`MarketDataError` status when given, 503 for
    unreachable upstreams, 502 for unusable upstream data.
    """
    result = error_payload(exc, message)
    if isinstance(exc, MarketDataError):
        logger.info(event, ticker=ticker, status=exc.status_code, error=exc.message)
    else:
        logger.error(event, ticker=ticker, error=f"{type(exc).__name__}: {exc}")
        result["error_status"] = 503 if isinstance(exc, _UNREACHABLE_ERRORS) else 502
    return {"ticker": ticker, **payload, **result}


# ---------------------------------------------------------------------------
# kap.org.tr request gate
# ---------------------------------------------------------------------------
# kap.org.tr's WAF drops every request from an IP for ~6 minutes after ~100
# requests in ~2 minutes, and retrying extends the block. All KAP *page* fetches
# of this module family therefore go through one gate: one request at a time, at
# least FUNDAMENTALS_KAP_MIN_INTERVAL_SECONDS apart, and after a transport failure
# ("Server disconnected") / 403 / 429 KAP is not contacted for
# FUNDAMENTALS_KAP_BLOCK_SECONDS (callers fall back to İş Yatırım or the store).
#
# The WAF counts per IP, so with REDIS_URL the gate is one for all processes (API
# replicas and worker). When Redis is down it fails SLOW, neither open nor closed: a
# blocked server IP costs everybody ~6 minutes of KAP, a slower answer costs one
# visitor a few seconds. Each process then keeps _UNSHARED_SPACING_FACTOR times the
# spacing, so that two API replicas and the worker together stay at the normal rate.

_KAP_BLOCK_STATUSES = frozenset({403, 429})
_MSG_KAP_BLOCKED = "KAP'a şu anda ulaşılamıyor"

_UNSHARED_SPACING_FACTOR = 3
_KAP_TURN_KEY = KEY_PREFIX + "kap:turn"  # held during a request, then for the spacing after it
_KAP_BLOCK_KEY = KEY_PREFIX + "kap:blocked"
_KAP_TURN_LEASE_SECONDS = 60.0  # a process that died in the middle of a request frees the gate
_KAP_TURN_POLL_SECONDS = 0.25
_KAP_STORE_TIMEOUT_SECONDS = 2.0  # these callers wait for seconds anyway

# → {cool-down left, wait before asking again} in ms; {0, 0} = the turn is ours.
_KAP_TAKE_TURN = """
local blocked = redis.call('PTTL', KEYS[2])
if blocked > 0 then return {blocked, 0} end
if redis.call('SET', KEYS[1], ARGV[1], 'NX', 'PX', ARGV[2]) then return {0, 0} end
return {0, math.max(redis.call('PTTL', KEYS[1]), 1)}
"""
# Ends the turn ARGV[1]: spacing of ARGV[2] ms from now on, cool-down of ARGV[3] ms.
_KAP_END_TURN = """
if tonumber(ARGV[3]) > redis.call('PTTL', KEYS[2]) and tonumber(ARGV[3]) > 0 then
  redis.call('SET', KEYS[2], '1', 'PX', ARGV[3])
end
local holder = redis.call('GET', KEYS[1])
if holder and holder ~= ARGV[1] then return 0 end
if tonumber(ARGV[2]) > 0 then
  redis.call('SET', KEYS[1], ARGV[1], 'PX', ARGV[2])
else
  redis.call('DEL', KEYS[1])
end
return 1
"""


class _KapGate:
    def __init__(self, store: SharedStore = shared_store) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.lock: asyncio.Lock | None = None
        self.last_request = float("-inf")
        self.blocked_until = float("-inf")
        self.requests = 0
        self.store = store

    def _bind(self) -> tuple[asyncio.AbstractEventLoop, asyncio.Lock]:
        loop = asyncio.get_running_loop()
        if self.loop is not loop or self.lock is None:
            # asyncio primitives belong to one event loop (tests run several).
            self.loop, self.lock = loop, asyncio.Lock()
            self.last_request = self.blocked_until = float("-inf")
        return loop, self.lock

    def blocked_for(self) -> float:
        """Seconds until KAP may be contacted again (0 when not blocked).

        A cool-down started by another process is known here after the first refused request.
        """
        if self.loop is None:
            return 0.0
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return 0.0
        if loop is not self.loop:
            return 0.0
        return max(0.0, self.blocked_until - loop.time())

    def reset(self) -> None:
        """Forget this process's cooldown, spacing, and loop binding (tests)."""
        self.loop = None
        self.lock = None
        self.last_request = float("-inf")
        self.blocked_until = float("-inf")
        self.requests = 0

    def block(self, reason: str) -> None:
        """Start the cool-down; call it inside :meth:`slot`, whose end tells the other processes."""
        loop, _ = self._bind()
        self.blocked_until = loop.time() + settings.fundamentals_kap_block_seconds
        logger.warning("kap_gate_blocked", reason=reason, seconds=settings.fundamentals_kap_block_seconds)

    async def request(
        self,
        method: str,
        url: str,
        *,
        min_interval: float | None = None,
        client: httpx.AsyncClient | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """One kap.org.tr request through the gate (``kwargs`` go to ``httpx.AsyncClient.request``)."""
        http_client = get_http_client() if client is None else client
        async with self.slot(min_interval=min_interval):
            try:
                response = await http_client.request(method, url, **kwargs)
            except httpx.TransportError as e:
                self.block(f"{type(e).__name__}: {e}")
                raise
            if response.status_code in _KAP_BLOCK_STATUSES:
                self.block(f"HTTP {response.status_code}")
        return response

    async def get(self, url: str) -> httpx.Response:
        return await self.request("GET", url)

    @contextlib.asynccontextmanager
    async def slot(self, *, min_interval: float | None = None) -> AsyncIterator[None]:
        """Hold the gate's spacing slot for a caller that talks to KAP itself (file streaming).

        Raises :class:`MarketDataError` (503) during a cooldown; the caller reports a
        block-worthy failure with :meth:`block`.
        """
        loop, lock = self._bind()
        self._refuse_while_blocked(loop)
        interval = max(
            settings.fundamentals_kap_min_interval_seconds if min_interval is None else min_interval,
            0.0,
        )
        async with lock:
            self._refuse_while_blocked(loop)
            token = uuid.uuid4().hex
            try:
                shared = await self._take_shared_turn(loop, token)
                spacing = interval if shared or not self.store.enabled else interval * _UNSHARED_SPACING_FACTOR
                wait = self.last_request + spacing - loop.time()
                if wait > 0:
                    await asyncio.sleep(wait)
                self._refuse_while_blocked(loop)
                self.requests += 1
                try:
                    yield
                finally:
                    self.last_request = loop.time()
            finally:
                await self._end_shared_turn(token, interval)

    def _refuse_while_blocked(self, loop: asyncio.AbstractEventLoop) -> None:
        if self.blocked_until > loop.time():
            raise MarketDataError(_MSG_KAP_BLOCKED, status_code=503)

    async def _take_shared_turn(self, loop: asyncio.AbstractEventLoop, token: str) -> bool:
        """Wait for this process's turn; ``False`` = no shared store, space requests alone."""
        lease_ms = int(_KAP_TURN_LEASE_SECONDS * 1000)
        try:
            while True:
                blocked_ms, wait_ms = await self.store.run(
                    lambda redis: redis.eval(_KAP_TAKE_TURN, 2, _KAP_TURN_KEY, _KAP_BLOCK_KEY, token, lease_ms),
                    timeout=_KAP_STORE_TIMEOUT_SECONDS,
                )
                if blocked_ms > 0:
                    self.blocked_until = loop.time() + blocked_ms / 1000
                    self._refuse_while_blocked(loop)
                if wait_ms <= 0:
                    return True
                await asyncio.sleep(min(wait_ms / 1000, _KAP_TURN_POLL_SECONDS))
        except StoreUnavailable:
            return False

    async def _end_shared_turn(self, token: str, interval: float) -> None:
        """Also after a cancelled or failed take: Redis may have granted the turn all the same."""
        spacing_ms, blocked_ms = int(interval * 1000), int(self.blocked_for() * 1000)
        with contextlib.suppress(StoreUnavailable):
            await self.store.run(
                lambda redis: redis.eval(
                    _KAP_END_TURN, 2, _KAP_TURN_KEY, _KAP_BLOCK_KEY, token, spacing_ms, blocked_ms
                ),
                timeout=_KAP_STORE_TIMEOUT_SECONDS,
            )


kap_gate = _KapGate()


async def kap_get(url: str) -> httpx.Response:
    """GET a kap.org.tr page through the gate (see above)."""
    return await kap_gate.request("GET", url)


async def kap_post(url: str, json: Any, headers: dict[str, str] | None = None) -> httpx.Response:
    """POST JSON to kap.org.tr (e.g. the disclosure API) through the same gate as :func:`kap_get`.

    Shares the one-at-a-time spacing and the WAF-block cool-down; raises
    :class:`MarketDataError` (503) while KAP is blocked, ``httpx`` errors otherwise.
    """
    return await kap_gate.request("POST", url, json=json, headers=headers)


def _discard(task: "asyncio.Future[Any]") -> None:
    """Cancel a helper task we no longer need, retrieving any stored exception."""
    if task.done():
        if not task.cancelled():
            task.exception()
    else:
        task.cancel()


# ---------------------------------------------------------------------------
# KAP directory (ticker → official company pages)
# ---------------------------------------------------------------------------

def _parse_kap_directory(html: str) -> dict[str, dict[str, str]]:
    """``{TICKER: {"url": financial summary URL, "page": company URL, "title": legal name}}``.

    The listing renders one table row per company: the first cell links the
    ticker(s) (one ``<div>`` per code, e.g. ``GARAN`` + ``TGB``), the second the
    legal name. Only ticker cells are read, so fund names such as "EMLAK KONUT
    DAMLA KENT GMS" can never shadow real tickers (``KENT``).
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    directory: dict[str, dict[str, str]] = {}
    for row in soup.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if not cells:
            continue
        anchor = cells[0].find("a", href=True)
        if anchor is None:
            continue
        href = str(anchor.get("href") or "")
        if _KAP_SUMMARY_PATH not in href:
            continue
        parts = [div.get_text(" ", strip=True) for div in anchor.find_all("div")]
        if not parts:
            parts = [anchor.get_text(" ", strip=True)]
        tokens = [token.upper() for part in parts for token in re.split(r"[\s,;/]+", part) if token]
        title = cells[1].get_text(" ", strip=True) if len(cells) > 1 else ""
        entry = {
            "url": urljoin(KAP_BASE_URL, href.replace(_KAP_SUMMARY_PATH, _KAP_FINANCIAL_PATH)),
            "page": urljoin(KAP_BASE_URL, href),
            "title": title,
        }
        for token in tokens:
            if _TICKER_TOKEN_RE.fullmatch(token):
                directory.setdefault(token, entry)
    return directory


async def get_kap_company_titles() -> dict[str, str]:
    """``{TICKER: official KAP title}`` for every listed company (raises if KAP is down)."""
    directory = await _get_kap_directory()
    return {ticker: entry["title"] for ticker, entry in directory.items() if entry.get("title")}


@cached(TTL_DIRECTORY, "kap_directory")
async def _get_kap_directory() -> dict[str, dict[str, str]]:
    response = await kap_get(KAP_BIST_COMPANIES_URL)
    response.raise_for_status()
    directory: dict[str, dict[str, str]] = await run_sync(_parse_kap_directory, response.text)
    if len(directory) < 100:
        raise ValueError(f"KAP şirket listesi beklenenden kısa ({len(directory)})")
    return directory


async def _kap_company(ticker: str) -> dict[str, str] | None:
    """Directory entry for ``ticker``.

    Raises :class:`SymbolNotFoundError` when the directory loaded but does not
    list the ticker; returns ``None`` when the directory itself is unavailable
    (callers then proceed without the check).
    """
    try:
        directory = await _get_kap_directory()
    except Exception as e:
        logger.warning("kap_directory_unavailable", error=f"{type(e).__name__}: {e}")
        return None
    entry = directory.get(ticker.upper())
    if entry is None:
        raise SymbolNotFoundError(ticker)
    return entry


async def _require_listed(ticker: str) -> None:
    await _kap_company(ticker)


