"""Write docs/asistan-bilgi-bankasi.md: the assistant's knowledge base as a readable list.

Run after editing ``src/services/assistant/knowledge.json``::

    python scripts/export_assistant_knowledge.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.services.assistant import knowledge  # noqa: E402

TARGET = ROOT / "docs" / "asistan-bilgi-bankasi.md"


def render() -> str:
    questions = sum(len(entry.questions) for entry in knowledge.ENTRIES)
    lines = [
        "# Asistan bilgi bankası",
        "",
        "<!-- Bu dosya scripts/export_assistant_knowledge.py ile üretilir; elle düzenlemeyin. -->",
        "",
        f"{len(knowledge.ENTRIES)} konu, {questions} örnek soru. Kaynak: `src/services/assistant/knowledge.json`.",
        "",
        "Kullanıcı bu sorulardan birini (ya da benzerini) sorduğunda, altındaki açıklama modele hazır olarak verilir.",
        "Güncel veri isteyen sorular (fiyat, oran, bildirim, haber) bu listede yoktur; onları asistan canlı veriden yanıtlar.",
        "",
    ]
    number = 0
    for key, label in knowledge.CATEGORIES.items():
        entries = [entry for entry in knowledge.ENTRIES if entry.category == key]
        lines += [f"## {label} ({len(entries)} konu)", ""]
        for entry in entries:
            number += 1
            lines += [f"### {number}. {entry.title}", ""]
            lines += [f"- {question}" for question in entry.questions]
            lines += ["", f"> {entry.answer}", "", f"Kaynak sayfası: `{entry.url}` · Kimlik: `{entry.id}`", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
    print(f"{TARGET.relative_to(ROOT)} yazıldı")
