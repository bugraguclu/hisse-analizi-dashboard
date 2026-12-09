"""Print site usage from the cookieless counter (tables of migration 029).

Daily visitors are browsers seen that day; "new" ones had never visited before, so
the sum of new visitors over a period approximates the number of distinct people
(a person on two browsers, or one who cleared site data, counts twice).

Usage (on the server):
    docker compose exec app python scripts/usage_report.py [--days 30]
"""

import argparse
import asyncio
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import case, func, select  # noqa: E402

from src.db.models import SitePageView, SiteVisit  # noqa: E402
from src.db.session import async_session_factory, dispose_engine  # noqa: E402


async def report(days: int) -> None:
    since = date.today() - timedelta(days=days - 1)
    new = func.sum(case((SiteVisit.is_returning.is_(False), 1), else_=0))
    async with async_session_factory() as session:
        daily = (
            await session.execute(
                select(
                    SiteVisit.day,
                    func.count(),
                    new,
                    func.sum(SiteVisit.pageviews),
                    func.sum(SiteVisit.active_minutes),
                )
                .where(SiteVisit.day >= since)
                .group_by(SiteVisit.day)
                .order_by(SiteVisit.day)
            )
        ).all()
        pages = (
            await session.execute(
                select(SitePageView.path, func.sum(SitePageView.views).label("views"))
                .where(SitePageView.day >= since)
                .group_by(SitePageView.path)
                .order_by(func.sum(SitePageView.views).desc())
                .limit(15)
            )
        ).all()

    print(f"Son {days} gün ({since} → bugün)\n")
    print(f"{'gün':<12}{'ziyaretçi':>10}{'yeni':>7}{'sayfa':>8}{'aktif dk':>10}{'dk/kişi':>9}")
    totals = [0, 0, 0, 0]
    for day, visitors, new_visitors, views, minutes in daily:
        new_visitors, views, minutes = int(new_visitors or 0), int(views or 0), int(minutes or 0)
        totals = [totals[0] + visitors, totals[1] + new_visitors, totals[2] + views, totals[3] + minutes]
        print(f"{day!s:<12}{visitors:>10}{new_visitors:>7}{views:>8}{minutes:>10}{minutes / visitors:>9.1f}")
    if not daily:
        print("(kayıt yok)")
        return
    print("-" * 56)
    print(f"{'toplam':<12}{totals[0]:>10}{totals[1]:>7}{totals[2]:>8}{totals[3]:>10}{totals[3] / totals[0]:>9.1f}")
    print(f"\nTahmini farklı kişi (yeni ziyaretçi toplamı): {totals[1]}")
    print("\nEn çok görüntülenen bölümler:")
    for path, views in pages:
        print(f"  {int(views):>6}  {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()

    async def run() -> None:
        try:
            await report(max(1, args.days))
        finally:
            await dispose_engine()

    asyncio.run(run())


if __name__ == "__main__":
    main()
