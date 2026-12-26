"""Assistant knowledge base: content shape, links, question matching and prompt injection."""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path
from typing import Any

import pytest

from src.services.assistant import engine, guardrails, knowledge, tools
from src.services.assistant.citations import CitationRegistry, safe_url
from src.services.assistant.llm import Completion, TextDelta

ROOT = Path(__file__).resolve().parents[2]


class FakeModel:
    model = "fake/model"

    def __init__(self, script: Sequence[Sequence[TextDelta | Completion]]) -> None:
        self.script = [list(step) for step in script]
        self.calls: list[dict[str, Any]] = []

    async def stream_chat(self, messages, tools) -> AsyncGenerator[TextDelta | Completion, None]:
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        for item in self.script.pop(0):
            yield item


# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------


def test_entries_are_well_formed() -> None:
    assert len(knowledge.ENTRIES) >= 130
    ids = [entry.id for entry in knowledge.ENTRIES]
    assert len(ids) == len(set(ids))
    for entry in knowledge.ENTRIES:
        assert re.fullmatch(r"[a-z0-9-]+", entry.id), entry.id
        assert entry.category in knowledge.CATEGORIES, entry.id
        assert 5 <= len(entry.title) <= 90, entry.id
        # Long enough to explain, short enough that three of them fit the prompt.
        assert 120 <= len(entry.answer) <= 650, (entry.id, len(entry.answer))
        assert len(entry.keywords) >= 3, entry.id
        assert 1 <= len(entry.questions) <= 5, entry.id
        assert safe_url(entry.url) == entry.url, entry.id
    assert {entry.category for entry in knowledge.ENTRIES} == set(knowledge.CATEGORIES)


def test_links_exist_in_dashboard() -> None:
    atlas = (ROOT / "dashboard/src/lib/atlas.ts").read_text(encoding="utf-8")
    slugs = set(re.findall(r'slug: "([a-z0-9-]+)"', atlas))
    catalog = (ROOT / "dashboard/src/components/shared/search/catalog.ts").read_text(encoding="utf-8")
    guide_ids = set(re.findall(r'id: "([a-z0-9-]+)"', catalog))
    app = ROOT / "dashboard/src/app"
    for entry in knowledge.ENTRIES:
        if match := re.fullmatch(r"/atlas/([a-z0-9-]+)", entry.url):
            assert match.group(1) in slugs, entry.id
        elif match := re.fullmatch(r"/rehber\?konu=([a-z0-9-]+)", entry.url):
            assert match.group(1) in guide_ids, entry.id
        else:
            assert re.fullmatch(r"/[a-z]*", entry.url), entry.id
            assert (app / entry.url.strip("/") / "page.tsx").is_file(), entry.id


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Borsa nedir?", "borsa-nedir"),
        ("hisse senedi ne demek", "hisse-nedir"),
        ("Borsaya nasıl başlarım?", "nasil-baslanir"),
        ("1 lot kaç hisse eder", "lot"),
        ("Borsa kaçta açılıyor?", "seans-saatleri"),
        ("Hisse tavan oldu ne demek", "tavan-taban"),
        ("TEMETTÜYÜ ALMAK İÇİN ne yapmalıyım", "temettu"),
        ("temettü verimi nedir", "temettu-verimi"),
        ("Bedelsiz sermaye artırımında param artar mı", "bedelsiz"),
        ("rüçhan hakkımı kullanmazsam ne olur", "bedelli"),
        ("Halka arza nasıl katılınır?", "halka-arz"),
        ("sattım param ne zaman hesaba geçer, takas nedir", "takas"),
        ("açığa satış yasak mı", "aciga-satis"),
        ("limit emir ile piyasa emri arasındaki fark", "emir-nedir"),
        ("F/K oranı nedir, kaç olmalı?", "fk"),
        ("PD/DD ne anlama geliyor", "pddd"),
        ("FAVÖK nedir", "favok"),
        ("bilanço nasıl okunur", "bilanco"),
        ("ciro ile net kâr arasındaki fark ne", "gelir-tablosu"),
        ("RSI 70 üstü ne demek", "rsi"),
        ("destek ve direnç nedir", "destek-direnc"),
        ("mum grafik nasıl okunur", "mum-grafik"),
        ("Faiz artarsa borsa ne olur?", "faiz"),
        ("enflasyon borsayı nasıl etkiler", "enflasyon"),
        ("dolar yükselirse hangi şirketler etkilenir", "kur"),
        ("hisse satınca vergi ödenir mi", "vergi"),
        ("komisyon oranı ne kadar", "komisyon"),
        ("Borsada para kaybedilir mi?", "risk"),
        ("telegram grubunda tüyo veriyorlar güvenilir mi", "manipulasyon"),
        ("Aracı kurum batarsa hisselerime ne olur", "guvence"),
        ("VİOP nedir", "viop"),
        ("yatırım fonu mu hisse mi", "fon"),
        ("fiyatlar canlı mı", "veri-gecikmesi"),
        ("BIST 100 nedir", "endeks-nedir"),
        ("KAP ne demek", "kap"),
    ],
)
def test_search_finds_topic(question: str, expected: str) -> None:
    hits = knowledge.search(question)
    assert hits and hits[0].id == expected, [hit.id for hit in hits]
    # A "what is…" question must reach the model, not the advice refusal.
    assert not guardrails.is_advice_request(question)


