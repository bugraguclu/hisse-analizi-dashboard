"""Google News relevance, feed parsing, classification parsing and worker helpers (no network)."""

import asyncio
from datetime import datetime, timezone

import pytest

from src.adapters import news
from src.services import news_service
from src.workers import news_worker

NOW = datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Yaklaşık 100 işgalci İsrailli, Mescid-i Aksa'ya baskın düzenledi", False),
        ("Aksa Enerji'den iki yeni adım: Van'da lisans onayı", False),
        ("KAP *** AKSA ENERJİ ÜRETİM A.Ş. *** AKSEN *** Özel Durum Açıklaması", False),
        ("Akkök Holding (AKSA) Hisse Alımını Açıklayarak Payını Artırdı", True),
        ("AKSA’da 860 bin lotluk alım yapıldı!", True),
        ("Aksa'da temettü sonrası fiyat düzenlemesi belli oldu", True),
    ],
)
def test_short_generic_names_need_code_or_finance_context(title, expected):
    assert news.is_relevant(title, "", "AKSA", "Aksa", ["Aksa Enerji"]) is expected


def test_multi_word_names_match_as_a_phrase_with_turkish_folding():
    assert news.is_relevant("Turkiye Sigorta'dan yeni ürün", "", "TURSG", "Türkiye Sigorta")
    assert not news.is_relevant("Türkiye'de sigorta sektörü büyüdü", "", "TURSG", "Türkiye Sigorta")


@pytest.mark.parametrize(
    ("title", "ticker", "name", "expected"),
    [
        # Another organisation whose name contains the company's name.
        ("Üstel'den Kıbrıs Türk Hava Yolları müjdesi", "THYAO", "Türk Hava Yolları", False),
        ("Türk Hava Yolları'ndan 50 uçaklık sipariş", "THYAO", "Türk Hava Yolları", True),
        # Teams, leagues and sponsorships carrying the company's name.
        ("Anadolu Efes, EuroLeague'de Barcelona'ya konuk olacak", "AEFES", "Anadolu Efes", False),
        ("Anadolu Efes, hazırlık maçında Zenit'i mağlup etti!", "AEFES", "Anadolu Efes", False),
        ("Türkiye Sigorta Basketbol Süper Ligi'nde play-off eşleşmeleri belli oldu", "TURSG", "Türkiye Sigorta", False),
        ("Türk Telekom Başantrenörü Erdem Can'dan açıklama", "TTKOM", "Türk Telekom", False),
        ("Anadolu Efes'in ikinci çeyrek net kârı yüzde 20 arttı", "AEFES", "Anadolu Efes", True),
        ("Anadolu Efes ihracat şampiyonu oldu", "AEFES", "Anadolu Efes", True),
        ("Anadolu Efes, Barcelona'ya konuk olacak", "AEFES", "Anadolu Efes", False),
        ("Anadolu Efes iştiraki, Tariş Üzüm'ün %60'ını 25,4 milyon USD'ye aldı", "AEFES", "Anadolu Efes", True),
        ("Türkiye Sigorta Birliği’nden hasar süreçlerinde şeffaflık vurgusu", "TURSG", "Türkiye Sigorta", False),
        ("Gloria Cup Basketball 2026 Summer Games'te şampiyon Türk Telekom", "TTKOM", "Türk Telekom", False),
        ("Turkcell ve Türk Telekom'un küresel yarışı", "TTKOM", "Türk Telekom", True),
        # The ticker code still wins, and listed clubs keep their sports news.
        ("AEFES hisseleri EuroLeague galibiyetinin ardından yükseldi", "AEFES", "Anadolu Efes", True),
        ("Fenerbahçe Futbol derbi öncesi açıklama yaptı", "FENER", "Fenerbahçe Futbol", True),
        ("Fenerbahçe Futbol Takımı, Archie ile bir araya geldi", "FENER", "Fenerbahçe Futbol", True),
        # Business news with a word that also occurs in sports news.
        ("ASELSAN'dan Endonezya ile teknoloji transferi anlaşması", "ASELS", "Aselsan", True),
        ("Koç Holding, Tüpraş'taki hisse transferini tamamladı", "KCHOL", "Koç Holding", True),
        ("Akbank'tan ücretsiz para transferi kampanyası", "AKBNK", "Akbank", True),
        ("Türk Hava Yolları, Beşiktaş’ta yeni satış ofisi açtı", "THYAO", "Türk Hava Yolları", True),
        ("Emlak Konut, Beşiktaş'taki arsasını sattı", "EKGYO", "Emlak Konut GYO", True),
        ("Türk Telekom'da transfer: Amerikalı guard imzaladı", "TTKOM", "Türk Telekom", False),
        ("Beşiktaş, Türk Telekom'u konuk ediyor", "TTKOM", "Türk Telekom", False),
        # A bank's broker writing about other shares.
        ("Garanti BBVA Yatırım, THYAO için hedef fiyatını yükseltti", "GARAN", "Garanti BBVA", False),
        ("Yapı Kredi Yatırım'dan 5 hisse önerisi", "YKBNK", "Yapı Kredi Bankası", False),
        ("Garanti BBVA'dan yatırım açıklaması", "GARAN", "Garanti BBVA", True),
    ],
)
def test_other_organisations_and_sports_teams_are_not_company_news(title, ticker, name, expected):
    assert news.is_relevant(title, "", ticker, name) is expected


