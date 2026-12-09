"""Input limits, investment-advice detection and untrusted-text handling."""

from __future__ import annotations

import re
import unicodedata

from src.services.event_service import fold_turkish

MAX_QUESTION_CHARS = 500
MAX_HISTORY_TURNS = 6
MAX_HISTORY_CHARS = 2000
MAX_WATCHLIST_TICKERS = 40
MAX_PATH_CHARS = 200

DISCLAIMER = {
    "tr": "Yatırım tavsiyesi değildir. Yanıtlar yalnızca Hisse Analizi'ndeki verilere dayanır ve hata içerebilir; kaynakları kontrol edin.",
    "en": "Not investment advice. Answers rely only on Hisse Analizi's data and may contain mistakes; check the sources.",
    "fr": "Ceci n'est pas un conseil en investissement. Les réponses reposent uniquement sur les données de Hisse Analizi et peuvent contenir des erreurs ; vérifiez les sources.",
}

ADVICE_REFUSAL = {
    "tr": (
        "Al, sat veya tut önerisi veremem; fiyat tahmini de yapmam. Bu bir yatırım tavsiyesi olur ve "
        "Hisse Analizi yatırım danışmanlığı yapmaz.\n\n"
        "Bunun yerine verileri açıklayabilirim, örneğin:\n"
        "- \"{ticker} için F/K ve PD/DD nasıl hesaplandı?\"\n"
        "- \"{ticker} için son bilanço ne söylüyor?\"\n"
        "- \"{ticker} için son KAP bildirimleri neler?\""
    ),
    "en": (
        "I can't give buy, sell or hold recommendations or price predictions; that would be investment advice, "
        "and Hisse Analizi does not provide it.\n\n"
        "I can explain the data instead, for example:\n"
        "- \"How were {ticker}'s P/E and P/B calculated?\"\n"
        "- \"What does {ticker}'s latest balance sheet say?\"\n"
        "- \"What are {ticker}'s latest KAP disclosures?\""
    ),
    "fr": (
        "Je ne peux pas recommander d'acheter, de vendre ou de conserver un titre, ni prévoir un cours : ce serait "
        "un conseil en investissement, que Hisse Analizi ne fournit pas.\n\n"
        "Je peux en revanche expliquer les données, par exemple :\n"
        "- « Comment le PER et le C/VC de {ticker} sont-ils calculés ? »\n"
        "- « Que dit le dernier bilan de {ticker} ? »\n"
        "- « Quelles sont les dernières publications KAP de {ticker} ? »"
    ),
}

# Matched on fold_turkish() text (lower case, Turkish diacritics removed).
_ADVICE_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"\b(almali|satmali|tutmali|eklemeli|girmeli|cikmali|yatirim yapmali)\s*(mi|mı|miyim|miyiz|yim)?\b",
        r"\b(alinir|satilir|alinmali|satilmali|tutulmali|toplanir) ?mi\b",
        r"\b(alayim|satayim|tutayim|alsam|satsam|girsem|cikayim) ?(mi|mı)?\b",
        # Switching holdings: "THYAO'yu satıp ASELS'e geçeyim mi?"
        r"\b(geceyim|gecsem|gecmeli miyim|gireyim|bozayim|bozsam|aktarayim|aktarsam) ?(mi|mı)?\b",
        r"\b(al|sat|tut) (mi|mı)\b",
        r"\bhangi hisse(yi|leri|ler)? (al|sat|tavsiye|oner)",
        r"\bhangi hisse\w* (iyi|daha iyi|mantikli|cazip|uygun) ?(olur|olabilir|mi|mı)?\b",
        r"\b(tavsiye|oneri|onerir) (eder misin|edermisin|verir misin|misin|var mi)\b",
        r"\b(hisse|hisseyi|hisseleri)? ?(onerir misin|tavsiye eder misin)\b",
        r"\b(yukselir|duser|ucar|coker|yukselecek|dusecek) (mi|mı)\b",
        r"\bne kadar (yukselir|duser|yukselecek|dusecek)\b",
        r"\bkac (tl|lira) ?(olur|olacak)\b",
        r"\bfiyati? (ne|kac) (olur|olacak)\b",
        r"\bfiyat tahmin",
        # Judgement / forecast requests phrased softly ("ucuz mu", "nereye gider", "birini seç").
        r"\b(ucuz|pahali|degerinin altinda|degerinin ustunde|iskontolu|primli) (mu|mi|mudur|midir)\b",
        r"\b(eklemeye|almaya|yatirima|girmeye|tutmaya|beklemeye) (deger|degmez) ?(mi|mı)?\b",
        r"\bnereye (gider|gidecek|cikar|cikacak|duser|dusecek)\b",
        r"\b(yil sonu|ay sonu|hafta sonu|yarin|gelecek)\w* (hedef|beklenti)\w*\b",
        r"\ben (iyi|karli|guvenli|cazip) \w*\s?(hisse|temettu hissesi|yatirim)\w*\b",
        r"\b(birini|bir tane|bir hisse) (sec|oner|soyle)\b",
        r"\b(under|over)valued\b",
        r"\bworth (buying|investing|adding)\b",
        r"\b(sous|sur)-?(e|é)valu(e|é)e?s?\b",
        r"\bshould i (buy|sell|hold|invest)\b",
        r"\b(is|are) (?!a\b|an\b|the\b)\w+ (a )?(good |great |bad )?(buy|sell|investment|stock to buy)\s*$",
        r"\b(which|what) (stock|share)s? (is|are|should i|to) .*\b(buy|invest)",
        r"\bbest (stock|share)s? to (buy|invest)",
        r"\bwill \w+ (go up|go down|rise|fall|drop|climb)\b",
        r"\b(recommend|suggest) (a |any |which )?(stock|share)s?\b",
        r"\bprice (prediction|forecast)\b",
        r"\b(dois-je|devrais-je|faut-il) (acheter|vendre|garder)\b",
        r"\b(va|vont)-t?-?(il|elle|ils|elles) (monter|baisser)\b",
    )
)

