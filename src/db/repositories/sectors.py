"""Sektör karşılaştırması okumaları — işlem gören hisselerin KAP sektörü, son finansal oranları ve net satışları.

Yalnızca okur; ``companies.sector`` universe.sync (WS1), ``financial_ratios`` fundamentals.ratios
(WS3) tarafından yazılır.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Company, FinancialRatio

# ``financial_ratios`` columns the sector comparison reads (percent / plain multiples).
RATIO_COLUMNS: tuple[str, ...] = (
    "gross_margin",
    "operating_margin",
    "ebitda_margin",
    "net_margin",
    "roe",
    "roa",
    "current_ratio",
    "debt_to_equity",
    "net_debt_ebitda",
    "revenue_growth_yoy",
    "net_income_growth_yoy",
    "ps_ratio",
    "ev_ebitda",
)


@dataclass(frozen=True)
class ListedStock:
    id: uuid.UUID
    ticker: str
    name: str
    sector: str | None


@dataclass(frozen=True)
class RatioRow:
    company_id: uuid.UUID
    period: str
    basis: str
    values: dict[str, float | None]


def _number(value: Decimal | float | None) -> float | None:
    return None if value is None else float(value)


def _revenue(text: str | None, financial_template: str | None) -> float | None:
    """Net sales from ``inputs_json`` text; ``None`` for banks/insurers (their "revenue" is not
    comparable — the ratios leave it out too) and for anything that is not a finite number."""
    if text is None or financial_template == "true":
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _finite(text: str | None) -> float | None:
    try:
        number = float(text) if text is not None else None
    except ValueError:
        return None
    return number if number is not None and math.isfinite(number) else None


class SectorRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def listed_stocks(self) -> list[ListedStock]:
        """Active, listed stocks (funds and delisted/suspended companies are left out)."""
        stmt = select(Company.id, Company.ticker, Company.display_name, Company.sector).where(
            Company.is_active.is_(True),
            Company.security_type == "stock",
            Company.listing_status == "listed",
        )
        rows = (await self.session.execute(stmt)).all()
        return [ListedStock(id=row.id, ticker=row.ticker, name=row.display_name, sector=row.sector) for row in rows]

    async def book_equity(self, *, since_period: str) -> dict[str, float]:
        """Parent equity (TL) on each company's newest balance sheet, by ticker (total equity when
        the statement has no parent line)."""
        inputs = FinancialRatio.inputs_json
        equity = func.coalesce(
            inputs[("valuation_stocks", "parent_equity")].astext,
            inputs[("stocks", "parent_equity")].astext,
            inputs[("stocks", "total_equity")].astext,
        )
        stmt = (
            select(Company.ticker, equity.label("equity"))
            .join(Company, Company.id == FinancialRatio.company_id)
            .where(FinancialRatio.period >= since_period, equity.is_not(None))
            .distinct(FinancialRatio.company_id)
            .order_by(FinancialRatio.company_id, FinancialRatio.period.desc(), FinancialRatio.basis.desc())
        )
        rows = (await self.session.execute(stmt)).all()
        return {ticker: value for ticker, text in rows if (value := _finite(text)) is not None}

    async def ratio_rows(self, company_ids: Iterable[uuid.UUID], *, since_period: str) -> list[RatioRow]:
        """Ratio rows of ``company_ids`` for periods ``>= since_period`` ("YYYY/MM" sorts as text)."""
        ids = list(company_ids)
        if not ids:
            return []
        columns: Sequence = [getattr(FinancialRatio, name) for name in RATIO_COLUMNS]
        # Read as text (``#>>``) and parsed here: a cast in SQL would fail the whole query on one odd value.
        revenue = FinancialRatio.inputs_json[("flows", "revenue")].astext.label("revenue_text")
        template = FinancialRatio.inputs_json[("financial_template",)].astext.label("financial_template")
        stmt = select(
            FinancialRatio.company_id, FinancialRatio.period, FinancialRatio.basis, *columns, revenue, template
        ).where(
            FinancialRatio.company_id.in_(ids),
            FinancialRatio.period >= since_period,
        )
        rows = (await self.session.execute(stmt)).all()
        return [
            RatioRow(
                company_id=row.company_id,
                period=row.period,
                basis=row.basis,
                values={
                    **{name: _number(getattr(row, name)) for name in RATIO_COLUMNS},
                    "revenue": _revenue(row.revenue_text, row.financial_template),
                },
            )
            for row in rows
        ]
