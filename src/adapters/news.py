"""Google News RSS adapter'ı (Faz 2).

Hisse bazlı haber toplama: Google News'un halka açık RSS arama beslemesinden
başlık, kaynak URL, yayın tarihi ve kısa açıklama çeker (kullanım koşullarına
uygun — tam içerik indirilmez, yalnızca RSS meta verisi).

Kapsam: arama şirketin görünen adı, basında kullanılan adları (``PRESS_NAMES``:
"Erdemir", "THY", "Kontrolmatik"), ``companies.aliases`` ve hisse koduyla, ``when:Nd``
tarih sınırıyla yapılır. Tarih sınırı olmadan Google alaka sırasına göre yıllar öncesinin
sonuçlarını döndürür (ölçüm 2026-12-19: EREGL için 100 sonucun 98'i 30 günden eskiydi).

İlgililik: dönen her başlık yerel olarak süzülür. Fiyat/grafik sayfaları, ansiklopedi
maddeleri ve market katalogları (``_NOT_NEWS_RE``) haber sayılmaz. Kısa/genel kodlar
("AKSA" → "Mescid-i Aksa") ancak kod biçiminde geçtiğinde (büyük harf, ör.
"(AKSA)", "AKSA'da") ya da şirket adı finans bağlamıyla birlikte geçtiğinde
eşleşir. Adını içeren başka bir şirketin haberleri (``exclude_names``, ör.
AKSA için "Aksa Enerji") ve başka kuruluşlar ("Kıbrıs Türk Hava Yolları") elenir.
Spor kulübü olmayan şirketlerde spor bağlamlı başlıklar (Anadolu Efes basketbol
takımı, "Türkiye Sigorta Basketbol Süper Ligi") ve adı taşıyan başka kurumlar
("Türkiye Sigorta Birliği", "... Spor Kulübü") şirket haberi sayılmaz; adı bir spor
takımıyla aynı olan şirketlerde (AEFES) finans bağlamı aranır. Kod biçiminde geçen
başlıklar ("AEFES") her zaman eşleşir.
"""

from __future__ import annotations

import asyncio
import html
import re
import time
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import httpx
import structlog
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from src.adapters.utils import get_http_client, request_with_retry
from src.core.config import settings

logger = structlog.get_logger(__name__)

_RSS_URL = "https://news.google.com/rss/search?q={query}&hl=tr&gl=TR&ceid=TR:tr"
_TAG_RE = re.compile(r"<[^>]+>")
_MAX_AGE_DAYS = 30
_FINANCE_CONTEXT_QUERY = "(hisse OR borsa OR BIST OR KAP OR temettü OR bilanço)"
_MAX_QUERY_NAMES = 5

