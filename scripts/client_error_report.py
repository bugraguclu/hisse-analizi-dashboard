"""Print the errors visitors hit in their browsers (table of migration 033).

One block per distinct error, most recent first. "adet" counts page loads, not
visitors: a page load reports the same error once. "yer" is the position in the built
JavaScript file (/_next/static/...), or the digest of a server-side error, which is
printed next to the full error in the dashboard container's log.

Usage (on the server):
    docker compose exec app python scripts/client_error_report.py [--days 7] [--limit 30]
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func, select  # noqa: E402

from src.adapters.price import ISTANBUL_TZ  # noqa: E402
from src.db.models import ClientError  # noqa: E402
from src.db.session import async_session_factory, dispose_engine  # noqa: E402

KINDS = {
    "error": "yakalanmayan hata",
    "unhandledrejection": "yakalanmayan promise",
    "boundary": "hata sayfası gösterildi",
    "global": "tüm sayfa çöktü",
}


def _local(moment: datetime) -> str:
    return f"{moment.astimezone(ISTANBUL_TZ):%Y-%m-%d %H:%M}"


async def report(days: int, limit: int) -> None:
    recent = ClientError.last_seen >= datetime.now(ISTANBUL_TZ) - timedelta(days=days)
    async with async_session_factory() as session:
        distinct, total = (
            await session.execute(select(func.count(), func.coalesce(func.sum(ClientError.count), 0)).where(recent))
        ).one()
        rows = (
            await session.scalars(select(ClientError).where(recent).order_by(ClientError.last_seen.desc()).limit(limit))
        ).all()

    print(f"Son {days} günde görülen {distinct} farklı tarayıcı hatası, toplam {total} kez\n")
    if not rows:
        print("(kayıt yok)")
        return
    for row in rows:
        print(row.message)
        print(f"  adet {row.count}   son {_local(row.last_seen)}   ilk {_local(row.first_seen)}")
        print(f"  {KINDS.get(row.kind, row.kind)}   sayfa {row.route}   {row.browser}   sürüm {row.app_version}")
        print(f"  yer {row.frame or '(bilinmiyor)'}\n")
    if distinct > len(rows):
        print(f"... {distinct - len(rows)} hata daha var (--limit ile artırın)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()

    async def run() -> None:
        try:
            await report(max(1, args.days), max(1, args.limit))
        finally:
            await dispose_engine()

    asyncio.run(run())


if __name__ == "__main__":
    main()
