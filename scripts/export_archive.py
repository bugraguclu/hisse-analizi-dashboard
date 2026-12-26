"""Export the daily archive (``daily_archive``) to CSV, or list what is stored.

    python scripts/export_archive.py --list
    python scripts/export_archive.py screener --start 2027-01-01 --end 2027-03-31 -o screener.csv

Every output row carries a ``day`` column. Days missing from the archive were
identical to the previous stored day (see ``src/services/archive.py``);
``--fill`` repeats the previous day's rows for them (weekdays only). A day that could
not be collected is stored empty, so it gives no rows with or without ``--fill``.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.db.session import async_session_factory  # noqa: E402
from src.services import archive  # noqa: E402


def fill_gaps(days: list[tuple[date, list[dict]]], end: date | None) -> list[tuple[date, list[dict]]]:
    """Repeat each stored day's rows on the following weekdays that have no copy of their own."""
    filled: list[tuple[date, list[dict]]] = []
    for position, (day, rows) in enumerate(days):
        stop = days[position + 1][0] if position + 1 < len(days) else (end or day) + timedelta(days=1)
        current = day
        while current < stop:
            if current == day or current.weekday() < 5:
                filled.append((current, rows))
            current += timedelta(days=1)
    return filled


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", nargs="?", choices=sorted(archive.DATASETS))
    parser.add_argument("--list", action="store_true", help="show stored datasets and their size")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--fill", action="store_true", help="repeat unchanged days")
    parser.add_argument("-o", "--output", default="-", help="CSV path (default: stdout)")
    args = parser.parse_args()

    async with async_session_factory() as session:
        if args.list or not args.dataset:
            for row in await archive.summary(session):
                print(
                    f"{row['dataset']:<18} {row['days']:>5} days  {row['first']} .. {row['last']}  "
                    f"{row['bytes'] / 1024:>9.1f} KB stored  ({row['raw_bytes'] / 1024:.1f} KB uncompressed)"
                )
            return
        days = await archive.load(session, args.dataset, args.start, args.end)
    if args.fill:
        days = fill_gaps(days, args.end)

    columns = ["day"]
    for _, rows in days:
        for row in rows:
            columns.extend(key for key in row if key not in columns)
    out = sys.stdout if args.output == "-" else open(args.output, "w", newline="", encoding="utf-8")
    try:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        for day, rows in days:
            for row in rows:
                writer.writerow({"day": day.isoformat(), **row})
    finally:
        if out is not sys.stdout:
            out.close()


if __name__ == "__main__":
    asyncio.run(main())