# Names the press uses for a company when they differ from its bulletin name
# ("Ereğli Demir Çelik" is written "Erdemir"). Searched and matched next to the display
# name and ``companies.aliases``. Multi-word names and the one-word names in
# ``_DISTINCTIVE_NAMES`` match on their own; any other one-word name needs finance context.
PRESS_NAMES: dict[str, tuple[str, ...]] = {
    "AGHOL": ("AG Anadolu Grubu", "Anadolu Grubu Holding"),
    "AHGAZ": ("Ahlatcı Doğal Gaz",),
    "AKBNK": ("Akbank",),
    "AKGRT": ("Aksigorta",),
    "ALARK": ("Alarko Holding", "Alarko"),
    "ALBRK": ("Albaraka Türk",),
    "ARCLK": ("Arçelik",),
    "ASELS": ("Aselsan",),
    "ASTOR": ("Astor Enerji",),
    "BIMAS": ("BİM Birleşik Mağazalar", "BİM Mağazaları"),
    "BRSAN": ("Borusan Boru", "Borusan Mannesmann"),
    "BRYAT": ("Borusan Yatırım",),
    "BTCIM": ("Batıçim",),
    "CCOLA": ("Coca-Cola İçecek",),
    "CIMSA": ("Çimsa",),
    "CWENE": ("CW Enerji",),
    "DOAS": ("Doğuş Otomotiv",),
    "DOHOL": ("Doğan Holding",),
    "ECILC": ("Eczacıbaşı İlaç",),
    "EKGYO": ("Emlak Konut",),
    "ENJSA": ("Enerjisa",),
    "ENKAI": ("Enka İnşaat", "ENKA"),
    "EREGL": ("Erdemir",),
    "EUPWR": ("Europower Enerji",),
    "FROTO": ("Ford Otosan",),
    "GARAN": ("Garanti BBVA", "Garanti Bankası"),
    "GUBRF": ("Gübretaş",),
    "HALKB": ("Halkbank",),
    "HEKTS": ("Hektaş",),
    "ISCTR": ("İş Bankası",),
    "ISMEN": ("İş Yatırım Menkul",),
    "KARSN": ("Karsan",),
    "KCAER": ("Kocaer Çelik",),
    "KCHOL": ("Koç Holding",),
    "KLSER": ("Kaleseramik",),
    "KONTR": ("Kontrolmatik",),
    "KRDMD": ("Kardemir",),
    "LOGO": ("Logo Yazılım",),
    "MAVI": ("Mavi Giyim",),
    "MGROS": ("Migros",),
    "MIATK": ("Mia Teknoloji",),
    "MPARK": ("MLP Sağlık", "Medical Park"),
    "ODAS": ("Odaş Elektrik",),
    "OTKAR": ("Otokar",),
    "OYAKC": ("Oyak Çimento",),
    "PETKM": ("Petkim",),
    "PGSUS": ("Pegasus Hava Yolları", "Pegasus"),
    "SAHOL": ("Sabancı Holding",),
    "SISE": ("Şişecam",),
    "SKBNK": ("Şekerbank",),
    "SMRTG": ("Smart Güneş",),
    "SOKM": ("ŞOK Marketler",),
    "TABGD": ("TAB Gıda",),
    "TAVHL": ("TAV Havalimanları",),
    "TCELL": ("Turkcell",),
    "THYAO": ("THY", "Türk Hava Yolları"),
    "TKFEN": ("Tekfen Holding", "Tekfen"),
    "TMSN": ("Tümosan",),
    "TOASO": ("Tofaş",),
    "TSKB": ("TSKB",),
    "TTKOM": ("Türk Telekom",),
    "TTRAK": ("Türk Traktör",),
    "TUKAS": ("Tukaş",),
    "TUPRS": ("Tüpraş",),
    "TURSG": ("Türkiye Sigorta",),
    "ULKER": ("Ülker Bisküvi",),
    "VAKBN": ("VakıfBank",),
    "VESBE": ("Vestel Beyaz Eşya",),
    "VESTL": ("Vestel",),
    "YEOTK": ("YEO Teknoloji",),
    "YKBNK": ("Yapı Kredi",),
    "ZOREN": ("Zorlu Enerji",),
}
# One-word names (folded) that are not everyday words, surnames or place names.
_DISTINCTIVE_NAMES = frozenset({
    "akbank", "aksigorta", "arcelik", "aselsan", "baticim", "cimsa", "enerjisa", "gubretas", "halkbank",
    "hektas", "kaleseramik", "kardemir", "karsan", "kontrolmatik", "migros", "otokar", "petkim", "sekerbank",
    "sisecam", "thy", "tofas", "tskb", "tukas", "tumosan", "tupras", "turkcell", "vakifbank", "vestel",
})
# Stock pages, encyclopaedia entries and store leaflets that Google News lists as articles.
_NOT_NEWS_RE = re.compile(
    r"hisse senedi (?:fiyati|canli)|canli grafik|hisse yorumlari|guncel yorumlar|ansiklopedi|aktuel|katalog"
    r"|news by matriks|par matriks|hisse fiyati ve grafigi"
)

