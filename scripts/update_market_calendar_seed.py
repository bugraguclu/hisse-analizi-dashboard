#!/usr/bin/env python3
"""Rewrite ``src/core/market_calendar_seed.json`` from the official tables of Borsa İstanbul.

The bundled copy is what a new installation (or one without a database) starts with; the
worker keeps the live calendar current by itself. Run once a year, or not at all:

    python scripts/update_market_calendar_seed.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.adapters import bist_calendar as source  # noqa: E402
from src.adapters.utils import close_http_client  # noqa: E402
from src.core import market_calendar as mc  # noqa: E402

FIRST_SEED_YEAR = 2016
REQUEST_PAUSE_SECONDS = 3.0

#: Closures that never entered the yearly tables. 8-14 February 2023: the exchange stopped
#: after the earthquakes and cancelled that morning's trades (KAP 1111375, 1111382, 1111497).
CLOSURES = {
    date(2023, 2, day): mc.CalendarDay("closed", "exchange_decision", "notice", source.KAP_NOTICE_URL.format(index=1111497))
    for day in (8, 9, 10, 13, 14)
}


async def build() -> dict[str, object]:
    page = await source.fetch_holiday_page()
    days: dict[date, mc.CalendarDay] = {}
    years = {year for year in page.tables if year >= FIRST_SEED_YEAR}
    for year in years:
        days.update(page.tables[year])
    for year in sorted(y for y in page.pdf_links if y > max(years)):
        await asyncio.sleep(REQUEST_PAUSE_SECONDS)
        days.update((await source.fetch_equity_table(page.pdf_links[year], year)).days)
        years.add(year)
    days.update(CLOSURES)
    return {"source": source.HOLIDAY_PAGE_URL, "years": sorted(years), "days": mc.days_to_json(days)}


async def main() -> None:
    try:
        seed = await build()
    finally:
        await close_http_client()
    rows = ",\n".join("  " + json.dumps(row, ensure_ascii=False) for row in seed["days"])  # type: ignore[attr-defined]
    mc.SEED_PATH.write_text(
        f'{{"source": {json.dumps(seed["source"])},\n "years": {json.dumps(seed["years"])},\n "days": [\n{rows}\n]}}\n',
        encoding="utf-8",
    )
    print(f"{mc.SEED_PATH}: {seed['years']}, {len(seed['days'])} gün")  # type: ignore[arg-type]


if __name__ == "__main__":
    asyncio.run(main())