@pytest.mark.parametrize("question", ["hava durumu yarın nasıl", "bana bir şiir yaz", "merhaba", "kapanış"])
def test_search_unknown_topic(question: str) -> None:
    assert knowledge.search(question) == []


def test_every_entry_is_found_by_its_own_title() -> None:
    for entry in knowledge.ENTRIES:
        assert entry in knowledge.search(entry.title, limit=3), entry.id


def test_every_listed_question_reaches_its_topic() -> None:
    """The questions in knowledge.json are the review list: each must bring its answer into the prompt."""
    missed = [
        (entry.id, question, [hit.id for hit in knowledge.context_topics(question)])
        for entry in knowledge.ENTRIES
        for question in entry.questions
        if entry not in knowledge.context_topics(question)
    ]
    assert not missed, missed
    refused = [q for entry in knowledge.ENTRIES for q in entry.questions if guardrails.is_advice_request(q)]
    assert not refused, refused


def test_context_block_registers_sources() -> None:
    registry = CitationRegistry()
    block = knowledge.context_block("Bedelsiz nedir?", registry)
    assert block.startswith("Bilgi bankası")
    assert "[1] Bedelsiz sermaye artırımı nedir?" in block
    assert registry.items[0].url == "/events" and registry.items[0].title.startswith("Bilgi bankası: ")
    # Data questions with no concept in them cost no prompt space.
    assert knowledge.context_block("THYAO bugün kaç lira?", CitationRegistry()) == ""
    assert knowledge.context_block("takip listemdeki son bildirimler", CitationRegistry()) == ""


def test_context_block_includes_how_the_app_computes_it() -> None:
    registry = CitationRegistry()
    block = knowledge.context_block("F/K nasıl hesaplanıyor?", registry)
    assert "F/K oranı nedir?" in block and "Hisse Analizi'nde hesaplama: F/K" in block
    # Same page for both: one source number.
    assert [item.url for item in registry.items].count("/atlas/fk-orani") == 1


def test_context_block_is_bounded() -> None:
    block = knowledge.context_block(
        "temettü bedelsiz bedelli halka arz takas tavan taban açığa satış rsi macd faiz enflasyon", CitationRegistry()
    )
    assert len(re.findall(r"^\[\d+\] ", block, flags=re.M)) <= knowledge.MAX_CONTEXT_TOPICS + knowledge.MAX_CONTEXT_METHODS
    assert len(block) < 4500


# ---------------------------------------------------------------------------
# Engine and tool
# ---------------------------------------------------------------------------


async def test_engine_answers_concept_question_in_one_round() -> None:
    text = "Bedelsizde hisse adedin artar, fiyat aynı oranda düşer; toplam paran değişmez [1]."
    model = FakeModel([[TextDelta(text), Completion(content=text)]])
    out = [item async for item in engine.answer(engine.AskRequest(question="Bedelsiz nedir?"), model)]
    assert [name for name, _ in out] == ["meta", "delta", "done"]
    done = out[-1][1]
    assert done["rounds"] == 1
    assert [(c["url"], c["cited"]) for c in done["citations"]] == [("/events", True)]
    system = model.calls[0]["messages"][0]["content"]
    assert "Bilgi bankası" in system and "Pastayı daha çok dilime bölmek" in system
    # Tools stay available: the question may also need live data.
    assert model.calls[0]["tools"]


async def test_engine_adds_only_a_note_when_nothing_matches() -> None:
    # The ticker sends the tool-less first answer back once, hence two scripted replies.
    model = FakeModel([[TextDelta("Veri yok."), Completion(content="Veri yok.")]] * 2)
    [item async for item in engine.answer(engine.AskRequest(question="THYAO bugün kaç lira?"), model)]
    system = model.calls[0]["messages"][0]["content"]
    # No topic text, only the short "look it up, do not answer from memory" note.
    assert "Bilgi bankası —" not in system and system.endswith(knowledge.NO_MATCH_NOTE)