def test_query_uses_company_name_and_finance_context_for_generic_names():
    assert news.build_query("THYAO", "Türk Hava Yolları") == '"Türk Hava Yolları" OR "THY" OR "THYAO"'
    assert news.build_query("AKSA", "Aksa").startswith('"Aksa" (hisse OR borsa')
    # Press names and stored aliases are searched too; short codes are everyday words ("MAVI").
    assert news.build_query("EREGL", "Ereğli Demir Çelik", days=3) == '"Ereğli Demir Çelik" OR "Erdemir" OR "EREGL" when:3d'
    assert news.build_query("MAVI", "Mavi Giyim", ["Mavi Jeans"]) == '"Mavi Giyim" OR "Mavi Jeans" OR "MAVI hisse"'
    assert news.company_short_name("ASELSAN ELEKTRONİK SANAYİ VE TİCARET A.Ş.") == "ASELSAN ELEKTRONİK"
    assert news.company_short_name("AKBANK T.A.Ş.") == "AKBANK"


@pytest.mark.parametrize(
    ("title", "ticker", "name", "expected"),
    [
        # The press name, not the bulletin name.
        ("Kontrolmatik, tahvil kupon ödemesini vade tarihinde yapamadı", "KONTR", "Kontrolmatik Teknoloji", True),
        ("THY uçağına bomba ihbarı: Zagreb Havalimanı kapatıldı", "THYAO", "Türk Hava Yolları", True),
        ("ERDEMİR ve Eren Enerji ile kritik imza", "EREGL", "Ereğli Demir Çelik", True),
        ("TikTok fenomeni Dan Thy'nin ailesi bir uyarı yayınladı", "THYAO", "Türk Hava Yolları", False),
        # "Erdemir" is also a surname: on its own it needs finance context.
        ("YENİ Partili Erdemir, Bayırlı'yı yalanladı", "EREGL", "Ereğli Demir Çelik", False),
        ("Erdemir'in üçüncü çeyrek net kârı açıklandı", "EREGL", "Ereğli Demir Çelik", True),
        # A volleyball fixture carrying the sponsor's name.
        ("Maça Doğru | Galatasaray Daikin - Türk Hava Yolları", "THYAO", "Türk Hava Yolları", False),
        # The bank's volleyball team is not the bank.
        ("VakıfBank set vermedi, liderliğini sürdürdü", "VAKBN", "Vakıflar Bankası", False),
        ("Dünya şampiyonu VakıfBank yurda döndü", "VAKBN", "Vakıflar Bankası", False),
        ("VakıfBank'ın yıldızından flaş karar: İmzayı attı", "VAKBN", "Vakıflar Bankası", False),
        ("VakıfBank'tan ihracata 2 milyar euroluk rekor finansman", "VAKBN", "Vakıflar Bankası", True),
        ("VakıfBank'ta yeni dönem: Yönetim Kurulu Başkanı Adnan Ertem oldu", "VAKBN", "Vakıflar Bankası", True),
    ],
)
def test_press_names_match_like_the_display_name(title, ticker, name, expected):
    assert news.is_relevant(title, "", ticker, name) is expected


def test_stored_aliases_are_matched():
    assert news.is_relevant("Qua Granite'ten yeni fabrika", "", "QUAGR", "Qua Granite Hayal Yapı", aliases=["Qua Granite"])
    assert not news.is_relevant("Qua Granite'ten yeni fabrika", "", "QUAGR", "Qua Granite Hayal Yapı")


@pytest.mark.parametrize(
    "title",
    [
        "KONTR Hisse Senedi Fiyatı ve Grafiği - Kontrolmatik Teknoloji Enerji ve Mühendislik A.Ş.",
        "EREGL Hisse Yorumları (EREGLI DEMIR CELIK Güncel Yorumlar)",
        "BIM MAGAZALAR Hisse Senedi Canlı Grafik",
        "Türk Hava Yolları (THY): tarihçe, kuşaklar, şirketler | PD Ansiklopedi",
        "BİM aktüel 22 Aralık kataloğu yayınlandı",
    ],
)
def test_stock_pages_and_leaflets_are_not_news(title):
    assert news.is_not_news(title)
    assert not news.is_not_news("Kontrolmatik KAP'a bildirdi: kupon ödemesi yapılamadı")