# Words that make a headline about "<Name>" plausibly about the listed company
# (matched on the folded text; prefixes may carry Turkish suffixes).
_FINANCE_PREFIXES = (
    "hisse", "borsa", "temettu", "kar payi", "bilanco", "finansal", "ceyrek", "net kar", "zarar", "ciro",
    "hasilat", "ihracat", "yatirim", "sermaye", "bedelsiz", "bedelli", "halka arz", "hedef fiyat",
    "genel kurul", "yonetim kurulu", "genel mudur", "sirket", "holding", "fabrika", "uretim", "tesis",
    "kapasite", "ihale", "sozlesme", "anlasma", "siparis", "satin al", "birlesme", "devral", "kredi",
    "tahvil", "endeks", "yatirimci", "lot ", "istirak", "imza", "temerrut", "geri alim",
)
_FINANCE_WORDS = ("bist", "kap", "ceo", "pay", "kar", "kari", "karini")
_FINANCE_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(re.escape(p) for p in _FINANCE_PREFIXES)
    + r"|(?:"
    + "|".join(_FINANCE_WORDS)
    + r")(?![a-z0-9]))"
)
# Other organisations whose names contain a listed company's name; blanked before
# matching like ``exclude_names`` ("Kıbrıs Türk Hava Yolları" is not THY, a bank's broker
# writing about other shares is not the bank).
_OTHER_ORGANISATIONS = (
    "Kıbrıs Türk Hava Yolları", "Garanti BBVA Yatırım", "Garanti BBVA Portföy", "Yapı Kredi Yatırım",
    "Yapı Kredi Portföy",
)
# Listed sports clubs: match and transfer news is their business news.
SPORTS_CLUB_TICKERS = frozenset({"BJKAS", "FENER", "GSRAY", "TSPOR"})
# Companies whose name is also a sports team's name ("Anadolu Efes" basketball, the
# VakıfBank and Halkbank volleyball teams): like a
# generic one-word name, a headline counts only with finance context.
TEAM_NAME_TICKERS = frozenset({"AEFES", "HALKB", "VAKBN"})
# The name followed by one of these is another body carrying it ("Türkiye Sigorta Birliği",
# "Türk Telekom Basketbol", "... Spor Kulübü"), not the listed company.
_ORGANISATION_WORDS = (
    "birligi", "vakfi", "dernegi", "spor", "kulubu", "ligi", "super ligi", "basketbol", "voleybol", "futbol",
    "stadyumu", "arena", "muzesi", "kupasi", "open", "takimi", "basketball", "cup",
)
_ORGANISATION_AFTER_RE = re.compile(
    r"(?:['?][a-z]*)?\s+(?:" + "|".join(re.escape(w) for w in _ORGANISATION_WORDS) + r")(?![a-z0-9])"
)
# Sports context (folded). For any other company such a headline is about a team,
# league or sponsorship carrying its name (Anadolu Efes basketball, "Türkiye Sigorta
# Basketbol Süper Ligi", Türk Telekom Ankara), not about the listed company.
_SPORTS_PREFIXES = (
    "basketbol", "futbol", "voleybol", "euroleague", "eurocup", "super lig", "super cup", "sampiyonlar ligi",
    "avrupa ligi", "avrupa kupa", "milli takim", "play-off", "playoff", "final four", "final-four", "derbi",
    "galibiyet", "maglubiyet", "deplasman", "fikstur", "skorer", "teknik direktor", "antrenor", "basantrenor",
    "turnuva", "kupa", "basketball", "football", "volleyball", "sultanlar ligi", "efeler ligi", "maca dogru",
    "galatasaray", "fenerbahce", "trabzonspor", "dunya sampiyon", "sampiyonluk", "kulupler", "set verme", "fivb", "smac", "parkede",
    "filede", "yildizi",
)
_SPORTS_WORDS = (
    "mac", "maca", "macta", "maci", "macin", "macini", "macina", "macinda", "maclari", "maclar", "lig", "ligi",
    "ligde", "ligin", "mvp", "cup", "yendi", "maglup",
)
# Sports words with an everyday business meaning: "Beşiktaş'ta" is the district, and
# technology, shares and money are transferred too.
_AMBIGUOUS_SPORTS = (
    r"besiktas(?!['?]?ta(?:ki)?(?![a-z0-9]))",
    r"(?<!teknoloji )(?<!hisse )(?<!pay )(?<!para )(?<!veri )(?<!fon )transfer",
)
_SPORTS_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join([*(re.escape(p) for p in _SPORTS_PREFIXES), *_AMBIGUOUS_SPORTS])
    + r"|(?:"
    + "|".join(_SPORTS_WORDS)
    + r")(?![a-z0-9]))"
)
# Legal-form suffixes, matched on the folded name.
_LEGAL_SUFFIX_RE = re.compile(
    r"\s+(?:t\.?\s?a\.?\s?s\.?|a\.?\s?s\.?|a\.?\s?o\.?|ltd\.?(?:\s?sti\.?)?|anonim\s+(?:sirketi|ortakligi)"
    r"|sanayii?\s+ve\s+ticaret.*|ve\s+ticaret.*|ticaret\s+ve\s+sanayii?.*)\s*$"
)
_TRACKING_PARAMS = {"oc", "ved", "usg", "fbclid", "gclid", "ref", "ref_src"}

