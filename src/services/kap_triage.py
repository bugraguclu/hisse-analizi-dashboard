"""AI importance of a KAP disclosure, read from its full text (PDF attachments included).

The keyword rules in :mod:`src.services.event_service` see only the form name and the
company's one-line summary. They cannot tell a routine daily buyback report from the
start of a buyback programme, a rating affirmation from a downgrade, or who traded in a
"Pay Alım Satım Bildirimi" (the answer is in the PDF). This module asks the LLM for the
severity of one disclosure plus a one-sentence factual summary of what happened.

* The model sees the title, the KAP summary, the disclosure's own text and the text of
  its attachments, each within a character budget (attachments keep their own budget so
  a long form cannot push the PDF out). A scanned attachment is read by the vision model
  in the content worker (``ocr`` status, src/services/pdf_ocr.py); one it could not read
  is named as unreadable.
* Fixed forms (``event_service.FIXED_FORM_SEVERITY``) never reach the model.
* The rule verdict is not shown to the model (no anchoring); the caller keeps it as the
  fallback whenever the model is unavailable or answers out of schema.
* The summary is dropped when it states a number the disclosure does not contain.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from src.core.enums import Severity
from src.services.disclosure_content import blocks_to_text
from src.services.event_service import fixed_form_severity

#: Stored with every verdict; bump it when the prompt changes enough to re-triage.
TRIAGE_VERSION = 4

MAX_TEXT_CHARS = 4_000  # the disclosure's own form/text
MAX_ATTACHMENTS_CHARS = 7_000  # all attachments together
MAX_ATTACHMENT_CHARS = 4_000  # one attachment
MAX_SUMMARY_CHARS = 240
#: The schema lets the model run past MAX_SUMMARY_CHARS so the cut lands on a word or
#: sentence boundary here, not mid-word inside the constrained decoder.
MAX_SUMMARY_SCHEMA_CHARS = 400
MAX_LISTED_COMPANIES = 5  # a market-wide notice lists dozens of tickers

_ATTACHMENT_NOTES = {
    "no_text": "taranmış görüntü, metni okunamadı",
    "too_large": "dosya çok büyük, okunmadı",
    "unsupported": "PDF değil, okunmadı",
    "skipped": "okunmadı",
    "failed": "indirilemedi",
}

SYSTEM_PROMPT = """Sen Borsa İstanbul'da hisse takip eden bireysel yatırımcılar için KAP bildirimlerini önem düzeyine göre ayıran bir sınıflandırıcısın. Yalnızca verilen bildirim metnine dayan; metinde olmayanı varsayma, yatırım tavsiyesi verme.

Önem düzeyleri:

HIGH — hisse sahibinin aynı gün bilmesi gereken, şirketin değerini, pay sayısını, ortaklık yapısını veya payın işlem görmesini doğrudan etkileyebilecek gelişme. Örnekler:
- dönemsel finansal tabloların kendisinin açıklanması (Finansal Rapor bildirimi);
- kâr payı dağıtım kararı, önerisi veya genel kurulda onaylanan kâr payı (tutarıyla);
- bedelli, bedelsiz veya tahsisli sermaye artırımı ya da azaltımı kararı veya SPK onayı;
- yeni bir pay geri alım programının başlatılması veya yeni geri alım kararı (programın günlük işlemleri değil);
- birleşme, bölünme, devralma, önemli iştirak veya varlık alımı/satımı, pay alım teklifi, kontrol değişikliği, bunlara ilişkin görüşme veya onay;
- tutarı veya ölçeği belirtilen yeni iş sözleşmesi, ihale kazanımı, büyük sipariş; toplam bedeli yaklaşık 1 milyar TL (25 milyon dolar veya avro) ve üzerindeki yeni sözleşme (satış, tedarik, hizmet) ile iştirak veya pay alım/satım sözleşmesi her durumda HIGH;
- şirket veya payları hakkında SPK ya da Borsa tedbiri, işlem yasağı, işlem durdurma, kottan çıkarma; payın işlem gördüğü pazarın değişmesi (ör. Yıldız Pazar'dan Ana Pazar'a geçiş);
- iflas, konkordato, tasfiye; önemli dava, ceza veya soruşturma; üretimi durduran olay (yangın, kaza, doğal afet);
- yönetim kurulu başkanının veya hâkim ortağın vefatı ya da ayrılması;
- kredi notunun kendisinin bir veya daha fazla kademe indirilmesi ya da yükseltilmesi (ör. B'den B-'ye, BBB'den A-'ya); ulusal "(tr)" notlar da buna dahildir ve görünüm aynı kalsa bile HIGH'dır.

