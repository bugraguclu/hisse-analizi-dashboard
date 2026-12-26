"""Statement notes carry a code, so the site can show them in English and French."""

import re
from pathlib import Path

import pytest

from src.adapters import fundamentals_statements as fs
from src.adapters import search_adapter


def test_every_note_text_has_its_code_and_periods():
    represented = fs._NOTE_REPRESENTED.format(periods="2025/06, 2025/03")
    omitted = fs._NOTE_UNKNOWN_RESTATED.format(periods="2024/09")
    assert fs.note_codes([represented, omitted, fs._IAS29_QUARTER_NOTE, "başka bir not"]) == [
        {"code": "represented", "periods": "2025/06, 2025/03"},
        {"code": "unknown_restated", "periods": "2024/09"},
        {"code": "ias29_quarters", "periods": None},
        {"code": None, "periods": None},
    ]


def test_the_site_translates_every_code():
    source = Path("dashboard/src/components/stock/statementNotes.ts").read_text()
    assert set(re.findall(r"^  (\w+): \{$", source, re.M)) == set(fs._NOTE_CODES)


@pytest.mark.asyncio
async def test_an_empty_search_result_is_asked_again(monkeypatch):
    import borsapy

    calls = []
    monkeypatch.setattr(borsapy, "search", lambda *a, **k: calls.append(a) or [])
    assert (await search_adapter.search_symbol("yokboyle"))["results"] == []
    await search_adapter.search_symbol("yokboyle")
    assert len(calls) == 2
