"""Compare the API's request log with the timing standard (docs/sure-standardi.md).

Reads the log from standard input and prints one row per kind of request; only the path's kind,
the status and the duration are used, so nothing about a visitor or a stock leaves the server.

Usage (on the server):
    docker compose logs --no-log-prefix --since 24h api | python scripts/latency_report.py
"""

import json
import os
import sys
from collections import defaultdict
from collections.abc import Iterable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.core.latency import BUDGETS, budget_for  # noqa: E402

#: Fewer requests than this say nothing about the 75th percentile.
MIN_REQUESTS = 4


def _durations(lines: Iterable[str]) -> dict[str, list[float]]:
    found: dict[str, list[float]] = defaultdict(list)
    for line in lines:
        start = line.find("{")
        if start < 0 or "http_request" not in line:
            continue
        try:
            entry = json.loads(line[start:])
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("event") != "http_request" or entry.get("method") != "GET":
            continue
        budget, duration = budget_for(str(entry.get("path", ""))), entry.get("duration_ms")
        if budget and isinstance(duration, (int, float)) and entry.get("status") != 404:
            found[budget.name].append(float(duration))
    return found


def _percentile(ordered: list[float], share: float) -> float:
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def report(lines: Iterable[str]) -> str:
    found = _durations(lines)
    rows = [f"{'tür':<11}{'istek':>8}{'yarısı':>9}{'%75':>8}{'%95':>8}{'standart':>10}  sonuç (ms, %75 standarda göre)"]
    for budget in BUDGETS:
        times = sorted(found.get(budget.name, []))
        if not times:
            continue
        p50, p75, p95 = (_percentile(times, share) for share in (0.5, 0.75, 0.95))
        verdict = "YAVAŞ" if p75 > budget.p75_ms else "tamam"
        if len(times) < MIN_REQUESTS:
            verdict += " (az istek)"
        rows.append(f"{budget.name:<11}{len(times):>8}{p50:>9.0f}{p75:>8.0f}{p95:>8.0f}{budget.p75_ms:>10}  {verdict}")
    return "\n".join(rows)


if __name__ == "__main__":
    print(report(sys.stdin))