_FOLD = {
    "ı": "i", "İ": "i", "I": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g", "ü": "u", "Ü": "u",
    "ö": "o", "Ö": "o", "ç": "c", "Ç": "c", "â": "a", "Â": "a", "î": "i", "Î": "i", "û": "u", "Û": "u",
}


def _clean(text: str | None) -> str:
    """HTML etiketlerini ve entity'leri temizler."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub(" ", text))).strip()


def fold(text: str) -> str:
    """Length-preserving, case/diacritic-insensitive form of ``text`` (Turkish aware)."""
    out = []
    for ch in text:
        mapped = _FOLD.get(ch)
        if mapped is None:
            base = unicodedata.normalize("NFKD", ch)[:1]
            mapped = base.lower() if base.isascii() else "?"
        out.append(mapped)
    return "".join(out)


def company_short_name(company_name: str) -> str:
    """Name without legal-form suffixes, at most four words.

    ``"ASELSAN ELEKTRONİK SANAYİ VE TİCARET A.Ş."`` → ``"ASELSAN ELEKTRONİK"``.
    """
    name = re.sub(r"\s+", " ", (company_name or "")).strip()
    while name:
        match = _LEGAL_SUFFIX_RE.search(fold(name))
        if not match:
            break
        name = name[: match.start()].strip(" ,.-")
    return " ".join(name.split()[:4])


def news_names(ticker: str, company_name: str, aliases: Iterable[str] = ()) -> list[str]:
    """Names a headline may use for the company: display name, press names, stored aliases (unique, in that order)."""
    names: list[str] = []
    seen: set[str] = set()
    for raw in (company_short_name(company_name), *PRESS_NAMES.get(ticker.upper(), ()), *aliases):
        name = re.sub(r"\s+", " ", str(raw or "")).strip()
        key = fold(name)
        if len(key) < 3 or key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def _stands_alone(name: str) -> bool:
    """A multi-word or distinctive name identifies the company without finance context."""
    return len(name.split()) >= 2 or fold(name) in _DISTINCTIVE_NAMES


def build_query(ticker: str, company_name: str, aliases: Iterable[str] = (), days: int | None = None) -> str:
    """Google News arama sorgusu: şirketin adları VEYA hisse kodu, isteğe bağlı ``when:Nd`` tarih sınırıyla.

    Yalnızca genel, tek kelimelik adı olan şirketlerde ("Aksa") ada finans bağlamı eklenir.
    Dört harf ve kısa kodlar gündelik sözcük olabildiğinden ("MAVI", "LOGO") "KOD hisse" olarak aranır.
    """
    names = news_names(ticker, company_name, aliases)[:_MAX_QUERY_NAMES] or [ticker]
    code = f'"{ticker}"' if len(ticker) >= 5 else f'"{ticker} hisse"'
    if any(_stands_alone(n) for n in names):
        query = " OR ".join([*(f'"{n}"' for n in names), code])
    else:
        query = f'"{names[0]}" {_FINANCE_CONTEXT_QUERY} OR "{ticker} hisse"'
    return f"{query} when:{days}d" if days else query


def canonical_url(url: str) -> str:
    """Stable article URL: lower-case scheme/host, no fragment, no tracking parameters."""
    parts = urlsplit((url or "").strip())
    if not parts.scheme or not parts.netloc:
        return (url or "").strip()
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(query), ""))


def _mask(text: str, folded: str, phrase: str) -> tuple[str, str]:
    """Blank every word-bounded occurrence of ``phrase`` (folded) in both strings."""
    target = fold(phrase).strip()
    if not target:
        return text, folded
    pattern = re.compile(rf"(?<![a-z0-9]){re.escape(target)}(?![a-z0-9])")
    spans = [m.span() for m in pattern.finditer(folded)]
    if not spans:
        return text, folded
    chars, fchars = list(text), list(folded)
    for start, end in spans:
        for i in range(start, end):
            chars[i] = " "
            fchars[i] = " "
    return "".join(chars), "".join(fchars)


def is_not_news(title: str) -> bool:
    """A stock page, encyclopaedia entry or store leaflet rather than a news article."""
    return bool(_NOT_NEWS_RE.search(fold(title)))


def is_relevant(
    title: str,
    snippet: str,
    ticker: str,
    company_name: str,
    exclude_names: Iterable[str] = (),
    aliases: Iterable[str] = (),
) -> bool:
    """Is the headline about this listed company? (see module docstring)."""
    text = f"{title} \n {snippet}"
    folded = fold(text)
    for other in (*exclude_names, *_OTHER_ORGANISATIONS):
        text, folded = _mask(text, folded, other)

    code = re.escape(ticker.upper())
    if re.search(rf"(?<![A-Za-zÇĞİÖŞÜçğıöşü0-9]){code}(?![A-Za-zÇĞİÖŞÜçğıöşü0-9])", text):
        return True

    club = ticker.upper() in SPORTS_CLUB_TICKERS
    alone = False
    mentioned = False
    for candidate in news_names(ticker, company_name, aliases):
        name = fold(candidate).strip()
        hits = [
            m
            for m in re.finditer(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", folded)
            # An abbreviation ("THY", "TSKB") is written in capitals: "Dan Thy" is somebody's name.
            if (len(candidate) > 5 or not candidate.isupper() or text[m.start() : m.end()] == candidate)
            and (club or not _ORGANISATION_AFTER_RE.match(folded, m.end()))
        ]
        if hits:
            mentioned = True
            alone = alone or _stands_alone(candidate)
    if not mentioned:
        return False
    if not club and _SPORTS_RE.search(folded):
        return False
    if alone and ticker.upper() not in TEAM_NAME_TICKERS:
        return True
    return bool(_FINANCE_RE.search(f"{folded} "))


def title_tokens(text: str) -> frozenset[str]:
    """Folded words of a headline (punctuation and case ignored)."""
    return frozenset(re.sub(r"[^a-z0-9]+", " ", fold(text or "")).split())


def _published_at(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        parsed: datetime = date_parser.parse(text)
    except (ValueError, TypeError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)  # RSS pubDate is GMT
    return parsed.astimezone(timezone.utc)


def parse_feed(
    xml_text: str,
    ticker: str,
    company_name: str,
    *,
    exclude_names: Sequence[str] = (),
    aliases: Sequence[str] = (),
    limit: int = 100,
    now: datetime | None = None,
    max_age_days: int = _MAX_AGE_DAYS,
) -> list[dict]:
    """Relevant, recent, de-duplicated items (newest first) from a Google News RSS document."""
    try:
        soup = BeautifulSoup(xml_text, "xml")
    except Exception:
        soup = BeautifulSoup(xml_text, "html.parser")

    now = now or datetime.now(timezone.utc)
    oldest = now - timedelta(days=max_age_days)
    candidates: list[dict] = []
    for item in soup.find_all("item"):
        title = _clean(item.title.get_text() if item.title else None)
        link = canonical_url(item.link.get_text() if item.link else "")
        if not title or not link:
            continue

        source_tag = item.find("source")
        source_name = _clean(source_tag.get_text()) if source_tag else ""
        # Google News başlıkları genelde " - Kaynak" ekiyle gelir; ayıkla
        if source_name and title.endswith(f" - {source_name}"):
            title = title[: -len(f" - {source_name}")].strip()

        published_at = _published_at(item.pubDate.get_text() if item.pubDate else None)
        if published_at is None or published_at < oldest or published_at > now + timedelta(days=1):
            continue  # undated/implausible items are skipped, never stamped "now"

        if is_not_news(title):
            continue
        snippet = _clean(item.description.get_text() if item.description else None)
        # Google News repeats the headline (and outlet) as the description: that is not a summary.
        if not snippet or title_tokens(title) >= title_tokens(snippet.removesuffix(source_name).strip()):
            snippet = ""
        if not is_relevant(title, snippet, ticker, company_name, exclude_names, aliases):
            continue
        candidates.append(
            {
                "title": title[:512],
                "url": link[:1024],
                "snippet": snippet[:1000],
                "source_name": source_name[:200],
                "published_at": published_at,
            }
        )

    # The same story is often syndicated under several URLs: keep the earliest copy.
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    items: list[dict] = []
    for candidate in sorted(candidates, key=lambda c: c["published_at"]):
        title_key = re.sub(r"[^a-z0-9]+", " ", fold(candidate["title"])).strip()
        if candidate["url"] in seen_urls or title_key in seen_titles:
            continue
        seen_urls.add(candidate["url"])
        seen_titles.add(title_key)
        items.append(candidate)
    items.sort(key=lambda i: i["published_at"], reverse=True)
    return items[:limit]


class NewsRateLimited(Exception):
    """Google News üst üste 429 (Too Many Requests) döndürdü; tur durdurulmalı."""

    def __init__(self, retry_after: float | None = None):
        super().__init__("Google News hız sınırı (429)")
        self.retry_after = retry_after


_RETRY_PAUSE_MAX = 60.0  # şirket başına zaman aşımının (120 sn) altında kalır
_TRANSIENT_STATUSES = frozenset({500, 502, 503, 504})
_pace_state: dict = {"loop": None, "lock": None, "last": 0.0}


def _retry_after(value: str | None) -> float | None:
    """Retry-After başlığı: saniye ya da HTTP tarihi → saniye (bilinmiyorsa None)."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = date_parser.parse(value)
    except (ValueError, OverflowError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, float((when - datetime.now(timezone.utc)).total_seconds()))