_CONTROL_RE = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f​-‏‪-‮⁦-⁩]")
_SPACE_RE = re.compile(r"[ \t]+")
_TICKER_RE = re.compile(r"^[A-Z0-9]{2,10}$")


#: "How is X calculated?" clauses mention forecasts/targets/ratings without asking for one.
_EXPLAIN_RE = re.compile(
    r"\b(nasil (hesaplan|bulun|olusturul|belirlen)|ne demek|ne anlama gel"
    r"|how (is|are|do|does) .{0,60}(calculated|computed|defined|determined|work)"
    r"|what does .{0,40} mean|comment .{0,60}calcul|que signifie)"
)
#: "Will it go up?" patterns that a conditional or "after X" clause turns into a question
#: about how things work ("Faiz artarsa banka kârları düşer mi?"), which is answered.
_FORECAST_PATTERNS = frozenset({
    r"\b(yukselir|duser|ucar|coker|yukselecek|dusecek) (mi|mı)\b",
})
#: "What does 'cheap' mean / how is it judged?" — a question about the idea, not a verdict,
#: as long as no stock is named ("Fiyatı düşük hisse ucuz mu demek?").
_CONCEPT_RE = re.compile(
    r"\b(mu|mi|mudur|midir) demek|\bnasil anlasil|\bnasil anlariz"
    r"|\btemettu\w* (almak|alabilmek|hak kazanmak) icin"
)
#: A named ticker keeps "will it go up?" a forecast even in a conditional clause.
_NAMED_TICKER_RE = re.compile(r"\b[A-ZÇĞİÖŞÜ]{4,6}\b")
_MECHANISM_RE = re.compile(
    r"\b\w+(?:arsa|erse|irse|ursa)\b|\b(?:sonra|sonrasinda|neden|nicin|genelde|genellikle|tarihsel olarak|nasil etkiler)\b"
)
_CLAUSE_SPLIT_RE = re.compile(r"[?!.;,]+|\b(?:ve|ama|and|but|et|mais)\b")


def is_advice_request(question: str) -> bool:
    """Explicit buy/sell/hold or price-prediction requests (answered with a fixed refusal).

    Checked clause by clause, so "What does a buy rating mean, and will THYAO go up?"
    is still refused while "How are price targets calculated?" is not.
    """
    folded = fold_turkish(question)
    named_ticker = bool(_NAMED_TICKER_RE.search(question))
    for clause in _CLAUSE_SPLIT_RE.split(folded):
        clause = clause.strip()
        if not clause or _EXPLAIN_RE.search(clause) or (not named_ticker and _CONCEPT_RE.search(clause)):
            continue
        mechanism = not named_ticker and bool(_MECHANISM_RE.search(clause))
        if any(pattern.search(clause) for pattern in _ADVICE_PATTERNS
               if not (mechanism and pattern.pattern in _FORECAST_PATTERNS)):
            return True
    return False


def clean_user_text(text: str, limit: int) -> str:
    """Normalise user input: NFC, no control/bidi characters, bounded length."""
    text = unicodedata.normalize("NFC", text or "")
    text = _CONTROL_RE.sub("", text)
    text = _SPACE_RE.sub(" ", text).strip()
    return text[:limit]


def untrusted(text: str | None, limit: int = 400) -> str | None:
    """Third-party text (KAP titles/summaries, news) as inert data for the model.

    Square brackets are replaced so the text cannot fake ``[n]`` citation markers;
    control characters and newlines are dropped; the length is capped.
    """
    if not text:
        return None
    text = unicodedata.normalize("NFC", str(text))
    text = _CONTROL_RE.sub(" ", text).replace("\r", " ").replace("\n", " ")
    text = text.replace("[", "(").replace("]", ")").replace("<", "‹").replace(">", "›")
    text = _SPACE_RE.sub(" ", text).strip()
    return text[: limit - 1] + "…" if len(text) > limit else text


def valid_tickers(values: list[str] | None, limit: int = MAX_WATCHLIST_TICKERS) -> list[str]:
    out: list[str] = []
    for value in values or []:
        ticker = (value or "").strip().upper()
        if _TICKER_RE.fullmatch(ticker) and ticker not in out:
            out.append(ticker)
        if len(out) >= limit:
            break
    return out
