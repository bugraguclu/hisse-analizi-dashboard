"""Statements presented in EUR/USD: no multiples against the TL price, no amounts passed off as TL."""

import pytest
from sqlalchemy import select

from src.adapters import fundamentals_statements as fs
from src.db.models import Company, DataQualityCheck
from src.db.repositories.fundamentals import FundamentalsRepository
from src.db.repositories.sectors import SectorRepository
from src.services import fundamentals_service as svc
from src.services.analysis_service import MarketInputs, ratio_rows

VALUATION = ("pe_ratio", "pb_ratio", "ps_ratio", "ev_ebitda")
SNAPSHOT = {"last_price": 100.0, "shares": 1_100e6, "shares_source": "market_data"}
MARKET = MarketInputs(price=100.0, implied_shares=1_100e6)


def kap_summary(currency="EUR", older_currency=None):
    """Two fiscal years, in millions of ``currency``."""
    def info(code):
        return {"presentation_unit": f"1.000.000 {code}", "multiplier": 1e6, "currency": code, "consolidation": None}

    infos = {"2025/12": info(currency), "2024/12": info(older_currency or currency)}
    return {
        "periods": ["2025/12", "2024/12"],
        "fiscal_year_end_month": 12,
        "template": "industrial",
        "source_url": "https://kap.example",
        "balance_sheet": [
            {"Item": "Toplam Varlıklar", "2025/12": 1_500e6, "2024/12": 1_400e6},
            {"Item": "Toplam Özkaynaklar", "2025/12": 400e6, "2024/12": 350e6},
            {"Item": "Ana Ortaklığa Ait Özkaynaklar", "2025/12": 400e6, "2024/12": 350e6},
            {"Item": "Ödenmiş Sermaye", "2025/12": 22e6, "2024/12": 22e6},
        ],
        "income_statement": [
            {"Item": "Hasılat", "2025/12": 2_400e6, "2024/12": 2_000e6},
            {"Item": "Net Dönem Kârı (Zararı)", "2025/12": 100e6, "2024/12": 80e6},
        ],
        "period_info": {"balance": infos, "income": infos},
    }


def live_view(facts):
    return fs.build_live_ratios_view(
        "DOCO", facts.items, template=facts.template, fiscal_year_end_month=12, snapshot=SNAPSHOT,
        sources=["KAP"], sources_by_period=facts.sources,
    )


def test_live_ratios_of_a_euro_reporter_have_no_valuation_multiples():
    view = live_view(fs.facts_from_sources(kap_summary("EUR"), None))

    assert view["currency"] == "EUR"
    assert all(view["ratios"][key] is None for key in VALUATION)
    assert view["ratios"]["net_margin"] == pytest.approx(4.17)  # same-currency ratios stay
    assert view["ratios"]["revenue_growth_yoy"] == pytest.approx(20.0)
    assert view["valuation"]["shares_outstanding"] == 1_100e6  # not the capital in EUR
    assert set(view["ttm"].values()) == {None} and view["reported"]["ttm"]["revenue"] == 2_400e6
    assert any("EUR" in note for note in view["notes"])


def test_tl_statements_are_unchanged():
    facts = fs.facts_from_sources(kap_summary("TRY"), None)
    view = live_view(facts)

    assert all("currency" not in summary for summary in facts.sources.values())
    assert view["currency"] == "TRY" and view["reported"] is None
    assert view["ratios"]["pe_ratio"] is not None and view["ttm"]["revenue"] == 2_400e6


def test_periods_in_different_currencies_are_not_compared():
    facts = fs.facts_from_sources(kap_summary("EUR", older_currency="TRY"), None)

    assert live_view(facts)["ratios"]["revenue_growth_yoy"] is None
    rows = ratio_rows(facts.items, template="industrial", market=MARKET, sources_by_period=facts.sources)
    assert all(row["revenue_growth_yoy"] is None and row["market_cap"] is None for row in rows)


