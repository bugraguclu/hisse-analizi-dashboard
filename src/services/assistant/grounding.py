"""Post-generation checks: is every factual sentence of the answer tied to a source?

The model is asked to end each factual sentence or bullet with ``[n]``. It does not
always do so: it may cite a whole list once (in its intro line) or a whole paragraph
once (at its end), or write a table. The engine then:

1. :func:`inherit_markers` — gives each uncited sentence/bullet the markers the model
   itself put on its list intro or paragraph (deterministic, no new claim);
2. :func:`attribute_numbers` — cites each sentence that states figures with the tool
   record those figures came from (matched against the actual tool results);
3. for whatever is still uncited, asks the model once to add the markers, and keeps that
   rewrite only if :func:`accept_rewrite` holds: no new word, the same numbers in the same
   order, strictly fewer uncited sentences.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: ``[3]`` / ``[2, 5]`` markers (same grammar as :mod:`citations`).
MARKER_RE = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")
_MARKERS_RUN_RE = re.compile(r"(?:\s*\[\d{1,3}(?:\s*,\s*\d{1,3})*\])+")
_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_HEADING_RE = re.compile(r"^\s*#{1,6}\s+")
_TABLE_RE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_RULE_RE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_NUMBER_RE = re.compile(r"[-−]?\d+(?:[.,]\d+)*")
_WORD_RE = re.compile(r"[^\W\d_]+")
#: Abbreviations whose full stop does not end a sentence (lower case, without the dot).
_ABBREVIATIONS = frozenset({"vb", "vs", "bkz", "ör", "örn", "yy", "yak", "etc", "e.g", "i.e", "vs", "cf", "no", "art", "mio", "mrd", "md"})


@dataclass(frozen=True)
class Audit:
    factual: int
    cited: int
    uncited: tuple[str, ...]
    has_table: bool

    @property
    def complete(self) -> bool:
        return not self.uncited and not self.has_table


def _sentences(line: str) -> list[str]:
    """Split a paragraph line into sentences; trailing ``[n]`` markers stay with their sentence."""
    out: list[str] = []
    start = 0
    for match in re.finditer(r"[.!?]((?:\s?\[\d{1,3}(?:\s*,\s*\d{1,3})*\])*)\s+(?=\S)", line):
        before = line[start : match.start()]
        last_word = re.search(r"(\S+)$", before)
        token = (last_word.group(1) if last_word else "").lower().strip("(\"'“«*_")
        if token in _ABBREVIATIONS or re.fullmatch(r"\d+", token):  # "vb." / "1." / "3.57"
            continue
        out.append(line[start : match.end()].strip())
        start = match.end()
    if line[start:].strip():
        out.append(line[start:].strip())
    return out


def _lines(text: str) -> list[str]:
    """Non-empty lines; a line holding only markers is glued to the line before it."""
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            lines.append("")
        elif _MARKERS_RUN_RE.fullmatch(line) and lines and lines[-1]:
            lines[-1] = f"{lines[-1]} {line}"
        else:
            lines.append(line)
    return lines


def _units(text: str) -> list[str]:
    units: list[str] = []
    for line in _lines(text):
        if not line or _TABLE_RULE_RE.match(line):
            continue
        if _BULLET_RE.match(line) or _TABLE_RE.match(line) or _HEADING_RE.match(line):
            units.append(line)
        else:
            units.extend(_sentences(line))
    return units


def _body(unit: str) -> str:
    return MARKER_RE.sub("", _BULLET_RE.sub("", _HEADING_RE.sub("", unit))).replace("*", "").strip()


_PERIOD_RE = re.compile(r"\b(?:19|20)\d{2}(?:[/.-](?:0?[1-9]|1[0-2])|\s?[QÇ][1-4])?\b")


def _is_label(unit: str, body: str) -> bool:
    """A title or list intro: a heading, a bold-only line, or a line ending in ':'.

    It counts as a statement anyway when it carries a figure other than a year/period
    ("Özet: fiyat 310,50 TL:" or "**Net kâr 5 milyar TL**" do; "**Enflasyon — Kasım 2026:**" does not).
    """
    stripped = MARKER_RE.sub("", unit).strip()
    titled = (
        bool(_HEADING_RE.match(unit))
        or bool(re.fullmatch(r"\*\*[^*]+\*\*\s*:?", stripped))
        or body.endswith(":")
    )
    if not titled:
        return False
    numbers = re.findall(r"\d+(?:[.,]\d+)?", _PERIOD_RE.sub("", body))
    if body.endswith(":"):
        # A list intro may carry a date range ("Nov 7 – Dec 7, 2026:"): day numbers only.
        return all(re.fullmatch(r"\d{1,2}", n) and int(n) <= 31 for n in numbers)
    return not numbers  # a bold title: only years/periods


def _is_factual(unit: str) -> bool:
    """Every sentence/bullet states something, except titles, list intros and questions."""
    body = _body(unit)
    if not body or not _WORD_RE.search(body) and not re.search(r"\d", body):
        return False
    if _is_label(unit, body):
        return False
    if body.endswith("?") and not re.search(r"\d", body):  # a question back to the user
        return False
    return True


def _ids(unit: str) -> set[int]:
    return {int(i) for m in MARKER_RE.finditer(unit) for i in m.group(1).split(",")}


def audit(text: str, known: set[int]) -> Audit:
    factual = cited = 0
    uncited: list[str] = []
    has_table = False
    for unit in _units(text):
        if _TABLE_RE.match(unit):
            has_table = True
        if not _is_factual(unit):
            continue
        factual += 1
        if _ids(unit) & known:
            cited += 1
        else:
            uncited.append(unit)
    return Audit(factual=factual, cited=cited, uncited=tuple(uncited), has_table=has_table)


def has_digits(text: str) -> bool:
    """Figures in the text; ``[n]`` markers and list numbering ("1. ...") do not count."""
    lines = (_BULLET_RE.sub("", line) for line in MARKER_RE.sub("", text).split("\n"))
    return any(re.search(r"\d", re.sub(r"\*\*\d{1,2}[.)]\s", "", line)) for line in lines)


def _marker_text(ids: list[int]) -> str:
    return "".join(f"[{i}]" for i in ids)


def _append_markers(unit: str, ids: list[int]) -> str:
    """``"Fiyat 3 TL."`` + [1] → ``"Fiyat 3 TL [1]."`` (marker before the final stop)."""
    match = re.search(r"([.!?;:]+)\s*$", unit)
    if match:
        return f"{unit[: match.start()].rstrip()} {_marker_text(ids)}{match.group(1)}"
    return f"{unit.rstrip()} {_marker_text(ids)}"


def inherit_markers(text: str, known: set[int]) -> str:
    """Give uncited factual sentences/bullets the markers their own block was cited with.

    * bullets under an intro line that carries markers (``"THYAO verileri [1]:"``);
    * sentences of a paragraph whose other sentences carry markers (the model cited the
      paragraph once, usually at its end) — the nearest following marker, else the previous.
    Nothing is added where the block has no marker of its own.
    """
    out: list[str] = []
    list_ids: list[int] = []
    parent: tuple[int, list[int]] | None = None  # (indent, markers) of the last cited bullet
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        indent = len(raw) - len(raw.lstrip())
        if line and _MARKERS_RUN_RE.fullmatch(line) and out and out[-1]:
            out[-1] = f"{out[-1]} {line}"
            continue
        if not line:
            list_ids = []
            parent = None
            out.append(line)
            continue
        if _BULLET_RE.match(line):
            ids = sorted(_ids(line) & known)
            if not ids and _is_factual(line):
                inherited = parent[1] if parent and indent > parent[0] else list_ids
                if inherited:
                    line = _append_markers(line, inherited)
                    ids = inherited
            if ids and (parent is None or indent <= parent[0]):
                parent = (indent, ids)
            out.append(" " * indent + line if indent else line)
            continue
        parent = None
        intro_ids = sorted(_ids(line) & known)
        if _body(line).endswith(":") and intro_ids:
            list_ids = intro_ids
        elif not _TABLE_RE.match(line):
            list_ids = []
        if _TABLE_RE.match(line) or _HEADING_RE.match(line):
            out.append(line)
            continue
        sentences = _sentences(line)
        cited = [sorted(_ids(s) & known) for s in sentences]
        if any(cited):
            fixed: list[str] = []
            for index, sentence in enumerate(sentences):
                if not cited[index] and _is_factual(sentence) and not _body(sentence).endswith(":"):
                    after = next((c for c in cited[index + 1 :] if c), None)
                    before = next((c for c in reversed(cited[:index]) if c), None)
                    sentence = _append_markers(sentence, after or before or [])
                fixed.append(sentence)
            line = " ".join(fixed)
        out.append(line)
    return "\n".join(out)


def _numbers(text: str) -> list[str]:
    """Numbers in reading order, sign and separators kept; markers and list numbering excluded."""
    found: list[str] = []
    for line in MARKER_RE.sub(" ", text).split("\n"):
        found.extend(n.replace("−", "-") for n in _NUMBER_RE.findall(_BULLET_RE.sub("", line)))
    return found


def _words(text: str) -> set[str]:
    return {w.casefold() for w in _WORD_RE.findall(MARKER_RE.sub(" ", text))}


#: A citation rewrite may reword a little ("dönemine aittir"), never more than this.
MAX_NEW_WORDS = 4


def accept_rewrite(original: str, rewrite: str, known: set[int]) -> bool:
    """Keep a citation rewrite only if it adds sources and changes (almost) nothing else.

    The very same numbers in the same order (sign and separators kept), no new sentence
    that brings new words, at most :data:`MAX_NEW_WORDS` words the first answer did not use, and
    strictly fewer uncited sentences (or a table turned into a list).
    """
    if not rewrite.strip() or _numbers(rewrite) != _numbers(original):
        return False
    if len(_words(rewrite) - _words(original)) > MAX_NEW_WORDS:
        return False
    new_words = _words(rewrite) - _words(original)
    if new_words and len([u for u in _units(rewrite) if _is_factual(u)]) > len([u for u in _units(original) if _is_factual(u)]):
        return False  # a new sentence with new words is a new claim (splitting one is fine)
    before, after = audit(original, known), audit(rewrite, known)
    if after.has_table and not before.has_table:
        return False
    if len(after.uncited) > len(before.uncited):
        return False
    return len(after.uncited) < len(before.uncited) or (before.has_table and not after.has_table)


def strip_unknown_markers(text: str, known: set[int]) -> str:
    """Drop ``[n]`` ids no tool returned (a marker that leads nowhere is worse than none)."""

    def keep(match: re.Match[str]) -> str:
        ids = [part.strip() for part in match.group(1).split(",")]
        valid = [i for i in ids if int(i) in known]
        return f"[{', '.join(valid)}]" if valid else ""

    cleaned = MARKER_RE.sub(keep, text)
    if cleaned == text:
        return text
    cleaned = re.sub(r"[ \t]+([.,;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return "\n".join(line.rstrip() for line in cleaned.split("\n"))


# ---------------------------------------------------------------------------
# Number → source attribution (deterministic, against the tool results)
# ---------------------------------------------------------------------------

_ANSWER_NUMBER_RE = re.compile(r"[-−]?\d+(?:[.,]\d+)*")
LONG_TEXT_CHARS = 1000
SourceIndex = dict[int, list[float]]


def _readings(token: str) -> list[tuple[float, float]]:
    """``(value, tolerance)`` readings of a number as written (Turkish or English separators)."""
    token = token.replace("−", "-")
    sign = -1.0 if token.startswith("-") else 1.0
    digits = token.lstrip("-")
    out: list[tuple[float, float]] = []

    def add(integer: str, decimals: str) -> None:
        try:
            value = float(f"{integer}.{decimals}" if decimals else integer)
        except ValueError:
            return
        out.append((sign * value, 0.5 * 10 ** -len(decimals) + 1e-9))

    if "." in digits and "," in digits:
        decimal_sep = "," if digits.rfind(",") > digits.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        integer, _, decimals = digits.replace(thousands, "").partition(decimal_sep)
        add(integer, decimals)
    elif "," in digits or "." in digits:
        sep = "," if "," in digits else "."
        parts = digits.split(sep)
        if len(parts) == 2:
            add(parts[0], parts[1])  # decimal reading: 3,81 / 3.81
        if all(len(p) == 3 for p in parts[1:]):
            add("".join(parts), "")  # thousands reading: 1.234 / 1,234
    else:
        add(digits, "")
    return out


def _walk(value: object, source: int | None, index: SourceIndex) -> None:
    if isinstance(value, dict):
        own = value.get("source")
        current = own if isinstance(own, int) and not isinstance(own, bool) else source
        for key, item in value.items():
            if key in ("source", "detail_source", "methodology_source", "methodology_sources", "statement_source"):
                continue
            _walk(item, current, index)
    elif isinstance(value, list):
        for item in value:
            _walk(item, source, index)
    elif source is not None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            index.setdefault(source, []).append(float(value))
        elif isinstance(value, str):
            # Read as written ("42,10" → 42.1, "1.250.000" → 1250000). In long texts (a full
            # KAP disclosure) small bare numbers are everywhere, so only figures with a
            # separator or 3+ digits can back an answer's number there.
            long_text = len(value) > LONG_TEXT_CHARS
            for token in _ANSWER_NUMBER_RE.findall(value):
                if long_text and len(token.lstrip("-−")) < 3:
                    continue
                index.setdefault(source, []).extend(reading for reading, _ in _readings(token))


def build_index(results: list[dict[str, object]]) -> SourceIndex:
    """Every number a tool returned, under the source id of the record it came from."""
    index: SourceIndex = {}
    for result in results:
        _walk(result, None, index)
    return index


def _matches(token: str, values: list[float]) -> bool:
    """The token, as written (rounding allowed), equals a number in the data."""
    return any(abs(v - value) <= tol for value, tol in _readings(token) for v in values)


def _significant(tokens: list[str]) -> list[str]:
    """Numbers worth matching: not list numbering, not a bare year."""
    return [t for t in tokens if not re.fullmatch(r"(?:19|20)\d{2}", t)]


def supporting_source(unit: str, index: SourceIndex, known: set[int]) -> int | None:
    """The source whose data contains most of the unit's numbers (at least half of them)."""
    tokens = _significant(_ANSWER_NUMBER_RE.findall(MARKER_RE.sub(" ", _BULLET_RE.sub("", unit))))
    if not tokens:
        return None
    best: tuple[int, int] | None = None
    for source in sorted(index):
        if source not in known:
            continue
        hits = sum(1 for token in tokens if _matches(token, index[source]))
        if hits and (best is None or hits > best[1]):
            best = (source, hits)
    if best is None or best[1] * 2 < len(tokens):
        return None
    return best[0]


