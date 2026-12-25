"""Ready-made, plain-language answers to market questions — the assistant's knowledge base.

The content lives in ``knowledge.json`` next to this module (one record per topic:
``id``, ``category``, ``title``, ``answer``, ``keywords``, ``url``, ``questions``). It is loaded once
at import; nothing is fetched at question time, so a lookup costs microseconds.

How it is used:

* :func:`context_block` runs on every question *before* the model is called. Matching
  topics (and matching :mod:`~src.services.assistant.methodology` entries) are put into
  the first prompt with their source numbers, so a "what is…" question is answered in
  one model call instead of a tool round plus an answer round.
* The ``explain_methodology`` tool also searches it, for follow-ups whose wording did
  not match on its own ("peki o nasıl çalışıyor?").

Adding a topic: append a record to ``knowledge.json``. ``keywords`` are the words and
phrases people use when they ask about it (Turkish letters and capitals do not matter;
a leading ``^`` ties a phrase to the start of the question);
``url`` is the in-app page shown as the source; ``questions`` are typical ways users ask
it — they are not matched directly, but ``tests/unit/test_assistant_knowledge.py`` fails
unless each one finds its topic, so they keep the keywords honest. The same test checks
the shape and the links. ``docs/asistan-bilgi-bankasi.md`` is the readable list
(``python scripts/export_assistant_knowledge.py`` rewrites it).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.services.assistant import methodology
from src.services.assistant.citations import CitationRegistry
from src.services.event_service import fold_turkish

DATA_PATH = Path(__file__).with_name("knowledge.json")

MAX_CONTEXT_TOPICS = 3
MAX_CONTEXT_METHODS = 2
#: A lone inflected keyword in a data question ("son bilançosu ne söylüyor") is too weak to spend prompt on.
MIN_CONTEXT_SCORE = 3

_WORD_RE = re.compile(r"[a-z0-9]+")
_SPLIT_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class KnowledgeEntry:
    id: str
    category: str
    title: str
    answer: str
    url: str
    keywords: tuple[str, ...]
    questions: tuple[str, ...] = ()


def _fold(text: str) -> str:
    """Lower case, no Turkish diacritics, punctuation → spaces, padded for phrase search."""
    return " " + " ".join(_SPLIT_RE.split(fold_turkish(text).lower())).strip() + " "


def _load(path: Path) -> tuple[dict[str, str], tuple[KnowledgeEntry, ...]]:
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    categories = {str(key): str(label) for key, label in raw["categories"].items()}
    entries = tuple(
        KnowledgeEntry(
            id=item["id"],
            category=item["category"],
            title=item["title"],
            answer=item["answer"],
            url=item["url"],
            keywords=tuple(item["keywords"]),
            questions=tuple(item.get("questions", ())),
        )
        for item in raw["entries"]
    )
    return categories, entries


CATEGORIES, ENTRIES = _load(DATA_PATH)

# (entry, phrases that must open the question, phrases, single words) — folded once.
# A keyword written as "^hisse nedir" only matches at the start of the question, so
# "sığ hisse ne demek" is not answered with "Hisse nedir?".
_Indexed = tuple[KnowledgeEntry, tuple[str, ...], tuple[str, ...], tuple[str, ...]]


def _index(entry: KnowledgeEntry) -> _Indexed:
    anchored: list[str] = []
    phrases: list[str] = []
    singles: list[str] = []
    for keyword in entry.keywords:
        folded = _fold(keyword).strip()
        if keyword.startswith("^"):
            anchored.append(folded)
        elif " " in folded:
            phrases.append(folded)
        else:
            singles.append(folded)
    return entry, tuple(dict.fromkeys(anchored)), tuple(dict.fromkeys(phrases)), tuple(dict.fromkeys(singles))


_INDEX: tuple[_Indexed, ...] = tuple(_index(entry) for entry in ENTRIES)

#: Every word used in a keyword, folded: an upper-case term from this list ("VİOP", "FAVÖK")
#: is a concept, not a ticker.
VOCABULARY: frozenset[str] = frozenset(
    word for entry in ENTRIES for keyword in entry.keywords for word in _WORD_RE.findall(_fold(keyword))
)


def is_term(token: str) -> bool:
    """True when an upper-case token is a knowledge-base term rather than a ticker."""
    return _fold(token).strip() in VOCABULARY

#: Words that mark a "what is / how / why" question; with one of these a single-word
#: match is enough ("temettüler neden düştü").
_CUES = frozenset(
    "nedir demek nasil neden niye nicin anlami anlama anlamina nedeni what how why mean means "
    "quoi comment pourquoi signifie".split()
)


def _word_score(keyword: str, words: Sequence[str]) -> int:
    """3 for the exact word, 2 for its stem: Turkish adds suffixes ("temettüyü", "lotu")."""
    slack = 2 if len(keyword) < 4 else 6
    best = 0
    for word in words:
        if word == keyword:
            return 3
        if word.startswith(keyword) and len(word) - len(keyword) <= slack:
            best = 2
    return best


def _score(question: str) -> list[tuple[int, KnowledgeEntry]]:
    folded = _fold(question)
    words = _WORD_RE.findall(folded)
    cue = any(word in _CUES for word in words)
    scored: list[tuple[int, int, KnowledgeEntry]] = []
    for index, (entry, anchored, phrases, singles) in enumerate(_INDEX):
        score = 0
        for phrase in anchored:
            if folded.startswith(f" {phrase}"):
                score += 3 + phrase.count(" ") * 2
        for phrase in phrases:
            # Phrases start on a word boundary; their last word may carry a suffix.
            if f" {phrase}" in folded:
                score += 3 + phrase.count(" ") * 2
        word_scores = [hit for keyword in singles if (hit := _word_score(keyword, words))]
        if word_scores:
            score += sum(word_scores) + (1 if cue else 0)
        if score:
            scored.append((score, -index, entry))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [(score, entry) for score, _index, entry in scored]


def search(query: str, limit: int = 3, min_score: int = 2) -> list[KnowledgeEntry]:
    """Best-matching topics for a free-text question (keyword match, Turkish-insensitive)."""
    return [entry for score, entry in _score(query)[:limit] if score >= min_score]


def by_id(entry_id: str) -> KnowledgeEntry | None:
    return next((entry for entry in ENTRIES if entry.id == entry_id), None)


#: Source titles under an answer, per locale (the entries themselves are Turkish).
SOURCE_TITLE = {"tr": "Bilgi bankası: {title}", "en": "Knowledge base: {title}", "fr": "Base de connaissances : {title}"}


def source_title(entry: KnowledgeEntry, locale: str = "tr") -> str:
    return SOURCE_TITLE.get(locale, SOURCE_TITLE["tr"]).format(title=entry.title)


_BLOCK_HEADER = (
    "Bilgi bankası — Hisse Analizi'nin bu soruyla eşleşen hazır açıklamaları. Araç sonucu gibi güvenilir "
    "kaynaktır; köşeli parantezdeki sayı kaynak numarasıdır."
)
_BLOCK_FOOTER = (
    "Kullanım: Soru bir kavramı, kuralı ya da piyasanın nasıl işlediğini soruyorsa doğrudan bu açıklamalarla, "
    "araç çağırmadan, sade ve gündelik bir dille yanıtla ve kullandığın açıklamanın kaynak numarasını yaz. "
    "Yanıtı bu açıklamaların söylediğiyle sınırla: kendi bilginden kural, sayı, saat, oran, süre ya da yeni madde "
    "ekleme; en fazla 4-5 cümle yaz. Soru ayrıca güncel veri istiyorsa (fiyat, oran, bildirim, haber) o veriyi "
    "ilgili araçla al. Soruyla ilgisi olmayan açıklamaları yok say."
)
#: Sent when nothing matched: without it the model answers concept questions from memory
#: (wrong session hours, invented settlement rules).
NO_MATCH_NOTE = (
    "Hazır açıklama: bu soruyla eşleşen bir bilgi bankası kaydı bulunamadı. Soru bir borsa/piyasa kavramı ya da "
    "kuralı hakkındaysa önce explain_methodology aracıyla konuyu ara; orada da yoksa bunu söyle ve kendi bilginden "
    "saat, oran, süre ya da kural yazma."
)


def context_topics(question: str) -> list[KnowledgeEntry]:
    """The topics :func:`context_block` would put into the prompt for ``question``."""
    return [entry for score, entry in _score(question)[:MAX_CONTEXT_TOPICS] if score >= MIN_CONTEXT_SCORE]


#: "bu oran", "this ratio": the question points at the page the user has open. A bare "bu"
#: is not enough ("bu hafta takvimde ne var?" is a data question).
_DEICTIC_RE = re.compile(
    r" (bunu|bunun|buna|bununla|bunlar|bunlari) "
    r"| bu (oran|oranlar|kavram|gosterge|formul|hesap|hesaplama|deger|carpan|metrik|olcut|sayfa|konu|ne|nedir|nasil|neden) "
    r"| (this|that|the) (ratio|metric|concept|indicator|formula|multiple|measure|page|topic) "
    r"| (what|how|why) (is|does|do|are) (this|it|that) "
    r"| (ce|cet) (ratio|concept|indicateur|multiple|calcul|sujet) | cette (formule|mesure|page|notion) | c est quoi "
)
_ATLAS_PAGE_RE = re.compile(r"/atlas/[a-z0-9-]+")


def page_methods(page_path: str | None) -> list[methodology.MethodologyEntry]:
    """How-it-is-computed entries of the Atlas concept page the user has open (none elsewhere)."""
    if not page_path or not _ATLAS_PAGE_RE.fullmatch(page_path.rstrip("/")):
        return []
    path = page_path.rstrip("/")
    return [entry for entry in methodology.ENTRIES if entry.url == path][:MAX_CONTEXT_METHODS]


def page_topic(page_path: str | None) -> str | None:
    """Name of the concept whose Atlas page is open ("F/K (Fiyat / Kazanç)")."""
    methods = page_methods(page_path)
    return methods[0].title if methods else None


def refers_to_page(question: str) -> bool:
    """True when the question leans on the open page ("bu oran nasıl hesaplanıyor?")."""
    return bool(_DEICTIC_RE.search(_fold(question)))


def context(
    question: str, registry: CitationRegistry, locale: str = "tr", page_path: str | None = None
) -> tuple[str, list[dict[str, Any]]]:
    """Prompt text with the topics that match ``question`` ("" when none do), and their records.

    Every topic used is registered in ``registry`` so the model can cite it as ``[n]``. The
    records (``{"source": n, "text": …}``) let the number citer check figures taken from them.

    On an Atlas concept page a question that matched nothing by itself but points at the page
    ("bu nasıl hesaplanıyor?") gets that concept's entries, so it is answered like a question
    that named the concept.
    """
    lines: list[str] = []
    records: list[dict[str, Any]] = []
    for entry in context_topics(question):
        ref = registry.add(source_title(entry, locale), entry.url, "methodology")
        if ref is not None:
            lines.append(f"[{ref}] {entry.title} — {entry.answer}")
            records.append({"source": ref, "text": entry.answer})
    methods = methodology.search(question, limit=MAX_CONTEXT_METHODS)
    if not lines and not methods and refers_to_page(question):
        methods = page_methods(page_path)
    for method in methods:
        ref = registry.add(f"Yöntem: {method.title}", method.url, "methodology")
        if ref is not None:
            formula = f" Formül: {method.formula}." if method.formula else ""
            lines.append(f"[{ref}] Hisse Analizi'nde hesaplama: {method.title} —{formula} {method.how}")
            records.append({"source": ref, "text": f"{method.formula or ''} {method.how}"})
    if not lines:
        return "", []
    return "\n".join([_BLOCK_HEADER, *lines, _BLOCK_FOOTER]), records


def context_block(question: str, registry: CitationRegistry, locale: str = "tr", page_path: str | None = None) -> str:
    """Prompt text with the topics that match ``question`` ("" when none do)."""
    return context(question, registry, locale, page_path)[0]