def test_isyatirim_columns_are_used_only_when_they_are_in_the_kap_currency():
    def isy(scale):
        return {
            period: {
                "balance": {"TOPLAM VARLIKLAR": 1_500.0 * scale, "Özkaynaklar": 400.0 * scale},
                "income": {"Satış Gelirleri": 2_400.0 * scale, "DÖNEM KARI (ZARARI)": 100.0 * scale},
            }
            for period in ("2025/12", "2025/09")
        }

    kap = {"2025/12": {
        "balance": {"Toplam Varlıklar": 1_500.0, "Toplam Özkaynaklar": 400.0},
        "income": {"Hasılat": 2_400.0, "Net Dönem Kârı (Zararı)": 100.0},
    }}
    same = fs.build_canonical_facts(kap, isy(1.0), kap_currencies={"2025/12": "EUR"})
    converted = fs.build_canonical_facts(kap, isy(50.0), kap_currencies={"2025/12": "EUR"})

    assert {p: s.get("currency") for p, s in same.sources.items()} == {"2025/12": "EUR", "2025/09": "EUR"}
    assert {p: s.get("currency") for p, s in converted.sources.items()} == {"2025/12": "EUR"}


def test_isyatirim_interims_follow_a_change_of_currency():
    def column(scale):
        return {
            "balance": {"TOPLAM VARLIKLAR": 1_500.0 * scale, "Özkaynaklar": 400.0 * scale},
            "income": {"Satış Gelirleri": 2_400.0 * scale, "DÖNEM KARI (ZARARI)": 100.0 * scale},
        }

    def kap_column(scale):
        return {
            "balance": {"Toplam Varlıklar": 1_500.0 * scale, "Toplam Özkaynaklar": 400.0 * scale},
            "income": {"Hasılat": 2_400.0 * scale, "Net Dönem Kârı (Zararı)": 100.0 * scale},
        }

    # TL until 2024, EUR from 2025 on.
    isy = {"2025/12": column(1), "2025/09": column(1), "2024/12": column(40), "2024/09": column(40)}
    facts = fs.build_canonical_facts(
        {"2025/12": kap_column(1), "2024/12": kap_column(40)}, isy, kap_currencies={"2025/12": "EUR"}
    )

    assert {p: s.get("currency") for p, s in facts.sources.items()} == {
        "2025/12": "EUR", "2025/09": "EUR", "2024/12": None, "2024/09": None,
    }


async def test_accuracy_checks_skip_a_company_that_changed_currency(pg_session):
    company = Company(ticker="DOCO", legal_name="DO & CO", display_name="DO & CO")
    pg_session.add(company)
    await pg_session.flush()
    market = MarketInputs(price=100.0, implied_shares=1_100e6, provider_revenue_ttm=130_000e6)

    await svc.persist_refresh(pg_session, company, kap=kap_summary("EUR", older_currency="TRY"), isy=None, reference={})
    await svc.compute_company_ratios(pg_session, company, market, write_checks=True)

    # The newest TL row is a year old; TradingView's revenue is this year's.
    assert (await pg_session.execute(select(DataQualityCheck.check_name))).scalars().all() == []


async def test_stored_ratios_of_a_euro_reporter_do_not_feed_tl_readers(pg_session):
    company = Company(ticker="DOCO", legal_name="DO & CO", display_name="DO & CO")
    pg_session.add(company)
    await pg_session.flush()

    await svc.persist_refresh(pg_session, company, kap=kap_summary("EUR"), isy=None, reference={})
    await svc.compute_company_ratios(pg_session, company, MARKET, write_checks=True)
    await pg_session.commit()

    repo = FundamentalsRepository(pg_session)
    rows = await repo.ratio_rows(company.id)
    assert rows and all(getattr(row, key) is None for row in rows for key in VALUATION)
    assert rows[0].inputs_json["reported"]["currency"] == "EUR"
    # The quote strip and the screener divide the TL market cap by these.
    assert await repo.latest_ttm_earnings() == {}
    assert await SectorRepository(pg_session).book_equity(since_period="2024/01") == {}
    await pg_session.refresh(company)
    assert company.paid_in_capital is None
