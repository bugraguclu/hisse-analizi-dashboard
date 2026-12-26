"""compute_financial_ratios() on labelled statements — THYAO FY2024/FY2025 figures.

Pins the label mapping, previous-year averages, D&A-inclusive EBITDA, the NUMERIC
overflow guard and "missing is None, never 0".
"""

import pytest

from src.adapters.financial_adapter import canonical_financial_items
from src.services.analysis_service import _storable, compute_financial_ratios

BS_2025 = {
    "Dönen Varlıklar": 480228499809.0,
    "  Nakit ve Nakit Benzerleri": 94673058901.0,
    "TOPLAM VARLIKLAR": 2197221560937.0,
    "Kısa Vadeli Yükümlülükler": 486461174949.0,
    "  Finansal Borçlar": 662240440386.0,
    "Uzun Vadeli Yükümlülükler": 708012748842.0,
    "Özkaynaklar": 1002747637146.0,
    "  Ana Ortaklığa Ait Özkaynaklar": 1002710223489.0,
    "  Diğer Özsermaye Kalemleri": 1234.0,  # must never be taken as total equity
    "TOPLAM KAYNAKLAR": 2197221560937.0,
}
BS_2024 = {"Özkaynaklar": 890083542807.0, "TOPLAM VARLIKLAR": 1831976887193.0}
IS_2025 = {
    "Satış Gelirleri": 1051402998015.0,
    "BRÜT KAR (ZARAR)": 171178485996.0,
    "Net Faaliyet Kar/Zararı": 69914021006.0,
    "FAALİYET KARI (ZARARI)": 99178103396.0,
    "DÖNEM KARI (ZARARI)": 129976145734.0,
    "Ana Ortaklık Payları": 130076282287.0,
}
CF_2025 = {"Amortisman Giderleri": 104188232264.0}


def _ratios(balance: dict, income: dict, cashflow: dict | None = None, previous_balance: dict | None = None) -> dict:
    previous = canonical_financial_items(balance=previous_balance) if previous_balance else None
    items = canonical_financial_items(balance=balance, income=income, cashflow=cashflow)
    return compute_financial_ratios(items, previous=previous)


def test_thyao_annual_ratios():
    ratios = _ratios(BS_2025, IS_2025, CF_2025, BS_2024)
    avg_parent_equity = (1002710223489.0 + 890083542807.0) / 2  # previous year falls back to total equity
    assert ratios["roe"] == pytest.approx(130076282287.0 / avg_parent_equity * 100, abs=0.01)
    assert ratios["roa"] == pytest.approx(129976145734.0 / ((2197221560937.0 + 1831976887193.0) / 2) * 100, abs=0.01)
    assert ratios["net_margin"] == pytest.approx(12.36, abs=0.01)
    assert ratios["gross_margin"] == pytest.approx(16.28, abs=0.01)
    assert ratios["operating_margin"] == pytest.approx(9.43, abs=0.01)
    # EBITDA = operating profit + D&A from the cash-flow statement
    ebitda = 99178103396.0 + 104188232264.0
    assert ratios["ebitda_margin"] == pytest.approx(ebitda / 1051402998015.0 * 100, abs=0.01)
    assert ratios["net_debt_ebitda"] == pytest.approx((662240440386.0 - 94673058901.0) / ebitda, abs=0.01)
    assert ratios["debt_to_equity"] == pytest.approx((486461174949.0 + 708012748842.0) / 1002747637146.0, abs=0.01)
    # Valuation multiples need market data: None, never 0.
    assert ratios["pe_ratio"] is None and ratios["pb_ratio"] is None and ratios["ps_ratio"] is None


def test_missing_depreciation_gives_no_ebitda():
    ratios = _ratios(BS_2025, IS_2025)
    assert ratios["ebitda_margin"] is None
    assert ratios["net_debt_ebitda"] is None
    assert ratios["roe"] is not None  # period-end equity when no previous year


def test_negative_equity_gives_no_roe_or_leverage():
    ratios = _ratios({**BS_2025, "Özkaynaklar": -5.0, "  Ana Ortaklığa Ait Özkaynaklar": -5.0}, IS_2025)
    assert ratios["roe"] is None and ratios["debt_to_equity"] is None


def test_values_overflowing_numeric_12_4_are_not_stored():
    ratios = _ratios(
        {"Dönen Varlıklar": 1e15, "Kısa Vadeli Yükümlülükler": 1.0, "Özkaynaklar": 10.0},
        {"Satış Gelirleri": 100.0, "BRÜT KAR (ZARAR)": 50.0},
    )
    assert _storable(ratios["current_ratio"]) is None  # 1e15 would overflow the column
    assert _storable(ratios["gross_margin"]) == 50.0