WATCH — şirkete özgü, takip etmeye değer ama tek başına belirleyici olmayan gelişme. Örnekler:
- sürmekte olan bir geri alım programı kapsamındaki günlük veya dönemsel geri alım işlemleri;
- hâkim ortak, yönetim kurulu üyesi, üst düzey yönetici, şirket ortağı olan kişiler veya bunlarla birlikte hareket eden şirketlerin pay alım/satımı;
- genel müdür, CEO veya CFO'nun atanması ya da ayrılması; yönetim kurulu başkanı seçimi;
- not aynı kalırken yalnızca görünümün (outlook) değişmesi ya da notun izlemeye alınması (ör. görünüm Durağan'dan Negatif'e, not B'de kaldı);
- aylık satış veya üretim verileri; finansal sonuçlara ilişkin şirket açıklaması veya değerlendirmesi (kâr ya da zarar ne kadar büyük olursa olsun); beklenti (guidance) güncellemesi;
- daha önce karara bağlanmış bir sermaye artırımı, birleşme veya satış sürecinin ara adımları (ör. tahsisli payların satışının tamamlanması, toptan alış satış işlemi duyurusu, SPK'ya başvuru yapılması);
- küçük ölçekli proje, lisans, yatırım veya iştirak haberleri;
- pay bazında devre kesici (payda sert fiyat hareketi), haber ve söylentilere ilişkin açıklama;
- kâr payı dağıtılmaması kararı veya önerisi (dağıtım yoksa HIGH değildir).

INFO — rutin, usule ilişkin veya tekrar niteliğindeki bildirim. Örnekler:
- borçlanma aracı, kira sertifikası, varant veya sertifika ihraç tavanı, ihraç belgesi, izahname, satışın tamamlanması, kupon/faiz oranı, itfa ve ödeme bildirimleri;
- piyasa yapıcılığı ve likidite sağlayıcılığı işlemleri;
- yatırım fonları, portföy yönetim şirketleri, bankalar, aracı kurumlar ve yabancı finansal kuruluşların (ör. Goldman Sachs, Bank of America, Merrill Lynch, Morgan Stanley, Arrowstreet, Norges Bank) ile emeklilik şirketi fonlarının bildirdiği pay alım/satımları — %5 gibi bir eşiği aşsalar bile;
- MKK'nın Özel Durumlar Tebliği 12-(4) kapsamında yayımladığı günlük pay sahipliği listeleri;
- kredi notunun ve görünümünün teyit edilmesi;
- sorumluluk beyanı, faaliyet raporu, yatırımcı sunumu, finansal sonuç bülteni veya sunumu, şirket genel bilgi formu, kurumsal yönetim ve sürdürülebilirlik raporları, finansal takvim, değerleme raporu;
- genel kurul çağrısı, nisap sağlanamadığı için ertelenmesi veya kâr payı ya da sermaye kararı içermeyen genel kurul sonucu;
- bağımsız yönetim kurulu üyesi adaylığı, ticaret sicil tescili, daha önce açıklanmış bir atamanın yürürlüğe girmesi, ihale oturum tarihi gibi takvim duyuruları;
- MKK hak kullanım ve temettü ödeme kayıtları, Takasbank temerrüt işlemleri, endeks ve fiili dolaşım oranı değişiklikleri, diğer piyasa geneli duyurular;
- %100 bağlı ortaklıkla birleşmenin tescili gibi şirketin ekonomik durumunu değiştirmeyen işlemler;
- daha önce açıklanmış bir pay devrinin, birleşmenin veya sermaye değişikliğinin ticaret siciline tescili;
- önceden açıklanmış kâr payı veya sermaye artırımının hak kullanım tarihi ve teorik fiyat duyurusu.

Kurallar:
- Karar bildirimin içeriğine göre verilir, başlığa göre değil: "Özel Durum Açıklaması (Genel)" her düzeyde olabilir; ekte (PDF) yazanlar da içeriğe dahildir.
- HIGH ile WATCH arasında kaldığında tutarı şirketin ölçeğiyle karşılaştır; küçükse veya etkisi belirsizse WATCH seç. Bir holdingin veya büyük bir şirketin birkaç milyon dolarlık şirket ya da varlık alımı HIGH değil WATCH'tır; %100 pay alınması tek başına HIGH yapmaz.
- Daha önce açıklanmış bir işlemin tamamlanması, tescili veya ara adımı yeni bir gelişme değildir; HIGH verme.
- Kredi notunda önce eski ve yeni notu karşılaştır: "X seviyesinden Y seviyesine revize edildi" ve X ile Y farklıysa not kademe değiştirmiştir, HIGH; görünümün korunması bunu değiştirmez. Yalnızca görünüm değiştiyse WATCH, ikisi de aynıysa INFO.
- Pay alım/satımında önce kimin işlem yaptığına bak: fon, banka, aracı kurum veya yabancı finansal kuruluşsa INFO; ortak, yönetici veya onlarla bağlantılı şirketse WATCH.
- Ek okunamadıysa başlığa, özete ve okunabilen metne göre karar ver.

summary alanı: bildirimde ne olduğunu anlatan tek Türkçe cümle, en fazla 200 karakter. Kim, ne yaptı, varsa tutar veya oran. Sayıları ve tarihleri metinde yazdığı gibi aktar; metinde olmayan bilgi veya yorum ("olumlu", "önemli", "al", "sat") ekleme.
- Bildirimi yapan şirketi "Şirket" satırında verilen adla an; bu satırda veya metinde geçmeyen bir şirket adı yazma.
- Program üst sınırını, azami tutarı, ayrılan fonu veya hedefi gerçekleşmiş tutar gibi yazma; tutarın ne olduğunu (gerçekleşen, azami, toplam) metindeki gibi belirt.
- Bir tarihin neye ait olduğunu (yapılmış duruşma, gelecek toplantı, ödeme günü) metinde açıkça yazmıyorsa o tarihi yazma.
- Şirket kodlarını sıralama; çok şirketi ilgilendiren duyuruda "çok sayıda şirket" de."""

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "maxLength": MAX_SUMMARY_SCHEMA_CHARS},
        "severity": {"type": "string", "enum": [s.value for s in Severity]},
    },
    "required": ["summary", "severity"],
    "additionalProperties": False,
}


class JsonChat(Protocol):
    model: str

    async def complete_json(
        self,
        messages: Sequence[dict[str, Any]],
        schema: dict[str, Any],
        *,
        name: str = ...,
        max_tokens: int = ...,
        temperature: float = ...,
    ) -> str: ...


@dataclass(frozen=True)
class Attachment:
    name: str
    status: str
    text: str = ""


@dataclass(frozen=True)
class TriageInput:
    title: str | None
    summary: str | None
    tickers: Sequence[str] = ()
    text: str = ""
    attachments: Sequence[Attachment] = field(default_factory=tuple)
    #: Company names, parallel to ``tickers`` (the model must not guess who "Şirketimiz" is).
    companies: Sequence[str] = ()

    def source_text(self) -> str:
        """Everything the model saw (the number guard checks the summary against it)."""
        parts = [self.title or "", self.summary or "", self.text, *(a.text for a in self.attachments)]
        return "\n".join(p for p in parts if p)


@dataclass(frozen=True)
class TriageVerdict:
    severity: Severity
    summary: str | None
    #: "ai" (the model read it) or "form" (a fixed form, see ``FIXED_FORM_SEVERITY``)
    source: str
    model: str | None = None
    version: int = TRIAGE_VERSION

    def to_json(self) -> dict[str, Any]:
        return {
            "v": self.version,
            "source": self.source,
            "model": self.model,
            "severity": self.severity.value,
            "summary": self.summary,
        }


class TriageError(Exception):
    """The model answered, but not with a usable verdict."""


def triage_input(
    title: str | None,
    summary: str | None,
    tickers: Sequence[str],
    content: dict[str, Any] | None,
    body_text: str | None = None,
    companies: Sequence[str] = (),
) -> TriageInput:
    """Input from a stored disclosure: ``content_json`` when cached, else ``body_text``."""
    if content:
        text = blocks_to_text(content.get("blocks") or [])
        attachments = tuple(
            Attachment(
                name=str(a.get("name") or "Ek"),
                status=str(a.get("status") or ("text" if a.get("text") else "")),
                text=str(a.get("text") or ""),
            )
            for a in content.get("attachments") or []
        )
        summary = summary or content.get("summary")
    else:
        text, attachments = body_text or "", ()
    return TriageInput(
        title=title,
        summary=summary,
        tickers=tuple(tickers),
        text=text,
        attachments=attachments,
        companies=tuple(companies),
    )


def _clip(text: str, limit: int) -> str:
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " […]"


def company_line(inp: TriageInput) -> str:
    """Who made the disclosure: tickers with names, or a count for a market-wide notice."""
    tickers = list(inp.tickers)
    if not tickers:
        return "Şirket: -"
    if len(tickers) > MAX_LISTED_COMPANIES:
        return f"Şirket: {len(tickers)} şirketi ilgilendiren toplu duyuru ({', '.join(tickers[:MAX_LISTED_COMPANIES])}, ...)"
    names = list(inp.companies) if len(inp.companies) == len(tickers) else [""] * len(tickers)
    return "Şirket: " + "; ".join(f"{t} ({n})" if n else t for t, n in zip(tickers, names, strict=True))


def build_messages(inp: TriageInput) -> list[dict[str, str]]:
    lines = [company_line(inp), f"Bildirim türü: {inp.title or '-'}"]
    if inp.summary and inp.summary.strip() != (inp.title or "").strip():
        lines.append(f"Konu: {inp.summary}")
    lines.append("")
    lines.append("Bildirim metni:")
    lines.append(_clip(inp.text, MAX_TEXT_CHARS) if inp.text.strip() else "(metin yok)")
    budget = MAX_ATTACHMENTS_CHARS
    for attachment in inp.attachments:
        if attachment.text.strip() and budget > 200:
            clipped = _clip(attachment.text, min(MAX_ATTACHMENT_CHARS, budget))
            budget -= len(clipped)
            note = " (taranmış belge, görsel modelle okundu)" if attachment.status == "ocr" else ""
            lines += ["", f"Ek: {attachment.name}{note}", clipped]
        elif attachment.status in _ATTACHMENT_NOTES:
            lines += ["", f"Ek: {attachment.name} ({_ATTACHMENT_NOTES[attachment.status]})"]
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(lines)},
    ]


_NUMBER_RE = re.compile(r"\d[\d.,]*\d|\d")
_DIGIT_SEPARATOR_RE = re.compile(r"(?<=\d)[.,  ](?=\d)")


def _digits(text: str) -> str:
    return _DIGIT_SEPARATOR_RE.sub("", text)


def grounded_summary(summary: str, source: str) -> str | None:
    """``summary`` if every number in it (two digits or more) appears in ``source``."""
    summary = re.sub(r"\s+", " ", summary).strip().strip('"')
    if not summary:
        return None
    haystack = _digits(source)
    for token in _NUMBER_RE.findall(summary):
        digits = re.sub(r"\D", "", token)
        if len(digits) >= 2 and _digits(token) not in haystack and digits not in haystack:
            return None
    return shorten_summary(summary)


def shorten_summary(summary: str, limit: int = MAX_SUMMARY_CHARS) -> str:
    """``summary`` within ``limit`` characters, cut after a whole word and marked with "…"
    (a sentence end is not trusted: Turkish ordinals such as "2. oturum" end in ". ")."""
    if len(summary) <= limit:
        return summary
    head = summary[: limit - 1]
    space = head.rfind(" ")
    head = head[:space] if space >= limit // 2 else head
    return head.rstrip(" ,;:-(") + "…"


def parse_verdict(raw: str, inp: TriageInput, model: str) -> TriageVerdict:
    try:
        data = json.loads(raw)
        severity = Severity(str(data["severity"]).upper())
    except (ValueError, KeyError, TypeError) as e:
        raise TriageError(f"unusable answer: {raw[:120]!r}") from e
    summary = data.get("summary")
    grounded = grounded_summary(summary, inp.source_text()) if isinstance(summary, str) else None
    return TriageVerdict(severity=severity, summary=grounded, source="ai", model=model)


def form_verdict(title: str | None) -> TriageVerdict | None:
    """The verdict of a fixed-form disclosure, which needs no model call."""
    severity = fixed_form_severity(title)
    return TriageVerdict(severity=severity, summary=None, source="form") if severity is not None else None


async def triage(chat: JsonChat, inp: TriageInput) -> TriageVerdict:
    """The verdict on one disclosure: the fixed form's, else the model's. Raises
    ``LLMError`` (provider) or :class:`TriageError` (answer out of schema); the caller then
    keeps the rule severity."""
    fixed = form_verdict(inp.title)
    if fixed is not None:
        return fixed
    raw = await chat.complete_json(build_messages(inp), RESPONSE_SCHEMA, name="kap_triage", max_tokens=300)
    return parse_verdict(raw, inp, chat.model)