async def _pace() -> None:
    """Tüm eş zamanlı görevler için Google News istekleri arasında en az ``news_request_spacing_seconds``."""
    loop = asyncio.get_running_loop()
    if _pace_state["loop"] is not loop:
        _pace_state.update(loop=loop, lock=asyncio.Lock(), last=0.0)
    async with _pace_state["lock"]:
        wait = float(settings.news_request_spacing_seconds) - (time.monotonic() - _pace_state["last"])
        if wait > 0:
            await asyncio.sleep(wait)
        _pace_state["last"] = time.monotonic()


async def fetch_news(
    ticker: str,
    company_name: str,
    limit: int = 100,
    exclude_names: Sequence[str] = (),
    aliases: Sequence[str] = (),
    days: int = _MAX_AGE_DAYS,
) -> list[dict]:
    """Bir hisse için son ``days`` günün ilgili Google News RSS sonuçlarını döndürür (yeniden eskiye).

    Dönen kayıt: {title, url, snippet, source_name, published_at (UTC)}
    429 gelirse bir kez bekleyip yeniden dener; yine 429 ise ``NewsRateLimited`` fırlatır.
    Diğer HTTP/ağ hataları da yukarı fırlatılır; worker şirketi başarısız sayar ve iş kaydına yazar.
    """
    days = max(1, min(int(days), _MAX_AGE_DAYS))
    url = _RSS_URL.format(query=quote(build_query(ticker, company_name, aliases, days)))
    for attempt in (1, 2):
        await _pace()
        try:
            # Geçici 5xx/bağlantı hatası burada bir kez yinelenir; 429'un kendi molası aşağıda.
            resp = await request_with_retry(
                get_http_client(), "GET", url, max_attempts=2, retry_statuses=_TRANSIENT_STATUSES
            )
        except httpx.HTTPError as e:
            logger.warning("news_rss_fetch_error", ticker=ticker, error=f"{type(e).__name__}: {e}")
            raise
        if resp.status_code == 429:
            wait = _retry_after(resp.headers.get("Retry-After"))
            if attempt == 1:
                pause = min(wait if wait is not None else 30.0, _RETRY_PAUSE_MAX)
                logger.info("news_rss_429_retry", ticker=ticker, wait_s=pause)
                await asyncio.sleep(pause)
                continue
            logger.warning("news_rss_429", ticker=ticker, retry_after=wait)
            raise NewsRateLimited(wait)
        try:
            resp.raise_for_status()
        except httpx.HTTPError as e:
            logger.warning("news_rss_fetch_error", ticker=ticker, error=f"{type(e).__name__}: {e}")
            raise
        return parse_feed(
            resp.text, ticker, company_name, exclude_names=exclude_names, aliases=aliases, limit=limit, max_age_days=days
        )
    return []
