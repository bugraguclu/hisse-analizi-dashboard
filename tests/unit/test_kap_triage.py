"""AI importance of KAP disclosures (src/services/kap_triage.py): prompt, guards, fixed forms."""

from __future__ import annotations

import json

import pytest

from src.core.enums import Severity
from src.services import kap_triage
from src.services.event_service import fixed_form_severity, rule_severity
from src.services.kap_triage import (
    MAX_SUMMARY_CHARS,
    Attachment,
    TriageError,
    TriageInput,
    build_messages,
    grounded_summary,
    parse_verdict,
    shorten_summary,
    triage,
    triage_input,
)


class FakeChat:
    model = "test-model"

    def __init__(self, answer: dict | str) -> None:
        self.answer = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        self.calls: list[list[dict]] = []

    async def complete_json(self, messages, schema, *, name="answer", max_tokens=400, temperature=0.0) -> str:
        self.calls.append(list(messages))
        assert schema["properties"]["severity"]["enum"] == ["INFO", "WATCH", "HIGH"]
        return self.answer


# --- fixed forms --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "severity"),
    [
        ("Pay Bazında Devre Kesici Bildirimi", Severity.WATCH),
        ("Finansal Rapor", Severity.HIGH),
        ("Sorumluluk Beyanı (Konsolide Olmayan)", Severity.INFO),
        ("Piyasa Yapıcılığı Kapsamında Gerçekleştirilen İşlemler Bildirimi", Severity.INFO),
        ("Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren)", Severity.INFO),
        ("İzahname-İhraççı Bİlgi Dokümanı (SPK Tarafından Onaylanan)", Severity.INFO),
        ("Temerrüt İşlemi", Severity.INFO),
        # a market-wide bulletin listed under dozens of tickers, and an already announced ex-date
        ("SPK İşlem Yasağı Nedeniyle Pay Duyurusu", Severity.INFO),
        ("Hak Kullanımı", Severity.INFO),
    ],
)
def test_fixed_forms_have_a_fixed_severity(title, severity):
    assert fixed_form_severity(title) == severity


@pytest.mark.parametrize(
    "title",
    [
        "Özel Durum Açıklaması (Genel)",
        "Pay Alım Satım Bildirimi",
        "Payların Geri Alınmasına İlişkin Bildirim",
        "Kredi Derecelendirmesi",
        "Kar Payı Dağıtım İşlemlerine İlişkin Bildirim",
        "Finansal Duran Varlık Edinimi",
    ],
)
def test_content_dependent_forms_go_to_the_model(title):
    assert fixed_form_severity(title) is None


def test_rule_severity_prefers_the_fixed_form_for_kap_only():
    # The keyword rules alone call a responsibility statement about financial reports HIGH.
    title, summary = "Sorumluluk Beyanı (Konsolide)", "2026 Yılı 9 Aylık Konsolide Finansal Raporlara İlişkin Sorumluluk Beyanı"
    assert rule_severity(title, summary, "kap") == Severity.INFO
    assert rule_severity("Pay Bazında Devre Kesici Bildirimi", None, "official_news") == Severity.INFO


# --- input and prompt -----------------------------------------------------------------


def _content(text: str, *attachments: dict) -> dict:
    return {"v": 3, "blocks": [{"type": "text", "text": text}], "attachments": list(attachments), "summary": None}


def test_attachments_keep_their_own_budget():
    long_form = "Açıklamalar " + "uzun form metni " * 2000
    pdf = {"name": "ek.pdf", "status": "text", "text": "Goldman Sachs %5 eşiğinin altına indi."}
    inp = triage_input("Pay Alım Satım Bildirimi", None, ["KRDMD"], _content(long_form, pdf))
    user = kap_triage.build_messages(inp)[1]["content"]
    assert "Goldman Sachs %5 eşiğinin altına indi." in user
    assert len(user) < kap_triage.MAX_TEXT_CHARS + kap_triage.MAX_ATTACHMENTS_CHARS + 1_000
    assert "Şirket: KRDMD" in user


def test_unreadable_and_machine_read_attachments_are_named():
    scanned = {"name": "tarama.pdf", "status": "no_text"}
    ocr = {"name": "form.pdf", "status": "ocr", "text": "Ak Portföy fonları 1.155.000 TL nominal alış yaptı."}
    inp = triage_input("Pay Alım Satım Bildirimi", None, ["SAHOL"], _content("Ek'te yer almaktadır.", scanned, ocr))
    user = kap_triage.build_messages(inp)[1]["content"]
    assert "Ek: tarama.pdf (taranmış görüntü, metni okunamadı)" in user
    assert "Ek: form.pdf (taranmış belge, görsel modelle okundu)" in user
    assert "1.155.000 TL" in user


def test_body_text_is_used_without_cached_content():
    inp = triage_input("Özel Durum Açıklaması (Genel)", "Yeni İş İlişkisi", ["TKFEN"], None, "35 milyon USD sözleşme")
    assert inp.text == "35 milyon USD sözleşme"
    assert inp.attachments == ()


