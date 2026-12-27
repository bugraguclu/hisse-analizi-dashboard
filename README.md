# Hisse Analizi

[![CI](https://github.com/bugraguclu/hisse-analizi-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/bugraguclu/hisse-analizi-dashboard/actions/workflows/ci.yml)
[![Canlı site](https://img.shields.io/website?url=https%3A%2F%2Fhisse-analizi.duckdns.org&label=canl%C4%B1%20site&up_message=%C3%A7evrimi%C3%A7i&down_message=eri%C5%9Filemiyor)](https://hisse-analizi.duckdns.org)

> **English summary.** A market-tracking and stock-analysis platform for Borsa Istanbul (BIST): market overview, interactive charts, technical and fundamental analysis, KAP (Public Disclosure Platform) filings, macroeconomic data and a stock screener. A Next.js front end runs on FastAPI, PostgreSQL and a separate worker that collects the data from its sources. Its data assistant is a tool-calling LLM agent (NVIDIA Nemotron 3.5 Super VL, 120B) that answers only from the platform's own data through 14 tools, links a numbered source to every factual claim, refuses investment-advice requests before the model is called, and replies in Turkish, English or French. The importance of each KAP filing (which drives push alerts) is set by a fixed-form table plus an LLM that reads the filing and its PDF attachments, scans included; an independent blind evaluation is documented in [docs/kap-onem-siniflandirma.md](./docs/kap-onem-siniflandirma.md). Live at [hisse-analizi.duckdns.org](https://hisse-analizi.duckdns.org); the rest of this README is in Turkish.

Borsa İstanbul için piyasa takibi ve hisse analizi uygulaması: piyasa özeti, etkileşimli grafikler, teknik ve temel analiz, KAP bildirimleri, makroekonomik veriler ve hisse taraması. Next.js ile yazılmış arayüzün arkasında FastAPI, PostgreSQL ve verileri kaynaklardan düzenli olarak toplayan ayrı bir worker süreci çalışır.

Uygulamada kaynak gösteren bir [veri asistanı](#veri-asistanı) da var: araç çağıran (tool-calling) bir dil modeli ajanı (NVIDIA Nemotron 3.5 Super VL, 120B) soruları yalnızca platformun kendi verileriyle yanıtlar, her olgusal ifadeye numaralı kaynak bağlar ve Türkçe, İngilizce ya da Fransızca konuşur. Yatırım tavsiyesi istekleri model çağrılmadan reddedilir.

Web arayüzü [`dashboard/`](./dashboard), iOS uygulaması (Expo Router) [`mobile/`](./mobile/README.md) altındadır. iOS uygulaması henüz web ile aynı kapsamda değildir: çizim araçları, grafik karşılaştırması, bildirim ve CSV dışa aktarma yalnızca web sürümündedir. App Store adımları: [docs/ios-yayin.md](./docs/ios-yayin.md). Güncel entegrasyon ve doğrulama durumu [havuz kalite incelemesinde](./docs/havuz-kalite-incelemesi.md) açıklanır.

**Canlı:** [hisse-analizi.duckdns.org](https://hisse-analizi.duckdns.org) · [Statik demo](#statik-demo-github-pages) · [Özellikler](#özellikler) · [Veri asistanı](#veri-asistanı) · [Ekran görüntüleri](#ekran-görüntüleri) · [Veri kaynakları](#veri-kaynakları) · [Mimari](#mimari) · [Kurulum](#kurulum) · [Sunucuya kurulum](#sunucuya-kurulum) · [API](#api) · [Değişiklik günlüğü](./CHANGELOG.md)

<a href="https://hisse-analizi.duckdns.org">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.webp">
    <img src="docs/images/overview-light.webp" alt="Piyasa özeti: BIST 100 gün içi grafiği, piyasa genişliği, günün en çok yükselen ve düşen hisseleri" width="100%">
  </picture>
</a>

> Yatırım tavsiyesi değildir. Veriler karar desteği amacıyla sunulur; yatırım kararı öncesinde birincil kaynaktan doğrulanmalıdır.

## Canlı sürüm

[hisse-analizi.duckdns.org](https://hisse-analizi.duckdns.org) bu depodaki üretim yapılandırmasıyla çalışır. Hesap açmak gerekmez.

- Worker verileri sürekli toplar: KAP bildirimleri dakikada bir, haberler 15 dakikada bir, kotasyonlar seans boyunca dakikada bir güncellenir. Fiyatlar kaynağında 15 dakika gecikmelidir.
- Sunucu Oracle Cloud Always Free üzerindedir (Ampere A1, 4 çekirdek, 24 GB bellek). Alan adı DuckDNS'in ücretsiz alt alan adıdır; HTTPS sertifikasını Caddy, Let's Encrypt'ten alır ve yeniler.
- Veritabanı her gece yedeklenir, yedekler 14 gün saklanır.
- Aynı kurulum, [Sunucuya kurulum](#sunucuya-kurulum) bölümündeki betikle başka bir sunucuda tekrarlanabilir.

### Statik demo (GitHub Pages)

[bugraguclu.github.io/hisse-analizi-dashboard](https://bugraguclu.github.io/hisse-analizi-dashboard/) sunucusuz bir kopyadır: aynı arayüz, canlı siteden önceden kaydedilmiş yanıtlarla çalışır. Veriler kayıt anında donmuştur; yalnızca THYAO, GARAN, ASELS, BIMAS, KCHOL, SISE ve EREGL'in sayfaları vardır, sunucu gerektiren işlemler (sembol araması, canlı yenileme, kayıt) kapalıdır. Sayfanın üstündeki şerit kayıt tarihini ve canlı siteyi gösterir.

- `NEXT_PUBLIC_DEMO=1` ile derlenen arayüz statik dışa aktarılır ve API istekleri `dashboard/src/lib/api.ts` içinde kayıtlı yanıtlardan karşılanır (`dashboard/src/lib/demo.ts`, `demo-fetch.ts`). Bayrak kapalıyken üretim derlemesi değişmez.
- `.github/workflows/pages.yml` master'a her gönderimde demoyu derleyip yayımlar. Bir kez açılması gerekir: depo **Settings → Pages → Build and deployment → Source: GitHub Actions**.
- Kayıtlı yanıtları yenilemek (canlı sitenin herkese açık GET uçlarına, istekler arasında bekleyerek gider) ve yerelde denemek:

```bash
cd dashboard
npm run demo:capture                                        # demo/data/ yeniden yazılır (~8 MB)
npm run build:demo -- --base-path /hisse-analizi-dashboard  # out/
npm run demo:serve                                          # http://localhost:4300/hisse-analizi-dashboard/
```

Demoya hisse eklemek için `dashboard/scripts/capture-demo-data.mjs` içindeki `TICKERS` listesi güncellenir; değişen `demo/data/` klasörü commit'lenir.

## Özellikler

| Bölüm | İçerik |
|---|---|
| **Piyasa özeti** | BIST 100 grafiği (gün içi ve dönemsel), piyasa genişliği (yükselen, yatay, düşen), günün en çok yükselen ve düşen hisseleri, son KAP gelişmeleri, takip listeleri |
| **Hisse sayfası** | 15 dakika gecikmeli fiyat ve günlük değişim; piyasa istatistikleri (F/K, PD/DD, halka açıklık, yabancı payı, 52 haftalık aralık); son 12 ay (TTM) oranları; dört alanda dokuz göstergeyi geçen yıl ve sektör medyanıyla birlikte puanlayan, büyümeyi enflasyondan arındıran analiz karnesi; KAP bildirimleri; haberler; analist hedefleri; finansal tablolar; temettü ve finansal rapor takvimi; seçim gerekçesi gösterilen benzer şirketler; kişisel not |
| **Grafikler** | Yedi grafik türü, 17 gösterge ve hazır gösterge setleri; TL, USD, EUR, gram altın ya da enflasyondan arındırılmış (reel) fiyat; BIST 100, sektör endeksi ve emsal hisselerle karşılaştırma; analist hedef fiyatı yelpazesi, temettü dahil getiri ve kendi maliyet çizginiz; temettü, finansal rapor ve KAP olayları; çizim araçları, sürükleyerek ölçüm, veri tablosu, PNG ve tam ekran; klavye ve ekran okuyucu desteği |
| **Teknik analiz** | RSI, MACD, Bollinger, SuperTrend, Stokastik; SMA/EMA tablosu ve altın/ölüm kesişimi; klasik pivot seviyeleri; dokuz zaman diliminde (1 dakikadan 1 aya) TradingView özeti |
| **Temel analiz** | Bilanço, gelir ve nakit akışı tabloları (yıllık veya ara dönem, kümülatif veya çeyreklik, birimi belirtilmiş); F/K, PD/DD, F/S, FD/FAVÖK; şirket profili ve ortaklık yapısı |
| **Kombine** | Teknik ve temel görünüm yan yana: teknik özet ve göstergeler, analist önerisi ve konsensüs hedef fiyat, analiz karnesi, sektör karşılaştırması, ortaklık yapısı |
| **Makroekonomi** | TCMB politika faizi, faiz koridoru ve PPK takvimi; reel faiz; TÜFE/ÜFE; büyüme ve istihdam; dış denge, rezervler, bütçe dengesi ve kamu borcu; tahvil getiri eğrisi, döviz, altın ve emtia grafikleri; TCMB gösterge kurları |
| **Ekonomik takvim** | Türkiye ve yurt dışı veri açıklamaları: gerçekleşen, tahmin ve önceki değer; önem, ülke ve konu filtreleri; arama; CSV ve `.ics` dışa aktarma |
| **Hisse tarama** | ~630 BIST payı; değerleme, kârlılık, ölçek, teknik, performans ve analist kriterleri; 31 hazır tarama; endeks ve sektör filtreleri; beş sütun görünümü; sıralama ve CSV dışa aktarma |
| **KAP haberleri** | Günlere göre gruplanan bildirim akışı; tarih, önem, kategori, hisse ve takip listesi filtreleri; arama ve dört sıralama; bildirimin tablolarıyla tam metni ve PDF eklerinin metni, `j`/`k` ile önceki ve sonraki bildirim |
| **Alarmlar** | Fiyat eşiği (üstüne çıkınca / altına inince), günlük değişim ve KAP bildirimi alarmları; Web Push ile tarayıcı bildirimi. Hesap gerekmez; `VAPID_*` anahtarları tanımlı değilse bildirim gönderilmez; çalan alarmlar yine sitede, üstteki zilde ve Alarmlar sayfasında görünür |
| **Rehber, atlas, endeks ve sektörler** | Oranlar, göstergeler ve veri kuralları için kavram rehberi (`/rehber`) ve yatırım kavram atlası (`/atlas`); endeks (`/endeks`) ve sektör (`/sektor`) sayfaları |
| **Sayfalarım ve düzenleme** | Her sayfa kişiselleştirilebilir: kartları sürükleyip taşıma, sütun genişliğini ve kart yüksekliğini kenarından ayarlama, kart gizleme ve 36 widget arasından ekleme, geri al ve varsayılana dön. "Sayfalarım"da boş sayfadan ya da şablondan kendi sayfalarınız; her kart ayrı bir hisseyi izleyebilir |
| **Veri asistanı** | Araç çağıran dil modeli ajanı: "Bu oran nasıl hesaplandı?", "THYAO'nun son bilançosu ne söylüyor?", "Takip listemde bugün hangi KAP'lar var?" gibi soruları 14 araçla (fiyat, KAP bildirimleri, finansal tablolar, oranlar, makro…) yalnızca uygulamanın verilerinden yanıtlar; her bilgiye numaralı kaynak (hisse sayfası, KAP bildirimi, yöntem sayfası) bağlar, veri yoksa bunu söyler, al/sat önerisi vermez. Türkçe, İngilizce ve Fransızca. Başlıktaki ✦ düğmesi ya da `⌘K` aramasındaki "Asistana sor" satırı; dil modeli anahtarı tanımlı değilse gizlenir. Ayrıntılar: [Veri asistanı](#veri-asistanı) |
| **Her sayfada** | Piyasa şeridi (BIST 100/30/Banka/Sınai, USD ve EUR, gram ve ons altın, Brent, 2 ve 10 yıllık tahvil faizi, seans durumu); `⌘K` ile hisse arama; Türkçe, İngilizce ve Fransızca; açık ve koyu tema; telefon uyumu; ana ekrana kurulabilir (PWA), bağlantı yokken son açılan sayfaların kayıtlı kopyası; tarama, KAP ve takvim filtreleri URL'de saklanır ve bağlantıyla paylaşılabilir |

Eksik veri hiçbir ekranda `0` olarak gösterilmez: değer yoksa `—` yazılır; yükleniyor, boş veri ve kaynak hatası durumları ayrı gösterilir.

## Veri asistanı

Asistan, OpenAI uyumlu bir sohbet uç noktası üzerinden çalışan, araç çağıran bir dil modeli ajanıdır (varsayılan: NVIDIA NIM, `nvidia/nemotron-3.5-super-vl-120b-a12b`). Model kendi bilgisinden yanıt vermez; soruyu yanıtlamak için platformun verilerini araçlarla çeker ve yanıtı yalnızca bu sonuçlara dayandırır. Kod: [`src/services/assistant/`](./src/services/assistant).

| Araç grubu | Araçlar |
|---|---|
| Fiyat ve teknik | `get_stock_quote`, `get_technical_summary` |
| Finansal tablolar ve oranlar | `get_financial_statement`, `get_financial_ratios`, `get_scorecard`, `get_dividends` |
| KAP bildirimleri | `get_kap_disclosures`, `search_kap` (tam metin ve PDF ekleri içinde arama), `read_kap_disclosure` |
| Haber ve makro | `get_news`, `get_macro_overview`, `get_economic_calendar` |
| Tarama | `rank_stocks` (hisseleri bir orana ya da piyasa ölçüsüne göre sıralar; öneri değildir) |
| Yöntem | `explain_methodology` (bir oranın ya da puanın nasıl hesaplandığı) |

- **Kaynak gösterme:** Her araç sonucu istek bazında numaralanan bir kaynak listesine eklenir. Yanıttaki her olgusal cümle `[n]` işaretiyle bir kaynağa bağlanır. Yanıt üretildikten sonra kod kaynaksız cümleleri bulur: rakam içerenleri, rakamın geldiği araç sonucuna bağlar; kalanlar için modelden yalnızca işaret eklemesini ister ve yeni kelime ya da rakam eklenmişse bu düzeltmeyi kabul etmez. Listede olmayan numaralar kaynak sayılmaz ([`citations.py`](./src/services/assistant/citations.py), [`grounding.py`](./src/services/assistant/grounding.py)).
- **Model öncesi kapı:** Al/sat/tut önerisi ya da fiyat tahmini isteyen sorular, dil modeli hiç çağrılmadan kalıp eşleştirmeyle tanınır ve sabit bir ret mesajıyla yanıtlanır ([`guardrails.py`](./src/services/assistant/guardrails.py)).
- **Güvenilmeyen metin:** KAP bildirimi ve haber metinleri modele veri olarak verilmeden önce temizlenir: kontrol ve yön karakterleri atılır, köşeli ayraçlar değiştirilir (sahte `[n]` kaynak işareti üretilemez), uzunluk sınırlanır. Bu, üçüncü taraf metinle yapılan prompt injection denemelerine karşı bir katmandır.
- **Sınırlar:** Soru uzunluğu, konuşma geçmişi, takip listesi boyutu, tur sayısı ve süre kodda sınırlanır; IP başına oran sınırı vardır (`ASSISTANT_RATE_LIMIT`). Yanıt Server-Sent Events olarak akar ve her yanıtta yasal uyarı bulunur.

## KAP bildirimlerinin önemi

Her KAP bildirimi **Yüksek**, **İzle** ya da **Bilgi** önem düzeyi alır. KAP alarmları bu düzeye göre push gönderir. Önem düzeyi iki yoldan verilir:

- **Sabit formlar:** finansal rapor, devre kesici, sorumluluk beyanı, borçlanma aracı ihraçları gibi önemi içerikten bağımsız formlar bir tabloyla anında karara bağlanır.
- **İçeriği değişen formlar:** Özel Durum, Pay Alım Satım, Geri Alım, Kredi Notu, Kâr Payı gibi formları dil modeli (varsayılan `qwen/qwen4-35b-a3b`, yoğunlukta yedek `nvidia/nemotron-3.5-super-vl-120b-a12b`) metni ve PDF ekleriyle birlikte okur. Model bir önem düzeyi ve tek cümlelik bir özet verir. Taranmış ekler önce görsel bir modelle okunur.

Bu formların push bildirimi en fazla 5 dakika model kararını bekler. Model yoksa ya da yanıt vermezse eski anahtar kelime kuralları devreye girer. Özette metinde geçmeyen bir rakam varsa özet atılır.

Bağımsız ölçüm: daha önce kullanılmamış 160 bildirim, üç ayrı etiketçi tarafından kör etiketlendi.

| | Eski kurallar | Model (istem v2) |
|---|---|---|
| Doğru önem | %43 | %59 |
| "Yüksek" dediklerinin gerçekten önemli olanı | 5/38 | 6/15 |
| İki kademe hata (Bilgi↔Yüksek) | 22 | 3 |

Akış, korumalar, ölçüm yöntemi ve sınırlar: [docs/kap-onem-siniflandirma.md](./docs/kap-onem-siniflandirma.md).

## Ekran görüntüleri

Görüntüler 26 Eylül 2026'da canlı siteden alındı. GitHub'ı koyu temada kullanıyorsanız koyu tema görüntüleri gösterilir; bir görüntüye tıklamak canlı sitedeki sayfayı açar.

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/hisse/THYAO">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/stock-dark.webp">
          <img src="docs/images/stock-light.webp" alt="THYAO hisse sayfası: fiyat, piyasa istatistikleri ve fiyat grafiği">
        </picture>
      </a>
      <p align="center"><sub>Hisse sayfası: fiyat, piyasa istatistikleri ve grafik</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/teknik/THYAO">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/chart-dark.webp">
          <img src="docs/images/chart-light.webp" alt="Mum grafik: hacim, SMA 20 ve 50, Bollinger bantları, RSI ve MACD panelleri">
        </picture>
      </a>
      <p align="center"><sub>Grafik: mum, hacim, SMA, Bollinger, RSI ve MACD</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/temel/THYAO">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/fundamentals-dark.webp">
          <img src="docs/images/fundamentals-light.webp" alt="Temel analiz: şirket profili, değerleme çarpanları ve finansal oranlar">
        </picture>
      </a>
      <p align="center"><sub>Temel analiz: şirket profili, değerleme ve finansal oranlar</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/analiz/THYAO">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/analysis-dark.webp">
          <img src="docs/images/analysis-light.webp" alt="Kombine görünüm: teknik özet, analist görüşleri ve şirket analiz karnesi">
        </picture>
      </a>
      <p align="center"><sub>Kombine: teknik özet, analist hedefleri ve analiz karnesi</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/tarama">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/screener-dark.webp">
          <img src="docs/images/screener-light.webp" alt="Hisse tarama: filtre çubuğu ve sonuç tablosu">
        </picture>
      </a>
      <p align="center"><sub>Hisse tarama: 31 hazır tarama ve kriter filtreleri</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/makro">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/macro-dark.webp">
          <img src="docs/images/macro-light.webp" alt="Makroekonomi: politika faizi, enflasyon, reel faiz ve TCMB faiz koridoru">
        </picture>
      </a>
      <p align="center"><sub>Makroekonomi: faiz koridoru, enflasyon ve reel faiz</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/makro#takvim">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/calendar-dark.webp">
          <img src="docs/images/calendar-light.webp" alt="Ekonomik takvim: gün şeridi, filtreler ve veri açıklamaları tablosu">
        </picture>
      </a>
      <p align="center"><sub>Ekonomik takvim: gerçekleşen, tahmin ve önceki değerler</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/events">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/events-dark.webp">
          <img src="docs/images/events-light.webp" alt="KAP haberleri: günlere göre gruplanmış bildirim akışı">
        </picture>
      </a>
      <p align="center"><sub>KAP haberleri: günlere göre gruplanan bildirim akışı</sub></p>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="33%" valign="top">
      <a href="https://hisse-analizi.duckdns.org">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-overview-dark.webp">
          <img src="docs/images/phone-overview-light.webp" alt="Telefonda piyasa özeti">
        </picture>
      </a>
    </td>
    <td width="33%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/hisse/THYAO">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-stock-dark.webp">
          <img src="docs/images/phone-stock-light.webp" alt="Telefonda hisse sayfası">
        </picture>
      </a>
    </td>
    <td width="33%" valign="top">
      <a href="https://hisse-analizi.duckdns.org/events">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-events-dark.webp">
          <img src="docs/images/phone-events-light.webp" alt="Telefonda KAP haberleri">
        </picture>
      </a>
    </td>
  </tr>
</table>
<p align="center"><sub>Telefonda piyasa özeti, hisse sayfası ve KAP akışı</sub></p>

## Veri kaynakları

Veriler PostgreSQL'de köken bilgisiyle (`source`, `fetched_at`, verinin kendi tarihi) saklanır ve **depo öncelikli** servis edilir: depo tazeyse oradan okunur, değilse canlı çekilip depoya yazılır; sağlayıcı yanıt vermezse son iyi kopya `stale: true` ile döner. Depo öncelikli uçların yanıtları (piyasa, teknik ve temel analiz, referans verileri, `/prices`, TCMB serileri) bir `meta` bloğu taşır: `source`, `source_url`, `as_of`, `fetched_at`, `age_seconds`, `served_from` (`live`, `store` veya `stale`), `stale`, `delay_seconds`, `notes`. Ayrıntılar: [docs/data-platform.md](./docs/data-platform.md). Yük altındaki davranış ve büyüme adımları: [docs/olcekleme.md](./docs/olcekleme.md).

| Veri | Birincil kaynak | Doğrulama / yedek |
|---|---|---|
| Şirket evreni (~630 hisse), endeks üyelikleri | Borsa İstanbul resmî bileşen dosyası, TradingView tarayıcısı, KAP şirket sayfaları (OID, sektör, pazar, halka açıklık) | İş Yatırım şirket kartı |
| Kotasyon (15 dk gecikmeli), günlük barlar | TradingView (tüm evren tek istekte; barlar bölünme düzeltmeli) | İş Yatırım `HisseTekil`/`OneEndeks` (resmî kapanış, TL ciro, AOF; kapanış mutabakatı) |
| Bilanço ve gelir tablosu | KAP finansal özet (ilk açıklanan, resmî) | İş Yatırım MaliTablo (çeyrekler; IAS 29 yeniden ifade katsayısıyla KAP bazına çevrilir) |
| Nakit akışı | İş Yatırım MaliTablo (KAP bazına çevrilir; bankalar için yok) | — |
| Oranlar (TTM ve yıllık) | Depodaki kanonik kalemlerden hesaplanır (`inputs_json` ile yeniden üretilebilir) | TradingView oranları (kalite kontrolü) |
| Temettü, sermaye artırımı, ortaklık yapısı, hedef fiyat, finansal rapor takvimi | İş Yatırım, KAP/MKK, hedeffiyat.com.tr, KAP beklenen bildirimler | — |
| Politika faizi ve koridor, TÜFE/ÜFE, döviz bülteni | TCMB sayfaları ve günlük kur XML'i (isteğe bağlı EVDS3) | borsapy, TradingView (kalite kontrolü) |
| Ekonomik takvim, tahvil, döviz ve emtia fiyatları | TradingView | doviz.com (takvim yedeği) |
| Şirket bildirimleri | KAP | — |
| Haberler | Google News RSS | — |

## Mimari

```mermaid
flowchart LR
    browser["Tarayıcı"] -- "HTTPS" --> caddy["Caddy<br/>otomatik HTTPS"]
    caddy --> web["Next.js<br/>dashboard :3000"]
    web -- "/api/* proxy" --> api["FastAPI<br/>app :8000"]
    api --> db[("PostgreSQL 16")]
    worker["Worker<br/>KAP · haber · bildirim<br/>evren · piyasa · temel analiz · makro · kalite"] --> db
    api -. "depo bayatsa canlı çekim" .-> sources["KAP · TradingView · İş Yatırım<br/>TCMB · Google News"]
    worker -. "zamanlanmış çekim" .-> sources
```

- Tarayıcı yalnızca Next.js ile konuşur; `/api/*` istekleri aynı origin üzerinden FastAPI'ye iletilir. Proxy yalnızca izin verilen başlıkları geçirir (çerez, `Authorization` ve `X-Admin-Key` iletilmez), yönetim uçlarını ve API dokümantasyonunu dışarı açmaz.
- Worker ayrı bir süreçtir ve tek replika çalışır: başlarken veritabanında kilit alır, yanlışlıkla açılan ikinci worker bekler ve ilki kapanınca devralır. Veri platformu döngüleri (`reference`, `market`, `fundamentals`, `macro`, `quality`) her çalışmayı `ingestion_runs` tablosuna yazar; durum `GET /data/status`, kalite kontrolleri `GET /data/quality` ile izlenir. KAP kaynak taraması (advisory lock) ve bildirim outbox'ı (`FOR UPDATE SKIP LOCKED`) çoklu replikaya güvenlidir; haber ve veri platformu döngüleri değildir.
- Production'da dışarı yalnızca Caddy açıktır (80/443, HTTP/3 için 443/udp).

## Teknolojiler

| Katman | Kullanılanlar |
|---|---|
| Arayüz | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, TanStack Query, TradingView Lightweight Charts, Recharts; Node.js 22.18+ (CI ve Docker imajı 24) |
| iOS | Expo SDK 58 (Expo Router), React Native 0.88 |
| API ve worker | Python 3.11+ (CI ve Docker imajı 3.12), FastAPI, Pydantic 2, SQLAlchemy 2 (async) ve asyncpg, slowapi, structlog |
| Yapay zekâ | Araç çağıran LLM ajanı; NVIDIA NIM (OpenAI uyumlu API), Nemotron 3.5 Super VL 120B; Server-Sent Events ile akış |
| Veri | PostgreSQL 16, Alembic; kaynak erişimi için httpx, BeautifulSoup, pypdf (KAP ekleri) ve [borsapy](https://pypi.org/project/borsapy/) |
| Altyapı | Docker Compose, Caddy, GitHub Actions; canlı sürüm Oracle Cloud Always Free (Ampere A1) |

## Kurulum

Gereksinimler: Docker ve Docker Compose v2.

```bash
git clone https://github.com/bugraguclu/hisse-analizi-dashboard.git
cd hisse-analizi-dashboard
cp .env.example .env

# Servisleri başlatır; migration'lar migrate servisiyle otomatik çalışır
docker compose up --build -d
# Hisse evrenini ve veri kaynaklarını yükler; tekrar çalıştırılabilir
docker compose exec app python scripts/seed.py
```

| Servis | Adres |
|---|---|
| Arayüz | http://localhost:3000 |
| API | http://localhost:8000 |
| Swagger | http://localhost:8000/docs |
| Health / readiness | http://localhost:8000/health, `/health/ready` |

Seed, Borsa İstanbul'daki hisse evrenini (~630 hisse; BIST 100 çekirdek katmandır) ve veri kaynaklarını yükler. Grafik geçmişi, finansal tablolar ve makro seriler worker çalıştıkça depoya dolar; depo boşken API veriyi kaynaktan canlı çeker.

E-posta bildirimlerini denemek için MailHog: `docker compose --profile mail up -d mailhog` (arayüz: http://localhost:8025). Gönderimin MailHog'a gitmesi için `.env` içinde `SMTP_HOST=mailhog`, `SMTP_PORT=1025`, `SMTP_USE_TLS=false` ve `ENABLE_REAL_EMAIL=true` olmalıdır; varsayılan kuru çalıştırmadır, e-posta gönderilmez.

## Sunucuya kurulum

### Tek komutla

Boş bir Ubuntu 22.04 veya 24.04 sunucuda çalıştırın. Betik Oracle Cloud Always Free (Ampere A1) üzerinde denendi; 80 ve 443 portları dışarıya açık herhangi bir Ubuntu sunucuda da çalışır.

```bash
curl -fsSL -o setup.sh \
  https://raw.githubusercontent.com/bugraguclu/hisse-analizi-dashboard/master/deploy/setup-oracle.sh
bash setup.sh <alan-adı> [duckdns-token]
```

[`deploy/setup-oracle.sh`](./deploy/setup-oracle.sh) sırasıyla:

1. Docker'ı kurar, saat dilimini Europe/Istanbul yapar ve 80/443 portlarını sunucunun güvenlik duvarında açar (Oracle imajlarında kurallar `/etc/iptables/rules.v4` dosyasına yazılır, yeniden başlatmada korunur). Belleği 4 GB'tan az olan sunuculara takas alanı ekler.
2. DuckDNS token'ı verildiyse alan adını sunucunun IP adresine yönlendirir ve 5 dakikada bir günceller.
3. Depoyu `~/hisse-analizi-dashboard` altına klonlar ya da günceller. `.env` dosyasını ilk çalıştırmada rastgele veritabanı parolası ve `ADMIN_API_KEY` ile oluşturur; sonraki çalıştırmalarda bu değerler korunur.
4. Üretim yığınını derleyip başlatır, API hazır olunca seed'i çalıştırır.
5. İki cron işi kurar: veritabanını her gece 04:30'da `~/backups` altına yedekleyen iş (14 gün saklanır) ve sistemi 5 dakikada bir denetleyen bekçi. Bekçi, `.env` içinde bir uyarı kanalı tanımlanana kadar mesaj göndermez (bkz. [Yedek ve uyarılar](#yedek-ve-uyarılar)).

Betiğin yapamadığı iki adım var:

- Bulut sağlayıcının güvenlik duvarında TCP 80/443 ve UDP 443 için gelen trafiğe izin verin (Oracle Cloud'da VCN security list).
- DuckDNS kullanmıyorsanız alan adının A kaydı sunucuyu göstermelidir. Sertifika ilk istekte alınır.

Güncellemek için betiği depodaki kopyasından yeniden çalıştırın: `bash ~/hisse-analizi-dashboard/deploy/setup-oracle.sh <alan-adı>`. Kod `git pull --ff-only` ile güncellenir, imajlar yeniden derlenir, `.env` içindeki sırlar değişmez.

### Elle

Docker Compose v2.24+ gerekir (üretim katmanı `!reset` kullanır).

```bash
# .env içinde en az şunlar olmalı:
#   POSTGRES_PASSWORD (yalnızca harf ve rakam; örn. openssl rand -hex 24)
#   DOMAIN, CORS_ORIGINS=https://<DOMAIN>
#   ADMIN_API_KEY (en az 24 karakter; örn. openssl rand -hex 32)
#   Tek işlemcili sunucuda ayrıca CPU_LIMIT_STANDARD=1
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec app python scripts/seed.py
```

- Üretim katmanı `APP_ENV=production` ayarlar. Uygulama eksik veya 24 karakterden kısa `ADMIN_API_KEY`, zayıf veritabanı parolası ya da `*` CORS ile başlamayı reddeder.
- `DOMAIN` için DNS kaydı ilk başlatmadan önce sunucuyu göstermelidir. Caddy sertifikayı Let's Encrypt'ten alır ve kendisi yeniler; iletişim e-postası gerekmez.
- Dışarı yalnızca Caddy açılır. Veritabanı, API ve Next.js yalnızca compose ağında erişilebilir; API dışarıdan yalnızca `https://<DOMAIN>/api/...` üzerinden çağrılır, yönetim uçları ve Swagger dışarı açılmaz.
- Güncellemede `git pull` ve `up -d --build` sonrasında `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --force-recreate --no-deps caddy` komutunu da çalıştırın; Compose, `deploy/Caddyfile` değişikliğini kendiliğinden uygulamaz.
- Elle kurulumda yedek ve bekçi cron'a kendiliğinden eklenmez; satırlar `deploy/setup-oracle.sh` içindedir.
- Yayından sonra `https://<DOMAIN>/api/health/ready`, ana sayfa, `/events` ve birkaç hisse sayfasını kontrol edin.

### Yedek ve uyarılar

- **Yedek:** `scripts/backup.sh [dizin] [gün]` veritabanını kopyalar, dosyanın eksiksiz olduğunu denetler ve eski yedekleri siler. İsteğe bağlı olarak yedeği geçici bir veritabanına geri yükleyip dener (`BACKUP_VERIFY`) ve [age](https://github.com/FiloSottile/age) ile şifrelenmiş kopyasını rclone ile başka bir yere gönderir (`BACKUP_RCLONE_REMOTE`, `BACKUP_AGE_RECIPIENT`). Gizli anahtar sunucuya konmaz.
- **Uyarılar:** `scripts/watchdog.py` Docker'ı, veritabanını, API'yi, siteyi, arka plan işlerini, yedeği ve diski denetler. Sorunu bir kez, sürdükçe günde bir, bitince bir kez daha bildirir. Kanallar: ntfy, Telegram, e-posta, webhook (`ALERT_*`). `--dry-run` sonucu gösterir, `--test-message` deneme mesajı gönderir.
- **Tarayıcı hataları:** `docker compose exec app python scripts/client_error_report.py --days 7`, ziyaretçilerin tarayıcısında oluşan son hataları listeler. 30 gün görülmeyen hata silinir.
- **Geri yükleme:** `scripts/restore.sh --target-db <yeni-ad> <dosya>` yedeği yeni bir veritabanına yükler; dolu bir veritabanının üzerine yazmaz. Provayı ayda bir kendi bilgisayarınızda yapın.

Sunucu dışı kopya, geri yükleme denemesi ve uyarı mesajları ayarlanana kadar kapalıdır. Kurulum, prova adımları ve her uyarının anlamı: [docs/yedek-ve-uyarilar.md](./docs/yedek-ve-uyarilar.md).

## Yapılandırma

Tüm ayarlar açıklamalarıyla [`.env.example`](./.env.example) dosyasındadır. Başlıcaları:

| Değişken | Açıklama |
|---|---|
| `APP_ENV`, `DOMAIN`, `POSTGRES_PASSWORD` | Ortam (`development`, `production`), Caddy'nin alan adı, veritabanı parolası |
| `DATABASE_URL`, `DATABASE_URL_SYNC` | PostgreSQL bağlantıları (async uygulama / Alembic) |
| `ADMIN_API_KEY` | `X-Admin-Key` ile korunan yönetim uç noktaları; production'da zorunlu |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Web Push alarmları (`python scripts/generate_vapid_keys.py`); boşsa bildirim gönderilmez, çalan alarmlar yalnız sitede görünür |
| `CORS_ORIGINS` | İzin verilen origin'ler |
| `TRUSTED_PROXIES` | `X-Forwarded-For` başlığına güvenilen proxy adresleri (istemci bazlı oran sınırı) |
| `RATE_LIMIT_DEFAULT`, `RATE_LIMIT_ADMIN` | İstemci başına genel ve yönetim uç noktası sınırları |
| `LLM_API_KEY` (ya da `NVIDIA_API_KEY`), `LLM_BASE_URL`, `LLM_MODEL` | Veri asistanının OpenAI uyumlu sohbet uç noktası (varsayılan NVIDIA, `nvidia/nemotron-3.5-super-vl-120b-a12b`); anahtar boşsa asistan kapalıdır. `ASSISTANT_RATE_LIMIT` (IP başına, varsayılan `6/minute;60/day`) ve `ASSISTANT_*` süre/tur sınırları |
| `REDIS_URL` | İsteğe bağlı: hız sınırları, asistan kotası, KAP istek sırası ve hazır yanıtlar birden çok API kopyası ile worker arasında ortak olur. Boşsa her süreç kendi belleğini kullanır. `COMPOSE_PROFILES=redis` ve `APP_REPLICAS` ile açma adımları: [docs/olcekleme.md](./docs/olcekleme.md) |
| `SMTP_*`, `ENABLE_REAL_EMAIL` | İsteğe bağlı gerçek e-posta gönderimi (varsayılan: kuru çalıştırma) |
| `BACKUP_*`, `ALERT_*` | Sunucu dışı yedek, geri yükleme denemesi ve uyarı kanalları (varsayılan: kapalı) |
| `MARKET_*`, `FUNDAMENTALS_*`, `REFERENCE_*`, `MACRO_*`, `QUALITY_*` | Veri platformu: worker zamanlamaları, depo tazelik pencereleri, KAP/İş Yatırım istek aralıkları, kalite eşikleri (`MACRO_EVDS_API_KEY` ile EVDS3 açılır) |
| `API_URL`, `TRUSTED_PROXY_HOPS` | Next.js → FastAPI adresi ve Next.js önündeki proxy sayısı ([`dashboard/.env.example`](./dashboard/.env.example)) |

## Yerel geliştirme

Backend (PostgreSQL için `docker compose up -d db` yeterlidir):

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install ./vendor/tradingview-screener -e ".[dev,email]"   # tradingview-screener PyPI'dan kalktı, kopyası vendor/ altında
cp .env.example .env
alembic upgrade head
python scripts/seed.py
uvicorn src.api.app:app --reload
python -m src.workers.run_workers    # ayrı terminalde, isteğe bağlı
```

Frontend (Node.js 22.18+):

```bash
cd dashboard
cp .env.example .env.local
npm ci
npm run dev
```

Docker ile çalışırken `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d` kaynak dizinlerini konteynerlere bağlar ve API'yi `--reload` ile başlatır; kod değişikliği için imajı yeniden derlemek gerekmez.

## Testler ve kontroller

```bash
ruff check src tests scripts/watchdog.py
mypy src
SKIP_NETWORK_TESTS=1 pytest -q

cd dashboard
npm run check:content
npm run lint -- --max-warnings=0
npx tsc --noEmit
npm test && npm run test:gates
npm run build
npm run check:budgets && npm run check:ios
npm run test:e2e        # üretim derlemesini tarayıcıda dener (ilk kurulumda: npx playwright install chromium)
npm audit --omit=dev --audit-level=high

cd ../mobile
npm ci
npm run check
```

`pg_session` fixture'ı ([`tests/conftest.py`](./tests/conftest.py)) gerçek PostgreSQL davranışını ayrı bir şemada test eder (`TEST_DATABASE_URL`, varsayılan `hisse_analizi_test`); veritabanı yoksa bu testler atlanır. Test veritabanını bir kez oluşturmak için: `docker compose exec db createdb -U hisse hisse_analizi_test`. CI aynı kontrollere ek olarak migration gidiş-dönüş testini (`upgrade → downgrade base → upgrade`), yedek alma ve geri yükleme denemesini (`scripts/check-backup-roundtrip.sh`), kabuk betiklerinin denetimini (`shellcheck`), Compose doğrulamasını, iki Docker imajının derlenmesini ve iOS uygulamasının Expo dışa aktarımı ile simülatör derlemesini çalıştırır. Tarayıcı testleri ([`dashboard/e2e`](./dashboard/e2e)) backend istemez: kayıtlı yanıtları oynatan küçük bir sunucuyla çalışır, sayfaları, temel akışları ve erişilebilirliği (axe, WCAG 2.1 AA) dener. Canlı sağlayıcı testleri `tests/integration` altındadır (`SKIP_NETWORK_TESTS=1` ile atlanır).

## API

OpenAPI sözleşmesi çalışma zamanında üretilir: Swagger `/docs`, ReDoc `/redoc`, JSON `/openapi.json` (yerelde; canlı sitede dışarı açık değildir).

- Uç nokta grupları: sistem ve arşiv (`/health`, `/stats`, `/companies`, `/events`, `/prices`, `/financials`), `/technical`, `/fundamentals` (sektör karşılaştırması ve benzer şirketler dahil), `/sectors`, `/market`, `/macro`, `/news`, `/data`, `/assistant` ve `X-Admin-Key` ile korunan `/admin`, `/admin/data`, `/notifications`, `/outbox`. Hesapsız cihaz uçları (`/push/config`, `/me/...`: alarmlar, push aboneliği, hisse notları) tarayıcının ürettiği anahtarı `X-Device-Key` başlığında bekler.
- `POST /client-errors` tarayıcıda oluşan hataları kaydeder: herkese açıktır, hız sınırlıdır ve IP adresi ya da cihaz anahtarı saklamaz.
- Hata yanıtları `{"detail": "<Türkçe mesaj>"}` biçimindedir; istek doğrulama hataları (422) FastAPI'nin varsayılan biçimini kullanır. Her yanıt `X-Request-ID` taşır.
- `POST /assistant/ask` yanıtı Server-Sent Events olarak akar (`meta`, `status`, `delta`, `discard`, `done` | `error`); `done` olayı kaynak listesini (`id`, `title`, `url`, `kind`, `cited`) ve yasal uyarıyı taşır. `GET /assistant/status` asistanın açık olup olmadığını söyler; anahtar yoksa `ask` 503 `assistant_not_configured` döner.
- Geçersiz sembol 400, bilinmeyen sembol 404, veri sağlayıcı hatası 502/503 döner. `/events` toplam kayıt sayısını `X-Total-Count` başlığında verir.
- Depo öncelikli uçlar `meta` bloğu taşır (bkz. [Veri kaynakları](#veri-kaynakları)). `/prices` ve `/prices/latest` bunun özetini `X-Data-*` başlıklarında, `/financials` uçları tamamını `X-Data-Meta` başlığında da verir.
- `GET /companies` varsayılan olarak çekirdek katmanı (BIST 100) döner (`?tier=universe|all`, `?include_inactive=true`).
- `GET /data/status` veri kümesi bazında tazelik ve iş durumunu, `GET /data/quality` çapraz kaynak kontrol sonuçlarını verir; `POST /admin/data/refresh` ve `POST /admin/data/quality/run` yönetim tetikleyicileridir.

## Proje yapısı

```text
.
├── src/                  FastAPI uygulaması ve worker
│   ├── api/              router'lar, middleware, oran sınırı
│   ├── adapters/         veri kaynakları (KAP, TradingView, İş Yatırım, TCMB, Google News…)
│   ├── services/         iş mantığı (piyasa, temel analiz, makro, olaylar, kalite…)
│   ├── workers/          zamanlanmış döngüler
│   ├── db/               SQLAlchemy modelleri ve depolar
│   ├── schemas/          Pydantic şemaları
│   ├── parsers/          ayrıştırma yardımcıları
│   └── core/             ayarlar, loglama, zaman, meta bloğu
├── alembic/              veritabanı migration'ları
├── dashboard/            Next.js arayüzü
│   ├── src/app/          sayfalar (App Router) ve /api proxy'si
│   ├── src/components/   grafikler, hisse, makro, tarama, KAP, asistan ve widget (düzen) bileşenleri
│   ├── src/lib/          API istemcisi, i18n, biçimlendirme, PWA ve çevrimdışı kuyruk
│   └── demo/             statik demonun kayıtlı API yanıtları
├── mobile/               iOS uygulaması (Expo Router)
├── tests/                birim ve entegrasyon testleri (pytest)
├── scripts/              seed, yedekleme, geri yükleme, bekçi, bakım ve yayın kontrol betikleri
├── deploy/               Caddyfile ve sunucu kurulum betiği
├── vendor/               tradingview-screener kopyası (PyPI'dan kaldırıldı)
├── .github/workflows/    CI ve GitHub Pages demo yayını
└── docs/                 veri platformu dokümanı, yedek ve uyarı kılavuzu, inceleme ve denetim notları, README görselleri
```

## Bilinen sınırlar

- Piyasa verileri ücretsiz kaynaklardan gelir ve 15 dakika gecikmelidir; arayüz gecikmeyi belirtir.
- Haberler (Google News) BIST 100 şirketleri için 15 dakikada bir taranır. Diğer şirketler sırayla, her turda 20 şirket olarak taranır; onların haberleri birkaç saat gecikebilir.
- Kullanıcı hesabı yoktur: site herkese açık bir analiz ekranıdır. Yönetim işlemleri anahtarla korunur; takip listeleri, sayfa düzenleri ve "Sayfalarım" tarayıcıda saklanır (cihazlar arasında taşınmaz). Alarmlar ve hisse notları sunucuda, tarayıcının rastgele cihaz anahtarına bağlı tutulur; anahtar ve notlar çalışma alanı yedeğindedir. Çevrimdışı yapılan değişiklikler kuyrukta bekler, bağlantı gelince gönderilir.
- Hangi verinin nerede tutulduğu ve nasıl silineceği sitedeki [Gizlilik](https://hisse-analizi.duckdns.org/gizlilik) sayfasında anlatılır. Metin `dashboard/src/app/gizlilik/content.ts` dosyasındadır; saklanan veya gönderilen veri değişirse birlikte güncellenir.
- Veri asistanı bir dil modeli kullanır: yanıtlar kaynak gösterir ama hata içerebilir; soru metni ve sayfa bağlamı yapılandırılan sağlayıcıya (varsayılan NVIDIA) gönderilir, sunucu günlüklerine yazılmaz.
- KAP eklerinden metin katmanı olan PDF'ler ve tam sayfa JPEG taramalar okunur (bildirim başına en fazla 3 ek; taramalar görsel modelle, "yapay zekâ ile okundu" notuyla). Faks (CCITT), JBIG2 ve şerit taramalar adıyla listelenir.
- KAP önem düzeyi ve özetleri bir dil modelinden gelir ve hata yapabilir (bkz. [ölçüm](./docs/kap-onem-siniflandirma.md#ölçüm)); yalnızca son 72 saatin bildirimleri modele okutulur.
- iOS'ta Web Push yalnızca ana ekrana eklenmiş sitede çalışır (iOS 16.4+).
- iOS uygulaması web ile aynı kapsamda değildir (bkz. [mobile/README.md](./mobile/README.md)).
- Worker tek replika çalışacak şekilde tasarlanmıştır (bkz. [Mimari](#mimari)).

Değişiklik geçmişi [CHANGELOG.md](./CHANGELOG.md), yönetici özeti [PROJE_OZETI.md](./PROJE_OZETI.md), veri platformu ayrıntıları [docs/data-platform.md](./docs/data-platform.md), KAP önem sınıflandırması [docs/kap-onem-siniflandirma.md](./docs/kap-onem-siniflandirma.md) dosyasındadır.

## Lisans

Bu depoda açık kaynak lisansı tanımlanmamıştır. Yeniden kullanım ve dağıtım için depo sahibinden izin alınmalıdır.