def unsupported_numbers(text: str, index: SourceIndex) -> int:
    """How many numbers in the answer appear in no tool result (logged as a quality signal)."""
    values = [v for vs in index.values() for v in vs]
    count = 0
    for line in MARKER_RE.sub(" ", text).split("\n"):
        for token in _significant(_ANSWER_NUMBER_RE.findall(_BULLET_RE.sub("", line))):
            if not _matches(token, values):
                count += 1
    return count


def attribute_numbers(text: str, index: SourceIndex, known: set[int]) -> str:
    """Cite each uncited sentence/bullet that states figures with the source those figures came from."""
    out: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        indent = raw[: len(raw) - len(raw.lstrip())]
        if not line or _TABLE_RE.match(line) or _MARKERS_RUN_RE.fullmatch(line):
            out.append(raw)
            continue
        units = [line] if _BULLET_RE.match(line) or _HEADING_RE.match(line) else _sentences(line)
        fixed: list[str] = []
        for unit in units:
            if _is_factual(unit) and not _ids(unit) & known:
                source = supporting_source(unit, index, known)
                if source is not None:
                    unit = _append_markers(unit, [source])
            fixed.append(unit)
        out.append(indent + " ".join(fixed))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Deterministic clean-up before the citation checks
# ---------------------------------------------------------------------------

_CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")


def _cells(line: str) -> list[str]:
    cells = _CELL_SPLIT_RE.split(line.strip().strip("|"))
    return [re.sub(r"\s*<br\s*/?>\s*(?:[•·-]\s*)?", "; ", c).strip(" ;") for c in cells]


def tables_to_lists(text: str) -> str:
    """Markdown tables → one bullet per row (the answer format forbids tables).

    ``| Hisse | Fiyat | F/K |`` + ``| THYAO | 310,75 [1] | 3,81 |`` →
    ``- THYAO — Fiyat: 310,75 [1]; F/K: 3,81``. Nothing is added or removed except the
    table syntax, so every figure (and marker) stays where the model put it.
    """
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        if (
            _TABLE_RE.match(lines[i])
            and i + 1 < len(lines)
            and _TABLE_RULE_RE.match(lines[i + 1])
        ):
            header = [MARKER_RE.sub("", h).replace("*", "").strip() for h in _cells(lines[i])]
            i += 2
            while i < len(lines) and _TABLE_RE.match(lines[i]):
                cells = _cells(lines[i])
                first = cells[0] if cells else ""
                parts = []
                for name, value in zip(header[1:], cells[1:], strict=False):
                    if value and value not in ("-", "—"):
                        parts.append(f"{name}: {value}" if name else value)
                out.append(f"- {first} — {'; '.join(parts)}" if first and parts else f"- {first or '; '.join(parts)}")
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


