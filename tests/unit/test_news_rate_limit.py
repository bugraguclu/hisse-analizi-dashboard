"""Google News 429 önlemi: istek aralığı, tek yeniden deneme, tur durdurma ve artan mola (ağ/veritabanı yok).

pytest ve unittest ile çalışır: ``python -m unittest tests.unit.test_news_rate_limit``.
"""

import asyncio
import contextlib
import unittest
from types import SimpleNamespace
from unittest import mock

from src.adapters import news
from src.core.config import settings
from src.workers import news_worker

FEED = """<rss><channel><item><title>THYAO yeni uçak siparişi verdi - Kaynak</title>
<link>https://example.com/a</link><source>Kaynak</source><pubDate>{date}</pubDate>
<description>Türk Hava Yolları (THYAO) hisse</description></item></channel></rss>"""


class Resp:
    def __init__(self, status, text="", headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Client:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0

    async def get(self, url):
        self.calls += 1
        return self.responses.pop(0)


def run(coro):
    return asyncio.run(coro)


class FetchNewsTest(unittest.TestCase):
    def setUp(self):
        self.sleeps = []

        async def fake_sleep(s):
            self.sleeps.append(s)

        self.patches = [mock.patch.object(news.asyncio, "sleep", fake_sleep),
                        mock.patch.object(settings, "news_request_spacing_seconds", 0.0)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _fetch(self, client):
        with mock.patch.object(news, "get_http_client", lambda: client):
            return run(news.fetch_news("THYAO", "Türk Hava Yolları"))

    def test_single_429_waits_and_retries_once(self):
        from datetime import datetime, timezone
        date = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        client = Client([Resp(429, headers={"Retry-After": "7"}), Resp(200, FEED.format(date=date))])
        items = self._fetch(client)
        self.assertEqual(client.calls, 2)
        self.assertIn(7.0, self.sleeps)
        self.assertEqual(len(items), 1)

    def test_retry_pause_is_capped_and_defaults_to_30s(self):
        client = Client([Resp(429, headers={"Retry-After": "3600"}), Resp(200, "<rss></rss>")])
        self._fetch(client)
        self.assertIn(news._RETRY_PAUSE_MAX, self.sleeps)
        client = Client([Resp(429), Resp(200, "<rss></rss>")])
        self.sleeps.clear()
        self._fetch(client)
        self.assertIn(30.0, self.sleeps)

    def test_repeated_429_raises_rate_limited(self):
        client = Client([Resp(429), Resp(429, headers={"Retry-After": "120"})])
        with self.assertRaises(news.NewsRateLimited) as cm:
            self._fetch(client)
        self.assertEqual(cm.exception.retry_after, 120.0)

    def test_other_http_errors_are_raised_for_the_job_record(self):
        client = Client([Resp(503), Resp(503)])  # retried once, then reported
        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            self._fetch(client)
        self.assertEqual(client.calls, 2)

    def test_requests_are_spaced(self):
        clock = [100.0]
        with mock.patch.object(settings, "news_request_spacing_seconds", 2.0), \
                mock.patch.object(news.time, "monotonic", lambda: clock[0]):
            async def two():
                await news._pace()
                await news._pace()
            run(two())
        self.assertEqual(self.sleeps, [2.0])

    def test_retry_after_http_date(self):
        self.assertIsNone(news._retry_after(None))
        self.assertEqual(news._retry_after("15"), 15.0)
        self.assertEqual(news._retry_after("Wed, 21 Oct 2015 07:28:00 GMT"), 0.0)


class _Session:
    def __init__(self, companies):
        self.companies = companies

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, stmt):
        companies = self.companies
        return type("R", (), {"scalars": lambda self: type("S", (), {"all": lambda self: companies})()})()

    async def get(self, model, key):
        return next(c for c in self.companies if c.id == key)


class WorkerRateLimitTest(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.dict(news_worker._last_tried, clear=True),
                      mock.patch.object(news_worker, "_polled", set())):
            patch.start()
            self.addCleanup(patch.stop)

    def test_every_company_gets_its_turn_when_each_round_is_cut_short(self):
        companies = [
            type("C", (), {"id": i, "ticker": f"{'C' if i < 6 else 'U'}{i:02d}", "display_name": f"Şirket {i}", "aliases": None,
                           "tracking_tier": "core" if i < 6 else "universe"})()
            for i in range(16)
        ]
        served: list[str] = []
        budget = [0]

        async def ingest(session, company, excluded, days=30):
            if budget[0] == 0:
                raise news.NewsRateLimited()
            budget[0] -= 1
            served.append(company.ticker)
            return 0

        @contextlib.asynccontextmanager
        async def lock(job):
            yield True

        @contextlib.asynccontextmanager
        async def record(job, scope=None):
            yield SimpleNamespace()

        clock = iter(range(1000))
        with mock.patch.object(news_worker, "async_session_factory", lambda: _Session(companies)), \
                mock.patch.object(news_worker, "source_lock", lock), \
                mock.patch.object(news_worker, "run_job", record), \
                mock.patch.object(news_worker.time, "monotonic", lambda: next(clock)), \
                mock.patch.object(news_worker.news_service, "ingest_for_company", ingest), \
                mock.patch.object(settings, "news_universe_batch_size", 2), \
                mock.patch.object(settings, "news_fetch_concurrency", 1):
            for _ in range(10):
                budget[0] = 4
                with contextlib.suppress(news.NewsRateLimited):
                    run(news_worker._poll_once())
        self.assertEqual(set(served), {c.ticker for c in companies})

    def test_cycle_stops_after_rate_limit_and_skips_remaining(self):
        companies = [type("C", (), {"id": i, "ticker": f"T{i}", "display_name": f"Şirket {i}", "aliases": None, "tracking_tier": "core"})() for i in range(6)]
        calls = []

        async def ingest(session, company, excluded, days=30):
            calls.append(company.ticker)
            if company.ticker == "T1":
                raise news.NewsRateLimited(90.0)
            return 1

        recorded = SimpleNamespace(items_total=0, items_ok=0, items_failed=0, details=None)

        @contextlib.asynccontextmanager
        async def lock(job):
            yield True

        @contextlib.asynccontextmanager
        async def record(job, scope=None):
            yield recorded

        with mock.patch.object(news_worker, "async_session_factory", lambda: _Session(companies)), \
                mock.patch.object(news_worker, "source_lock", lock), \
                mock.patch.object(news_worker, "run_job", record), \
                mock.patch.object(news_worker.news_service, "ingest_for_company", ingest), \
                mock.patch.object(settings, "news_fetch_concurrency", 1):
            with self.assertRaises(news.NewsRateLimited) as cm:
                run(news_worker._poll_once())
        self.assertEqual(calls, ["T0", "T1"])
        self.assertEqual(cm.exception.retry_after, 90.0)
        # The run is recorded as partial, not as a crash: one company done, five not reached.
        self.assertEqual((recorded.items_total, recorded.items_ok, recorded.items_failed), (6, 1, 5))
        self.assertEqual(recorded.details["skipped_rate_limited"], 5)

    def test_cooldown_doubles_and_caps(self):
        with mock.patch.object(news_worker.random, "uniform", lambda a, b: 1.0), \
                mock.patch.object(settings, "news_rate_limit_cooldown_seconds", 1800):
            self.assertEqual(news_worker._cooldown(900, 1, None), 1800)
            self.assertEqual(news_worker._cooldown(900, 2, None), 3600)
            self.assertEqual(news_worker._cooldown(900, 9, None), 4 * 3600)
            self.assertEqual(news_worker._cooldown(900, 2000, None), 4 * 3600)
            self.assertEqual(news_worker._cooldown(900, 1, 5000), 5000)


if __name__ == "__main__":
    unittest.main()