def test_canonical_url_strips_tracking_parameters():
    url = "https://News.Google.com/rss/articles/CBMiXYZ?oc=5&utm_source=x#frag"
    assert news.canonical_url(url) == "https://news.google.com/rss/articles/CBMiXYZ"


FEED = """<?xml version="1.0" encoding="UTF-8"?><rss><channel>
<item><title>Aksa'da temettü sonrası fiyat - CNBC-e</title><link>https://news.google.com/rss/articles/A?oc=5</link>
  <pubDate>Mon, 21 Sep 2026 07:00:00 GMT</pubDate><source url="https://cnbce.com">CNBC-e</source></item>
<item><title>Aksa'da temettü sonrası fiyat - Başka Site</title><link>https://news.google.com/rss/articles/B?oc=5</link>
  <pubDate>Mon, 21 Sep 2026 08:00:00 GMT</pubDate><source url="https://x.com">Başka Site</source></item>
<item><title>AKSA hisse eski haber</title><link>https://news.google.com/rss/articles/C</link>
  <pubDate>Wed, 24 Jul 2024 07:00:00 GMT</pubDate></item>
<item><title>AKSA hisse tarihsiz</title><link>https://news.google.com/rss/articles/D</link></item>
<item><title>Mescid-i Aksa'da gerginlik</title><link>https://news.google.com/rss/articles/E</link>
  <pubDate>Tue, 22 Sep 2026 07:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_parse_feed_filters_irrelevant_old_undated_and_duplicate_items():
    items = news.parse_feed(FEED, "AKSA", "Aksa", now=NOW)

    # A and B are the same syndicated headline → the earliest copy (A) is kept.
    assert [i["url"] for i in items] == ["https://news.google.com/rss/articles/A"]
    assert items[0]["title"] == "Aksa'da temettü sonrası fiyat"
    assert items[0]["published_at"] == datetime(2026, 9, 21, 7, 0, tzinfo=timezone.utc)


def test_feed_description_that_repeats_the_headline_is_not_kept_as_a_summary():
    feed = FEED.replace("</item>", "<description>&lt;a href=\"x\"&gt;Aksa'da temettü sonrası fiyat&lt;/a&gt; CNBC-e</description></item>", 1)
    assert news.parse_feed(feed, "AKSA", "Aksa", now=NOW)[0]["snippet"] == ""


def _row(title, hour, source="A", tickers=("THYAO",)):
    return news_service.NewsRow(
        title=title, url=f"https://example.com/{hour}-{source}", source_name=source,
        published_at=datetime(2026, 12, 13, hour, 0, tzinfo=timezone.utc), tickers=list(tickers),
    )


def test_cluster_folds_copies_of_a_story_into_the_earliest_article():
    rows = [
        _row("THY’de zemzem suyu taşımak ücretli mi? Türk Hava Yolları’ndan 100 dolar iddiasına açıklama", 9, "Haberton"),
        _row("Türk Hava Yolları'ndan 'zemzem taşımak için 100 dolar' iddiasına açıklama", 3, "Türkiye", ("THYAO", "PGSUS")),
        _row("Türk Hava Yolları, Semerkant seferlerini artırıyor", 5, "Hava"),
        _row("Türk Hava Yolları, dijital menü hizmetini başlattı", 6, "Hava"),
    ]

    stories = news_service.cluster(rows, ["THYAO", "Türk Hava Yolları", "THY"])

    assert [s.source_name for s in stories] == ["Hava", "Hava", "Türkiye"]  # newest story first
    assert [o.source_name for o in stories[2].also] == ["Haberton"]
    assert stories[2].tickers == ["THYAO", "PGSUS"]
    # Sharing only the company's name is not the same story.
    assert not stories[0].also and not stories[1].also


def test_cluster_keeps_stories_more_than_three_days_apart():
    early = _row("Aselsan yeni ihracat sözleşmesi imzaladı tutar açıklandı", 1)
    late = news_service.NewsRow(
        title=early.title, url="https://example.com/late", source_name="B",
        published_at=datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc),
    )
    assert len(news_service.cluster([early, late])) == 2


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # The same wording about different companies.
        (("Akbank 2026 üçüncü çeyrek bilançosunu açıkladı", "AKBNK"), ("Garanti BBVA 2026 üçüncü çeyrek bilançosunu açıkladı", "GARAN")),
        (("Akbank'ın 9 aylık net kârı 45 milyar lira", "AKBNK"), ("Yapı Kredi'nin 9 aylık net kârı 32 milyar lira", "YKBNK")),
        # Two brokers' targets for one company.
        (("İş Yatırım THYAO hedef fiyatını 450 lira yaptı", "THYAO"), ("Ak Yatırım THYAO hedef fiyatını 520 lira yaptı", "THYAO")),
    ],
)
def test_cluster_keeps_different_companies_and_figures_apart(first, second):
    rows = [_row(first[0], 3, "A", (first[1],)), _row(second[0], 5, "B", (second[1],))]
    stories = news_service.cluster(rows, ["THYAO", "Türk Hava Yolları", "THY"])
    assert [s.tickers for s in stories] == [[second[1]], [first[1]]]
    assert not any(s.also for s in stories)


def test_cluster_still_joins_copies_that_add_a_year_or_another_company():
    rows = [
        _row("Akbank üçüncü çeyrek net kârını 45 milyar lira açıkladı", 3, "A", ("AKBNK",)),
        _row("Akbank 2026 üçüncü çeyrek net kârını açıkladı", 4, "B", ("AKBNK",)),
        _row("Akbank ve Garanti üçüncü çeyrek net kârını açıkladı", 5, "C", ("AKBNK", "GARAN")),
        # Joining the round-up does not make Garanti's own result part of Akbank's story.
        _row("Garanti üçüncü çeyrek net kârını açıkladı", 6, "D", ("GARAN",)),
    ]
    stories = news_service.cluster(rows)
    assert [(s.source_name, [o.source_name for o in s.also]) for s in stories] == [("D", []), ("A", ["B", "C"])]


def test_the_company_waiting_longest_goes_first(monkeypatch):
    monkeypatch.setattr(news_worker, "_last_tried", {"A": 30.0, "B": 10.0, "D": 20.0})

    assert news_worker.longest_waiting(["A", "B", "C", "D", "E"]) == ["C", "E", "B", "D", "A"]


def test_title_key_ignores_case_diacritics_and_punctuation():
    assert news_service.title_key("Aksa'da TEMETTÜ!") == news_service.title_key("aksa da temettu")


def test_exclusion_names_cover_longer_names_that_contain_a_company_name():
    excluded = news_worker.exclusion_names(
        [("AKSA", "Aksa"), ("AKSEN", "Aksa Enerji"), ("AEFES", "Anadolu Efes"), ("ANSGR", "Anadolu Sigorta")]
    )

    assert excluded["AKSA"] == ["Aksa Enerji"]
    assert excluded["AKSEN"] == []
    assert excluded["AEFES"] == []


def test_exclusion_names_cover_the_press_names_and_aliases_too():
    excluded = news_worker.exclusion_names(
        [("ALARK", "Alarko Holding"), ("ALCAR", "Alarko Carrier"), ("ALGYO", "Alarko GYO"), ("QUAGR", "Qua Granite Hayal Yapı"),
         ("QUAXX", "Qua Granite Hayal")],
        {"QUAGR": ["Qua Granite"]},
    )

    assert excluded["ALARK"] == ["Alarko Carrier", "Alarko GYO"]
    # A name inside one of the company's own names must stay matchable.
    assert excluded["QUAGR"] == []
    for title in ("Alarko Carrier'in ikinci çeyrek net kârı arttı", "Alarko GYO temettü dağıtacak"):
        assert not news.is_relevant(title, "", "ALARK", "Alarko Holding", excluded["ALARK"])
    assert news.is_relevant("Alarko temettü dağıtacak", "", "ALARK", "Alarko Holding", excluded["ALARK"])


def test_worker_backoff_grows_then_caps_at_interval(monkeypatch):
    monkeypatch.setattr(news_worker.random, "uniform", lambda a, b: 1.0)

    assert news_worker._next_delay(900, 0) == 900
    assert news_worker._next_delay(900, 1) == 60
    assert news_worker._next_delay(900, 3) == 240
    assert news_worker._next_delay(900, 10) == 900
    assert news_worker._next_delay(900, 2000) == 900  # ten days of failures must not overflow


async def test_news_loop_survives_failures_and_stops_on_event(monkeypatch):
    calls = {"n": 0}
    stop = asyncio.Event()

    async def flaky_poll():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("db down")
        stop.set()
        return 0

    monkeypatch.setattr(news_worker, "_poll_once", flaky_poll)
    monkeypatch.setattr(news_worker, "_next_delay", lambda interval, failures: 0.01)
    monkeypatch.setattr(news_worker.settings, "news_poll_enabled", True)

    await asyncio.wait_for(news_worker.news_loop(stop), timeout=2)

    assert calls["n"] == 2