_TOOL_NAME_RE = re.compile(
    r"\s*\*{0,2}`?\b(?:explain_methodology|search_kap|get_[a-z_]+)\b`?\*{0,2}"
    r"(?:\s+(?:aracıyla|aracını|aracına|aracından|aracı|tool|outil))?",
)
_FIELD_NAME_RE = re.compile(r"\s*\(`?[a-z]+(?:_[a-z]+)+`?\)")
#: A code-formatted field name (`single_quarter`) marks a sentence about the data's plumbing.
_CODE_FIELD_RE = re.compile(r"(?<!\()`[a-z]+(?:_[a-z]+)+`(?!\))")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=\S)")


def _drop_plumbing_sentences(text: str) -> str:
    if not _CODE_FIELD_RE.search(text):
        return text
    lines = []
    for line in text.split("\n"):
        if not _CODE_FIELD_RE.search(line):
            lines.append(line)
            continue
        kept = [s for s in _SENTENCE_SPLIT_RE.split(line) if not _CODE_FIELD_RE.search(s)]
        rest = " ".join(kept).rstrip()
        if rest.strip(" -*>#:") or not line.strip():
            lines.append(rest)
    return "\n".join(lines)


def scrub_internal_names(text: str) -> str:
    """Drop tool and field identifiers that leaked into the answer (``get_financial_ratios``, ``(dividend_yield)``).

    A sentence naming a code-formatted field (`` `single_quarter` ``) explains the data's
    plumbing rather than the answer, so it is dropped whole instead of left half-empty.
    """
    cleaned = _FIELD_NAME_RE.sub("", _TOOL_NAME_RE.sub("", _drop_plumbing_sentences(text)))
    if cleaned == text:
        return text
    return "\n".join(re.sub(r"[ \t]{2,}", " ", line).rstrip() for line in cleaned.split("\n"))