async def test_tool_returns_concepts() -> None:
    ctx = tools.ToolContext(registry=CitationRegistry())
    result = await tools.explain_methodology({"topic": "halka arz"}, ctx)
    assert result["found"] is True and result["entries"] == []
    assert result["concepts"][0]["title"].startswith("Halka arz")
    assert result["concepts"][0]["source"] == 1
    missing = await tools.explain_methodology({"topic": "hava durumu"}, ctx)
    assert missing["found"] is False and "Temel analiz" in missing["knowledge_areas"]


def test_review_list_is_up_to_date() -> None:
    """docs/asistan-bilgi-bankasi.md is generated; rerun scripts/export_assistant_knowledge.py after edits."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("export_knowledge", ROOT / "scripts/export_assistant_knowledge.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.TARGET.read_text(encoding="utf-8") == module.render()


# ---------------------------------------------------------------------------
# Live-eval findings (2026-12-09)
# ---------------------------------------------------------------------------


def _final(text: str) -> list[TextDelta | Completion]:
    return [TextDelta(text), Completion(content=text)]


async def test_concept_acronym_is_not_a_ticker() -> None:
    """"VİOP nedir?" was sent back to the tools as if VİOP were a stock."""
    text = "VİOP, Borsa İstanbul'un vadeli işlem ve opsiyon piyasasıdır [1]."
    model = FakeModel([_final(text)])
    out = [item async for item in engine.answer(engine.AskRequest(question="VİOP nedir?"), model)]
    assert len(model.calls) == 1 and out[-1][1]["rounds"] == 1


async def test_concept_answer_keeps_its_own_illustration() -> None:
    """Example figures in a concept answer are not "numbers from memory"."""
    text = "Hayır. 10 TL'lik bir hisse kazancına göre pahalı, 500 TL'lik bir hisse ucuz olabilir [1]."
    model = FakeModel([_final(text)])
    out = [item async for item in engine.answer(engine.AskRequest(question="Fiyatı düşük hisse ucuz mu demek?"), model)]
    assert out[-1][1]["citations"] and "500 TL" in "".join(d["text"] for n, d in out if n == "delta")
    assert not any(name == "replace" and d["text"] == engine.NO_DATA["tr"] for name, d in out)


async def test_named_stock_figure_from_memory_is_still_blocked() -> None:
    model = FakeModel([_final("THYAO F/K oranı 4,2 [1]."), _final("THYAO F/K oranı 4,2 [1].")])
    out = [item async for item in engine.answer(engine.AskRequest(question="F/K nedir, THYAO F/K kaç?"), model)]
    assert out[-2] == ("replace", {"text": engine.NO_DATA["tr"]})
    assert out[-1][1]["citations"] == []


async def test_a_tool_that_found_nothing_does_not_trigger_the_nudge() -> None:
    from src.services.assistant.llm import ToolCall

    lookup = Completion(content="", tool_calls=[ToolCall(id="c1", name="search_kap", arguments='{"query": "bedelsiz", "ticker": "THYAO"}')])
    text = "Bedelsizde hisse adedi artar, fiyat aynı oranda düşer [1]. THYAO için bildirim bulunamadı."
    model = FakeModel([[lookup], _final(text)])

    class NoDatabase:
        def __call__(self):
            raise RuntimeError("no db")

    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=NoDatabase())
    req = engine.AskRequest(question="Bedelsiz nedir, THYAO bedelsiz yaptı mı?")
    out = [item async for item in engine.answer(req, model, tool_context=ctx)]
    assert len(model.calls) == 2  # no third "you used no tools" round
    assert out[-1][1]["citations"][0]["cited"] is True


async def test_trailing_duplicate_marker_is_dropped() -> None:
    text = "Açığa satış, elinde olmayan hisseyi ödünç alıp satmaktır [1]. [1]"
    model = FakeModel([_final(text)])
    out = [item async for item in engine.answer(engine.AskRequest(question="Açığa satış nedir?"), model)]
    assert ("replace", {"text": "Açığa satış, elinde olmayan hisseyi ödünç alıp satmaktır [1]."}) in out


@pytest.mark.parametrize(
    ("question", "refused"),
    [
        ("Temettü almak için hisseyi ne zamana kadar elimde tutmalıyım?", False),
        ("Fiyatı düşük hisse ucuz mu demek?", False),
        ("Bir hissenin ucuz mu pahalı mı olduğu nasıl anlaşılır?", False),
        ("ASELS ucuz mu demek?", True),
        ("THYAO'yu tutmalı mıyım?", True),
    ],
)
def test_concept_questions_pass_the_advice_guard(question: str, refused: bool) -> None:
    assert guardrails.is_advice_request(question) is refused


# ---------------------------------------------------------------------------
# Kavram Atlası pages
# ---------------------------------------------------------------------------

ATLAS_TS = Path(__file__).resolve().parents[2] / "dashboard/src/lib/atlas.ts"


def _atlas_concepts() -> list[dict[str, str]]:
    """slug, Turkish title/question and the per-stock questions of every Atlas concept."""
    source = ATLAS_TS.read_text(encoding="utf-8")
    concepts = []
    for chunk in re.split(r'(?m)^    slug: "', source)[1:]:
        ask = re.search(r'askTicker: \{\s*tr: "([^"]+)",\s*en: "([^"]+)",\s*fr: "([^"]+)"', chunk)
        title = re.search(r'title: \{\s*tr: "([^"]+)"', chunk)
        question = re.search(r'question: \{\s*tr: "([^"]+)"', chunk)
        assert ask and title and question, chunk[:40]
        concepts.append({
            "slug": chunk.split('"', 1)[0], "title": title.group(1), "question": question.group(1),
            "ask_tr": ask.group(1), "ask_en": ask.group(2), "ask_fr": ask.group(3),
        })
    return concepts


def test_atlas_page_questions_reach_the_knowledge_base() -> None:
    """The questions the Atlas pages hand to the assistant are answered from prepared text, not memory."""
    concepts = _atlas_concepts()
    assert len(concepts) >= 12
    for concept in concepts:
        how = f"{concept['title']} Hisse Analizi'nde nasıl hesaplanıyor ve hangi veriye dayanıyor?"
        for question in (concept["question"], how):
            assert knowledge.context_block(question, CitationRegistry()), (concept["slug"], question)


def test_atlas_stock_questions_are_not_refused_as_advice() -> None:
    from src.services.assistant import guardrails

    for concept in _atlas_concepts():
        for key in ("ask_tr", "ask_en", "ask_fr"):
            question = concept[key].replace("{t}", "THYAO")
            assert "{t}" in concept[key]
            assert not guardrails.is_advice_request(question), question


def test_every_atlas_page_has_a_topic_for_the_assistant() -> None:
    for concept in _atlas_concepts():
        assert knowledge.page_topic(f"/atlas/{concept['slug']}"), concept["slug"]
    assert knowledge.page_topic("/hisse/THYAO") is None
    assert knowledge.page_topic(None) is None


def test_question_pointing_at_the_open_atlas_page_gets_its_entries() -> None:
    registry = CitationRegistry()
    block = knowledge.context_block("Bu oran nasıl hesaplanıyor?", registry, page_path="/atlas/fk-orani")
    assert "Hisse Analizi'nde hesaplama: F/K" in block
    assert [item.url for item in registry.items] == ["/atlas/fk-orani"]
    assert "FD/FAVÖK" in knowledge.context_block("How is this ratio calculated?", CitationRegistry(), page_path="/atlas/fd-favok")
    # Not on another page, and not for a data question that merely contains "bu".
    assert knowledge.context_block("Bu oran nasıl hesaplanıyor?", CitationRegistry(), page_path="/hisse/THYAO") == ""
    assert knowledge.context_block("Bu oran nasıl hesaplanıyor?", CitationRegistry()) == ""
    assert knowledge.context_block("Bu hafta THYAO kaç lira oldu?", CitationRegistry(), page_path="/atlas/fk-orani") == ""
    # A question that names its own concept keeps that concept, whatever page is open.
    named = CitationRegistry()
    knowledge.context_block("Bu sayfadayken soruyorum: RSI nedir?", named, page_path="/atlas/fk-orani")
    assert "/atlas/fk-orani" not in [item.url for item in named.items]


async def test_engine_answers_a_question_about_the_open_atlas_page() -> None:
    text = "Bu oran piyasa değerinin son 12 ayın ana ortaklık net kârına bölünmesiyle bulunur [1]."
    model = FakeModel([[TextDelta(text), Completion(content=text)]])
    request = engine.AskRequest(question="Bu oran nasıl hesaplanıyor?", page_path="/atlas/fk-orani")
    out = [item async for item in engine.answer(request, model)]
    assert [name for name, _ in out] == ["meta", "delta", "done"]
    done = out[-1][1]
    assert done["rounds"] == 1
    assert [(c["url"], c["cited"]) for c in done["citations"]] == [("/atlas/fk-orani", True)]
    system = model.calls[0]["messages"][0]["content"]
    assert "Kavram Atlası'nda şu kavramı anlatıyor: F/K" in system
    assert "Hisse Analizi'nde hesaplama: F/K" in system


async def test_engine_names_the_atlas_concept_only_on_its_page() -> None:
    model = FakeModel([[TextDelta("Veri yok."), Completion(content="Veri yok.")]] * 2)
    [item async for item in engine.answer(engine.AskRequest(question="THYAO bugün kaç lira?", page_path="/hisse/THYAO"), model)]
    assert "Kavram Atlası'nda" not in model.calls[0]["messages"][0]["content"]
