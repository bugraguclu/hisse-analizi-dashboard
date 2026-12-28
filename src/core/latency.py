"""How long a visitor may wait: the server half of the timing standard (docs/sure-standardi.md).

Two waits are cut short, because what they wait for is not needed to answer:

* a provider that is slow while a stored copy exists: after :data:`COPY_WAIT_SECONDS` the copy
  is served, flagged ``stale`` + ``refreshing``, and the shared fetch finishes in the background
  (the dashboard asks again a few seconds later);
* an optional extra of a payload (free float next to a price): the payload goes out without it
  after :data:`EXTRA_WAIT_SECONDS`.

Nothing is ever delayed on purpose. ``BUDGETS`` is what ``scripts/latency_report.py`` checks the
request log against.
"""

import re
from datetime import timedelta
from typing import NamedTuple

#: One second keeps the reader's train of thought (Miller 1968, Nielsen 1993).
COPY_WAIT_SECONDS = 1.0
EXTRA_WAIT_SECONDS = 2.0
#: A copy that carries prices is only served early while it is at most this old.
PRICE_COPY_MAX_AGE = timedelta(days=1)

REFRESHING_NOTE = "Güncel veri arka planda alınıyor; şimdilik son kayıtlı veri gösteriliyor."


class Budget(NamedTuple):
    name: str
    p75_ms: int  # three out of four requests answer within this
    pattern: re.Pattern[str]


def _budget(name: str, p75_ms: int, pattern: str) -> Budget:
    return Budget(name, p75_ms, re.compile(pattern))


_T = r"[A-Za-z0-9.]{1,15}"

#: First match wins. Server time only; the network adds roughly 100-300 ms.
BUDGETS: tuple[Budget, ...] = (
    _budget("search", 300, r"/market/search"),
    _budget("quote", 300, r"/market/snapshot|/market/indices"),
    _budget("feed", 300, rf"/events(/.*)?|/news(/{_T})?|/polling-state|/sources"),
    _budget("chart", 700, rf"/market/(index|ticker)/{_T}(/.*)?|/macro/markets/[^/]+/history"),
    _budget("technical", 700, r"/technical/.*"),
    _budget("table", 1000, r"/market/(screener|scanner)(/.*)?|/sectors|/macro/.*"),
    _budget("company", 1000, r"/fundamentals/.*|/financials(/.*)?|/companies(/.*)?"),
)


def budget_for(path: str) -> Budget | None:
    return next((budget for budget in BUDGETS if budget.pattern.fullmatch(path)), None)
