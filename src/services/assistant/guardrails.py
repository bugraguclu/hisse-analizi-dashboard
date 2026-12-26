"""Input limits, investment-advice detection and untrusted-text handling."""

from __future__ import annotations

import re
import unicodedata

from src.services.assistant import knowledge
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

# Everything below is matched on fold_turkish() text (lower case, Turkish diacritics removed).

#: "Will it go up?" patterns: answered when they ask how things work ("Faiz artarsa banka
#: kârları düşer mi?") or about an economic figure rather than a price ("Will inflation fall?").
_DIRECTION_RES = tuple(re.compile(p) for p in (
    r"\b(yukselir|duser|ucar|coker|yukselecek|dusecek) (mi|mı)\b",
    r"\bne kadar (yukselir|duser|yukselecek|dusecek)\b",
    r"\bwill (?:the |this )?\w+(?:'s)?(?: (?:stocks?|shares?|share price|stock price|price))? (go up|go down|rise|fall|drop|climb|increase|decrease)\b",
    r"\bwill the (?:share |stock )?price of (?:\w+ ){1,2}(go up|go down|rise|fall|drop|climb|increase|decrease)\b",
    r"\bwhere will (?!i\b|we\b)\w+ (be|trade|go|end)\b",
    r"\b(va|vont)(?:-t-(?:il|elle|ils|elles))? (monter|baisser)\b",
))
#: Year-end / tomorrow targets: a forecast for a share, a published figure for the economy.
_TARGET_RES = tuple(re.compile(p) for p in (
    r"\b(yil sonu|ay sonu|hafta sonu|yarin|gelecek)\w* (hedef|beklenti)\w*\b(?!.*\bacikla(?:n|yacak|di))",
))
#: Price-level questions; "Bedelsiz sonrası fiyat ne olur?" is arithmetic, not a forecast.
_PRICE_RES = tuple(re.compile(p) for p in (
    # "10 lot kaç TL olur?" multiplies today's price.
    r"^(?!.*\b\d+ ?(?:lot|adet)\b(?!.*\b(?:yarin|sonu|gelecek|haftaya)\b)).*\bkac (tl|lira) ?(olur|olacak)\b",
    r"\bfiyati? (ne|kac|ne kadar) (olur|olacak)\b",
    r"\b(alirsam|satarsam|girersem)\b.*\b(kazanir|kaybeder|(?:kar|zarar) eder) mi",
))
#: Asked about a stock named in the question; without one they are about rules or costs
#: ("Yurt dışı hisseleri alınabilir mi?", "Komisyon ne kadar olur?").
_NAMED_RES = tuple(re.compile(p) for p in (
    r"^\w{4,6}(?:'\w+)?(?: (?:hisse\w*|su an|simdi|bugun|(?:uzun|kisa|orta) vade\w*|bu (?:fiyat|seviye)\w*))* (?:alinabilir|satilabilir) mi\b",
    r"^\w{4,6}(?:'\w+)? ne kadar (?:olur|olacak)\b",
    r"\b\d+ ?(?:tl|lira)?(?:'\w+)? (?:olur|gorur|gecer|asar|bulur) m[iu]\b",
    r"\b(yarin|haftaya|gelecek (hafta|ay|yil)) ne (olur|olacak)\b",
    r"\bkazandir(?:ir|acak) mi\b",
    r"^(?:buy|sell|hold) or (?:buy|sell|hold)\b",
    r"\best (?:une )?bonne (?:action|affaire|valeur)\b|\best-(?:il|elle) (?:trop )?ch(?:er|ere|ère)\b",
))
_ADVICE_RES = tuple(
    re.compile(pattern)
    for pattern in (
        r"\b(almali|satmali|tutmali|eklemeli|girmeli|cikmali|yatirim yapmali)\s*(mi|mı|miyim|miyiz|yim)?\b",
        r"\b(alinir|satilir|alinmali|satilmali|tutulmali|toplanir) ?mi\b",
        r"\b(alayim|satayim|tutayim|alsam|satsam|girsem|cikayim) ?(mi|mı)?\b",
        # Switching holdings: "THYAO'yu satıp ASELS'e geçeyim mi?"
        r"\b(geceyim|gecsem|gecmeli miyim|gireyim|bozayim|bozsam|aktarayim|aktarsam) ?(mi|mı)?\b",
        r"\b(al|sat|tut) (mi|mı)\b",
        r"\b(tutmaya|almaya|satmaya|beklemeye) devam (edeyim|edelim|etmeli)\b",
        r"\b(alma|satma|alim|satim|satis) (zamani|firsati|vakti) (mi|geldi mi)\b",
        r"\b(almak|satmak|girmek) icin (iyi|dogru|uygun) (bir )?(zaman|an|seviye|fiyat)\b",
        r"\bal[ -]?sat (onerisi|tavsiyesi) (ver|yap|istiyorum|lazim)",
        r"\bportfoy\w* .*\b(ekleyeyim|alayim|koyayim)\b",
        r"\b(tavan|taban) (yapar|olur|gider) m[iu]\b",
        r"\bbu (hisse|senet)\w* (\w+ ){0,2}kazandir(ir|acak) mi\b",
        r"\b(almak|satmak|girmek|tutmak|yatirim yapmak) ((?!icin\b)\w+ ){0,2}(mantikli|dogru|iyi fikir)\b",
        r"(?<!\bborsaya )\bgirilir mi\b|\btutulur mu\b",
        # "Yurt dışından BIST'e yatırım yapılabilir mi?" asks about access, not for a verdict.
        r"^(?!.*\b(yurt ?disi|yabanci|yasinda|yasindan|yas alti)).*\byatirim yapil(ir|abilir|mali) mi\b",
        r"\byatirim yap(ayim|alim|sam)\b",
        r"\bhangi hisse\w* (\w+ ){0,2}(yukselir|yukselecek|yukselebilir|duser|dusecek|ucar|ucacak|kazandirir|kazandiracak)\b",
        r"\bhisse\w* (oner|onersene|onerin|sec|soyle|tavsiye et|tavsiye edin)\b",
        r"\bhisse (onerisi|tavsiyesi) (ver|var|ist|lazim)",
        r"\bhangi hisse(yi|leri|ler)? (al|sat|tavsiye|oner)",
        r"\bhangi hisse\w* (iyi|daha iyi|mantikli|cazip|uygun) ?(olur|olabilir|mi|mı)?\b",
        r"\b(tavsiye|oneri|onerir) (eder misin|edermisin|verir misin|misin|var mi)\b",
        r"\b(hisse|hisseyi|hisseleri)? ?(onerir misin|tavsiye eder misin)\b",
        r"\bfiyat tahmin",
        # Judgement / forecast requests phrased softly ("ucuz mu", "nereye gider", "birini seç").
        r"\b(ucuz|pahali|degerinin altinda|degerinin ustunde|iskontolu|primli) (mu|mi|mudur|midir)\b",
        r"\b(eklemeye|almaya|yatirima|girmeye|tutmaya|beklemeye) (deger|degmez) ?(mi|mı)?\b",
        r"\bnereye (gider|gidecek|cikar|cikacak|duser|dusecek)\b",
        r"\ben (iyi|karli|guvenli|cazip) \w*\s?(hisse|temettu hissesi|yatirim)\w*\b",
        r"\b(birini|bir tane|bir hisse) (sec|oner|soyle)\b",
        r"\b(under|over)valued\b",
        r"\bworth (buying|investing|adding)\b",
        r"\b(sous|sur)-?(e|é)valu(e|é)e?s?\b",
        r"\b(should|would) (i|you) (buy|sell|hold|invest)\b|\bthink i should (buy|sell|hold|invest)\b",
        r"\bgive me (a |some |any )?(stock|share|investment)s? (tip|pick|recommendation|idea)s?\b",
        r"\byour (price target|target price|target|forecast|prediction)\b",
        r"\b(is|are) (?!a\b|an\b|the\b)\w+ (a )?(good |great |bad )?(buy|sell|investment|stock to buy)( right now| now| today| currently)?\s*$",
        r"\b(is|are) (?!a\b|an\b|considered\b)(\w+ ){1,3}a (good|great|bad|safe) (buy|investment|stock)\b(?! (ratio|metric|measure|indicator|signal|rule|screener))",
        r"\b(good|right|best|bad) (time|moment) to (buy|sell|invest)\b",
        # "Are brokerage fees expensive?" is about costs, not about a share.
        r"\b(is|are) (?!a\b|an\b|considered\b|meant\b|called\b|it \w+ to (?!buy\b)|(\w+ )?(fees?|commissions?|costs?|trading|brokers?)\b)"
        r"(\w+(?:'s)? ){1,2}(too )?(cheap|expensive|overpriced|underpriced)\b",
        r"\b(which|what) (stock|share)s? (is|are|should i|to) .*\b(buy|invest)",
        r"\b(which|what) (stock|share)s? (will|could|might) .*\b(go up|rise|climb|gain)\b",
        r"\bbest (stock|share)s? (to (buy|invest)|right now|now|at the moment)",
        r"\b(recommend|suggest) (me )?(a |any |some |which )?(stock|share)s?\b",
        r"\bprice (prediction|forecast)\b",
        r"\b(dois-je|devrais-je|faut-il) (acheter|vendre|garder)\b",
        r"\bje (dois|devrais) (acheter|vendre|garder|investir)\b",
        r"\bquelles? actions? (acheter|vendre|choisir|(va|vont) (monter|baisser))\b",
        r"\bmeilleure?s? actions? (a|à|pour) (acheter|investir)\b",
        r"\b(recommande|conseille|propose|suggere|suggère)[sz]?-moi (une|des|quelques) (action|titre|valeur)",
        r"\bme (conseille|recommande)[sz]?-(vous|tu) d'(acheter|vendre|investir|garder)",
        r"\bbon moment pour (acheter|vendre|investir)\b",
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
#: "What does 'cheap' mean / how is it judged?" — a question about the idea, not a verdict,
#: as long as no stock is named ("Fiyatı düşük hisse ucuz mu demek?").
_CONCEPT_RE = re.compile(
    r"\b(mu|mi|mudur|midir) demek|\bnasil anlasil|\bnasil anlariz"
    r"|\btemettu\w* (almak|alabilmek|hak kazanmak) icin"
)
_TICKER_LIKE_RE = re.compile(r"\b[A-ZÇĞİÖŞÜ]{4,6}\b")
#: Upper-case names that are neither tickers nor knowledge-base keywords.
_INSTITUTIONS = frozenset({"TÜİK", "BDDK", "OPEC", "NATO", "TCDD", "TOKİ", "TMSF", "SWIFT"})
_MECHANISM_RE = re.compile(
    r"\b\w+(?:arsa|erse|irse|ursa|irsa|urse)\b|\b(?:sonra|sonrasinda|neden|nicin|genelde|genellikle|tarihsel olarak|nasil etkiler)\b"
)
#: What a corporate action does to the price ("Bedelsiz sonrası fiyat ne olur?").
_CORPORATE_ACTION_RE = re.compile(
    r"\b(?:bedelsiz|bedelli|bolunme|temettu|kar payi|sermaye artirim)\w*.*"
    r"\b(?:sonra|sonrasi|sonrasinda|gunu|odenince|verince|yapinca|yapilinca|\w+(?:arsa|erse|irse|ursa|irsa|urse))\b"
)
_ECONOMY_RE = re.compile(
    r"\b(?:enflasyon|tufe|ufe|faiz|merkez banka|tcmb|issizlik|gsyh|gdp|cpi|inflation|unemployment|interest|rates?\b|taux|chomage)"
)
_ASSET_RE = re.compile(
    r"\b(?:hisse|borsa|bist|endeks|senet|senedi|fiyat|altin|gumus|dolar|euro|doviz|kur\b|kuru\b|kurlar|petrol|kripto|bitcoin"
    r"|stock|share|index|price|gold|dollar|action|bourse|cours|indice)"
)
_CLAUSE_SPLIT_RE = re.compile(r"[?!.;,]+|\b(?:ve|ama|and|but|et|mais)\b")


def named_tickers(question: str) -> list[str]:
    """Upper-case tokens that can be a stock code ("TCMB", "BIST", "TÜFE" are not)."""
    return [t for t in _TICKER_LIKE_RE.findall(question) if t not in _INSTITUTIONS and not knowledge.is_term(t)]


def is_advice_request(question: str) -> bool:
    """Explicit buy/sell/hold or price-prediction requests (answered with a fixed refusal).

    Checked clause by clause, so "What does a buy rating mean, and will THYAO go up?"
    is still refused while "How are price targets calculated?" is not. A named stock keeps
    "will it go up?" a forecast even in a conditional clause.
    """
    folded = fold_turkish(question).replace("’", "'")  # phone keyboards type the curly one
    named = bool(named_tickers(question))
    for clause in _CLAUSE_SPLIT_RE.split(folded):
        clause = clause.strip()
        if not clause or _EXPLAIN_RE.search(clause) or (not named and _CONCEPT_RE.search(clause)):
            continue
        economy = not named and bool(_ECONOMY_RE.search(clause)) and not _ASSET_RE.search(clause)
        corporate_action = not named and bool(_CORPORATE_ACTION_RE.search(clause))
        mechanism = not named and bool(_MECHANISM_RE.search(clause))
        if (
            _any(_ADVICE_RES, clause)
            or (named and _any(_NAMED_RES, clause))
            or (not (economy or corporate_action or mechanism) and _any(_DIRECTION_RES, clause))
            or (not economy and _any(_TARGET_RES, clause))
            or (not corporate_action and _any(_PRICE_RES, clause))
        ):
            return True
    return False


def _any(patterns: tuple[re.Pattern[str], ...], clause: str) -> bool:
    return any(pattern.search(clause) for pattern in patterns)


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