def test_the_prompt_never_shows_the_rule_verdict():
    inp = TriageInput(title="Özel Durum Açıklaması (Genel)", summary="Geri alım", tickers=["X"], text="metin")
    user = kap_triage.build_messages(inp)[1]["content"]
    assert "HIGH" not in user and "WATCH" not in user and "INFO" not in user


# --- guards ---------------------------------------------------------------------------


SOURCE = "Kanal D Romanya paylarının tamamı toplam 109.000.000 Euro bedel ile 26/10/2026 tarihinde satıldı; pay %3,024."


@pytest.mark.parametrize(
    "summary",
    [
        "Kanal D Romanya payları 109.000.000 Euro'ya satıldı.",
        "Kanal D Romanya payları 109 milyon Euro'ya satıldı.",
        "Pay oranı %3,024 oldu.",
        "Satış 26/10/2026 tarihinde yapıldı.",
    ],
)
def test_grounded_summary_keeps_numbers_from_the_text(summary):
    assert grounded_summary(summary, SOURCE) == summary


@pytest.mark.parametrize(
    "summary",
    ["Kanal D Romanya payları 250 milyon Euro'ya satıldı.", "Hisse başına 4,75 TL temettü dağıtılacak."],
)
def test_grounded_summary_drops_invented_numbers(summary):
    assert grounded_summary(summary, SOURCE) is None


def test_parse_verdict():
    inp = TriageInput(title="t", summary=None, text=SOURCE)
    verdict = parse_verdict('{"summary": "Kanal D Romanya 109 milyon Euro\'ya satıldı.", "severity": "high"}', inp, "m")
    assert verdict.severity == Severity.HIGH and verdict.source == "ai" and verdict.model == "m"
    assert verdict.summary == "Kanal D Romanya 109 milyon Euro'ya satıldı."
    invented = parse_verdict('{"summary": "500 milyon Euro", "severity": "WATCH"}', inp, "m")
    assert invented.severity == Severity.WATCH and invented.summary is None
    for raw in ("", "not json", '{"summary": "x"}', '{"severity": "URGENT", "summary": ""}'):
        with pytest.raises(TriageError):
            parse_verdict(raw, inp, "m")


# --- triage ---------------------------------------------------------------------------


async def test_fixed_forms_never_reach_the_model():
    chat = FakeChat({"summary": "", "severity": "HIGH"})
    verdict = await triage(chat, TriageInput(title="Pay Bazında Devre Kesici Bildirimi", summary=None))
    assert verdict.severity == Severity.WATCH and verdict.source == "form" and verdict.summary is None
    assert chat.calls == []


async def test_content_dependent_forms_are_read_by_the_model():
    chat = FakeChat({"summary": "Goldman Sachs payını %4,97'ye indirdi.", "severity": "INFO"})
    pdf = Attachment(name="KRDMA.pdf", status="text", text="Goldman Sachs dolaylı payı %5,06'dan %4,97'ye indi.")
    inp = TriageInput(title="Pay Alım Satım Bildirimi", summary=None, tickers=["KRDMD"], attachments=[pdf])
    verdict = await triage(chat, inp)
    assert verdict.severity == Severity.INFO and verdict.source == "ai" and verdict.model == "test-model"
    assert verdict.summary == "Goldman Sachs payını %4,97'ye indirdi."
    assert "%5,06'dan %4,97'ye" in chat.calls[0][1]["content"]
    assert verdict.to_json() == {
        "v": kap_triage.TRIAGE_VERSION,
        "source": "ai",
        "model": "test-model",
        "severity": "INFO",
        "summary": "Goldman Sachs payını %4,97'ye indirdi.",
    }


# --- company line and summary length ---------------------------------------------------


def test_the_prompt_names_the_company():
    inp = triage_input(
        "Finansal Duran Varlık Edinimi", "TOGG", ["TCELL"], None, "Şirketimiz pay aldı", companies=["Turkcell"]
    )
    user = build_messages(inp)[1]["content"]
    assert "Şirket: TCELL (Turkcell)" in user


def test_a_market_wide_notice_is_shown_as_a_count():
    tickers = [f"T{i:02d}" for i in range(44)]
    user = build_messages(TriageInput(title="Duyuru", summary=None, tickers=tickers, companies=tickers))[1]["content"]
    assert "44 şirketi ilgilendiren toplu duyuru" in user
    assert "T43" not in user


def test_a_long_summary_is_cut_after_a_whole_word():
    summary = "TAB GIDA geri alım programı kapsamında " + "kelime " * 60
    cut = shorten_summary(summary)
    assert len(cut) <= MAX_SUMMARY_CHARS
    assert cut.endswith("kelime…")
    assert shorten_summary("kısa özet") == "kısa özet"
    assert grounded_summary(summary, summary) == cut
