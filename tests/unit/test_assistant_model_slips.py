"""Slips seen with nemotron-3.5-super-vl in the 2026-12-27 trial, and the checks that catch them."""

from __future__ import annotations

from typing import Any

import pytest

from src.services.assistant import engine, grounding

STATEMENT: list[dict[str, Any]] = [{
    "source": 3, "unit": "milyar TL", "rows": [{"item": "Net", "2026/09": 120.35}],
    "single_quarter": {"rows": [{"item": "Net", "2026/09": 70.88, "2025/09": 13.05}]},
}]


@pytest.mark.parametrize(("locale", "written", "fixed"), [
    ("en", "Net income was 70.88 million TL, up from 13,05 million TL: 57.83 million more [3].",
     "Net income was 70.88 billion TL, up from 13,05 billion TL: 57.83 billion more [3]."),
    ("tr", "Net kâr 70,88 milyon TL'dir [3].", "Net kâr 70,88 milyar TL'dir [3]."),
    ("fr", "Le bénéfice est de 70,88 millions TL [3].", "Le bénéfice est de 70,88 milliards TL [3]."),
])
def test_an_amount_written_in_the_wrong_unit_is_corrected(locale: str, written: str, fixed: str) -> None:
    assert grounding.fix_amount_units(written, STATEMENT, locale) == fixed


@pytest.mark.parametrize("text", [
    "Net kâr 70,88 milyar TL'dir [3].",
    "Sözleşme 5,25 milyon dolar [1].",  # in no tool result: left as written
    "15 milyon adet pay [1].",
])
def test_other_amounts_are_left_alone(text: str) -> None:
    assert grounding.fix_amount_units(text, STATEMENT) == text


def test_a_unit_backed_by_the_data_is_never_swapped() -> None:
    small = [{"source": 1, "market_cap_mn_try": 70.88, "net_debt_bn_try": 70.88}]
    assert grounding.fix_amount_units("Değeri 70,88 milyon TL [1].", small) == "Değeri 70,88 milyon TL [1]."
    disclosed = [*STATEMENT, {"source": 9, "text_data": "Bedel 70,88 milyon TL"}]
    assert grounding.fix_amount_units("Bedel 70,88 milyon TL [9].", disclosed) == "Bedel 70,88 milyon TL [9]."


def test_a_stray_chinese_word_is_removed() -> None:
    assert grounding.drop_foreign_script("İki yönde etkiler:一方面 kredi [1].") == "İki yönde etkiler: kredi [1]."
    assert grounding.drop_foreign_script("Kâr  arttı.") == "Kâr  arttı."


@pytest.mark.parametrize(("question", "expected"), [
    ("BIST 100 bugün kaç puan?", True),
    ("Dolar ne kadar?", True),
    ("TCMB politika faizi şu an kaç?", True),
    ("What is the current inflation rate?", True),
    ("BIST 100 nedir?", False),
    ("Enflasyon şirket bilançolarını nasıl etkiler?", False),
    ("Faiz artarsa banka kârları nasıl etkilenir?", False),
])
def test_a_market_value_is_never_answered_from_the_knowledge_base_alone(question: str, expected: bool) -> None:
    req = engine.AskRequest(question=question)
    assert engine._needs_data(req, "BIST 100: 10.234,50 puan [1]", has_knowledge=True) is expected
