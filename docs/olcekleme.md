# Ölçekleme

Ölçüm tarihi: 2026-12-26. Aracı: `scripts/load_test.mjs`. Veri: 630 şirket, 120.000 KAP
bildirimi, 315.000 günlük bar (sentetik; yaklaşık bir yıllık büyüme). Makine: 10 çekirdekli
geliştirici Mac'i. **Sunucudaki mutlak sayılar daha düşük olur; oranlar yol göstericidir.**

## Ölçülen sonuç

| 100 eşzamanlı istemci, karışık trafik | istek/sn | p95 |
|---|---|---|
| Önceki kod, API | 6 | 30 sn |
| Yeni kod, API | 9.586 | 15 ms |
| Yeni kod, Next.js vekili üzerinden | 2.032 | 85 ms |
| Yeni kod, yanıt önbelleği kapalı (alt sınır) | 36 | 5,5 sn |

Karışık trafik aynı 14 adresi tekrar eder; gerçek kullanımda farklı hisse ve filtreler önbelleğe
daha az denk gelir. Bu yüzden gerçek kapasitenin son iki satırın arasında kalması beklenir. Dış sağlayıcılara giden soğuk
istekler (hiç açılmamış bir hisse sayfası) ölçülmedi.

## Ne nasıl çalışıyor

- **KAP akışı** (`src/db/repository.py`): "en yeniler" sayfası tüm tabloyu gruplamak yerine tarih
  indeksinden küçük bir pencere okur (1.700 ms → 5 ms). Sayımlar URL metni yerine 64 bit özetle
  yapılır; facet'ler tek taramada çıkar. Pencereden okunan sayfanın tam
  gruplamayla aynı olduğu `tests/unit/test_events_page_pg.py` ile denetlenir.
- **Ortak yanıt önbelleği** (`src/api/response_cache.py`): herkese açık okuma uçlarının hazır yanıtı
  10–60 sn paylaşılır. Süresi dolan yanıt kısa bir süre daha verilir, arkada tek istek tazeler.
  Kişisel, yönetici ve asistan uçları listede değildir. **Yeni bir uç eklerken:** yanıtı URL dışında
  bir şeye (başlık, cihaz anahtarı) bağlıysa `POLICIES` listesine eklemeyin.
- **Ortak depo** (`src/core/shared_store.py`): `REDIS_URL` doluysa sınırlar, asistan yuvaları, KAP sırası
  ve hazır yanıtlar tüm API kopyaları ve worker arasında ortaktır.
- **Bağlantı havuzu**: bir istek dış sağlayıcıyı beklerken veritabanı bağlantısı tutmaz. API'de boş
  bağlantı 5 sn içinde bulunamazsa ya da sorgu 15 sn'yi aşarsa `503` + `Retry-After` döner.
- **Hız sınırı**: önbellekten gelen yanıtlar `RATE_LIMIT_CACHED` (1500/dk), endpoint'i çalıştıran
  istekler ayrıca `RATE_LIMIT_DEFAULT` (300/dk) sayacına yazılır.
- **Bildirimler**: push kuyruğu `PUSH_CONCURRENCY` (5) paralel şeritte boşaltılır; yanıt vermeyen
  bir adres yalnızca kendi şeridini bekletir.

## Ziyaretçi adresi: önce bakın, gerekirse ayarlayın

Hız sınırı ziyaretçinin adresine göre sayılır. Caddy'nin önünde başka bir vekil ya da tünel varsa ve
gerçek adresi iletmiyorsa **herkes tek hız sınırını paylaşır** (asistanın günlük sınırı dahil).

Önce günlüğe bakın:

```bash
docker compose logs --since 24h app | grep http_request
```

`client` alanında farklı internet adresleri görünüyorsa düzen doğrudur, **bir şey yapmayın**. Hep aynı
iç adres (`172.…`, `10.…`, `127.…`) görünüyorsa ya da `client_address_is_a_proxy` uyarısı varsa çözüm
öndeki vekilin türüne bağlıdır:

| Öndeki vekil | Gerçek adresi nasıl iletir | Yapılacak |
|---|---|---|
| HTTPS'i kendisi çözer (yük dengeleyici, CDN) | `X-Forwarded-For` başlığı | `.env` içinde `FRONT_PROXY_CIDRS=<vekilin Caddy'den görünen adresi>/32` |
| Bağlantıyı çözmeden aktarır (TCP aktarımı, SSH tüneli) | Yalnızca PROXY protokolü | Vekilde PROXY protokolünü açın, Caddyfile'a aşağıdaki bloğu ekleyin. `FRONT_PROXY_CIDRS` burada işe yaramaz |

```
servers {
	listener_wrappers {
		proxy_protocol {
			timeout 5s
			allow <vekilin Caddy'den görünen adresi>/32
		}
		tls
	}
}
```

İki yöntemde de izin verilen adresten yalnızca o vekil gelebilmeli. Docker, dışarıdan doğrudan gelen
bazı bağlantıları (özellikle IPv6) kendi ağ geçidi adresiyle gösterir; ağ geçidi adresine izin
verdiyseniz ve 80/443 internete doğrudan açıksa isteyen sahte adres yazıp sınırı aşabilir.

## Sunucu kendi Caddyfile'ını kullanıyorsa

Fazladan bir compose dosyası `/etc/caddy/Caddyfile` yerine başka bir dosya bağlıyorsa, depodaki
`deploy/Caddyfile` değişiklikleri canlıya **kendiliğinden geçmez**. Hangi dosyanın bağlı olduğunu görmek
için:

```bash
docker inspect <caddy konteyneri> -f '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}'
```

O durumda gereken bölümü elle taşıyın; dosyanın tamamını değiştirmeyin, başka siteleri de barındırıyor
olabilir. `dashboard`'u çoğaltmak için gereken bölüm `reverse_proxy` içindeki `dynamic a` bloğudur;
onsuz Caddy yükü kopyalara düzgün dağıtmaz.

## Büyüdükçe sıradaki adım

| Belirti | Yapılacak |
|---|---|
| `dashboard` CPU'su sürekli %80 üstünde | `docker compose … up -d --scale dashboard=2` (durum tutmaz; Caddy yeni kopyayı `deploy/Caddyfile` ile kendisi bulur, özel Caddyfile için yukarıya bakın) |
| `database_busy` uyarıları | Önce yavaş sorguyu bulun; sonra `DB_POOL_SIZE` (API + worker toplamı 100'ün altında) |
| `app` CPU'su sürekli %80 üstünde | Redis'i açın, sonra ikinci API kopyası (aşağıda) |
| Asistan sık sık "meşgul" | Sınır sağlayıcı kotasıdır; önce kota, sonra `ASSISTANT_MAX_CONCURRENT` |

**`REDIS_URL` boşken `app` tek kopya kalmalı.** Hız sınırları, asistan yuvaları ve KAP istek aralığı o
zaman süreç belleğindedir; ikinci kopya hepsini ikiye katlar. **`worker` her durumda tek kopyadır.**

## Birden çok API kopyası

`.env` dosyasına ekleyin ve her zamanki komutla başlatın:

```
COMPOSE_PROFILES=redis
REDIS_URL=redis://redis:6379/0
APP_REPLICAS=2
```

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

- Bu satırlar yokken hiçbir şey değişmez: `redis` konteyneri başlamaz, imajı da indirilmez.
- `REDIS_URL` tek API kopyasıyla da işe yarar: bugün API ve worker kap.org.tr'ye birbirinden habersiz
  istek atar, Redis ile aynı sırayı paylaşırlar.
- API günlüğünde `api_startup` satırı `shared_store: true` göstermeli. `APP_REPLICAS` 1'den büyük ama
  `REDIS_URL` boşsa `api_replicas_without_shared_store` uyarısı yazılır.
- Her API kopyası en çok 1 GB bellek ve 25 veritabanı bağlantısı kullanır. İki kopya ve worker 75
  bağlantı eder; üçüncü kopyadan önce `DB_POOL_SIZE` ya da `DB_MAX_OVERFLOW` düşürülmeli (sınır 100).
- Geri dönüş: `APP_REPLICAS=1` yapın, diğer iki satırı silin, `up -d` çalıştırın, ardından
  `docker compose -f docker-compose.yml -f docker-compose.prod.yml rm -sf redis`.

### Neler ortak, Redis durunca ne olur

Redis'e giden bir komut en çok yarım saniye bekler (KAP sırası 2 sn). İlk hatadan sonra Redis'e istek
yolunda hiç gidilmez; arkada, istek geldikçe, 5 sn arayla yoklanır ve düzelince kendiliğinden dönülür.
Kesinti dakikada en çok bir kez `shared_store_unavailable`, dönüş `shared_store_recovered` olarak yazılır.

| Parça | Redis varken | Redis durunca | Neden |
|---|---|---|---|
| İstemci başına hız sınırları, asistanın dakika/gün kotası, hatalı yönetici girişi | Tüm kopyalar tek sayaç | **Açık kalır**, kopya başına sınır sürer | Ziyaretçiyi Redis yüzünden geri çevirmek daha kötü. Her kopya zaten kendi sayısını da tuttuğu için sıfırdan başlamaz |
| Önbellekten gelen yanıtların sınırı (1500/dk) | Arkada, 30'ar 30'ar bildirilir | Aynı | Hazır yanıt Redis'i beklemesin. Sınır kopya başına en çok bir paket (30) aşılabilir |
| Asistan yuvaları | Toplam `ASSISTANT_MAX_CONCURRENT` | **Açık kalır**, kopya başına aynı sayı | En kötü sonuç sağlayıcının 429'u; asistan bunu zaten karşılıyor. Ölen kopyanın yuvası 2 dk içinde boşalır |
| kap.org.tr sırası ve engel molası | API kopyaları ve worker tek sırada; birinin yediği engel hepsini durdurur | **Yavaşlar**: her süreç aralığı 3 katına çıkarır (3 → 9 sn) | Sunucu IP'sinin engellenmesi herkesi ~6 dk KAP'sız bırakır; yavaş yanıt yalnızca bir ziyaretçiyi bekletir. Kesinti sırasında yenen engeli diğer süreçler birer istekle öğrenir |
| Yanıt önbelleği | Ortak; bir yanıtı tek kopya üretir, diğerleri alır | **Açık kalır**, her kopya kendisi üretir | Yalnızca fazladan iş. İlk okuma yine süreç belleğindendir. Başka kopyayı bekleme en çok 3 sn |

Redis diske yazmaz ve dışarı açılmaz. Yeniden başlarsa sayaçlar sıfırlanır (bugün API yeniden
başlayınca olduğu gibi); süren bir KAP molasını yalnızca onu görmüş süreçler hatırlar.

**Bellek:** 128 MB, `noeviction`. LRU ile dolan bellek günlük kotayı ya da KAP molasını silebilirdi. Onun
yerine uygulama, belleğin dörtte üçü dolunca Redis'e yeni yanıt yazmayı bırakır; kalan pay sayaçlarındır.
Yanıtlar en geç 11 dakikada kendiliğinden silinir. Anahtarlar kod özetini taşır, yeni sürüm eskinin
yanıtını okumaz.

### İstekler kopyalara nasıl dağılır

Caddy API'yi görmez; yalnızca `dashboard` kopyalarına gider. API'yi Next.js vekili çağırır:
`http://app:8000` adı Docker DNS'inde tüm `app` konteynerlerine çözülür ve Node'un `fetch`'i açık
bağlantıları yeniden kullanır. Aynı ada iki adres veren yerel bir denemede (Node 24, sırası değişen DNS):

- 40 eşzamanlı istemcide istekler 506 / 494 bölündü, tek tek isteklerde de yarı yarıya.
- Boşta kalan bağlantı birkaç saniyede kapanıyor ve ad yeniden çözülüyor; yeni kopya böyle devreye girer.
- Bir kopya ölünce açık bağlantıdaki ilk istek hata aldı (vekil 502 döner), sonraki 99 istek sorunsuz
  diğer kopyaya gitti, DNS ölü adresi hâlâ verse bile.

Yani ayrı bir yük dengeleyici gerekmez. Docker'ın kendi DNS'iyle ve gerçek sunucuda **denenmedi**; açtıktan
sonra iki kopyanın günlüklerinde istek sayılarını karşılaştırın.

### Süreç belleğinde kalanlar

| Durum | Karar |
|---|---|
| `adapter_cache` ve tek uçuş görevleri (`src/adapters/utils.py`) | Kopya başına uygun: süreleri kısa. İki kopya aynı veriyi birer kez çekebilir; sık açılan sayfalarda ortak yanıt önbelleği bunu zaten önler |
| `sector_service._memo`, `fundamentals_service._reference_cache` / `_cpi_cache` | Kopya başına uygun: veritabanından türetilir |
| `fundamentals_service._state` (yenileme görevleri, kilitler) | Kopya başına uygun: aynı hisse iki kopyada birden yenilenebilir, kayıt aynı satıra yazılır |
| Devre kesiciler: `market_service._store_down_until`, `_isy_failed_until`, TradingView yeniden bağlanma | Kopya başına uygun: her süreç arızayı kendisi görür |
| HTTP istemcisi, iş parçacığı havuzu, veritabanı havuzu, `lru_cache`'ler | Kopya başına olmalı |
| TradingView grafik bağlantısı (`tradingview_chart._client`: süreç başına 1 bağlantı, 8 oturum; `macro_markets`: 3) | **Kopya başına kalıyor.** Sınır bağlantıya ait, ikinci kopya ikinci bir bağlantı demek |
| İş Yatırım eşzamanlılığı (`isyatirim_prices`: 4, `FUNDAMENTALS_ISY_CONCURRENCY`: 3) | **Kopya başına kalıyor**, toplam tavan kopya sayısıyla artar. İş Yatırım 403/429 dönmeye başlarsa kopya başına değeri düşürün |
| Google News aralığı (`news._pace_state`), `news_worker._polled` / `_universe_cursor` | **Tek süreç**: yalnızca worker kullanır |
| Bildirim, push, haber, piyasa, temel veri, makro ve kalite döngüleri | **Tek süreç**: worker |

**Worker tek kopya:** worker başlarken veritabanında bir kilit alır. İkinci worker döngülerini
başlatmaz, `worker_waiting_for_lock` yazar ve ilki kapanınca devralır. Kilit bağlantısı koparsa geri
alınır; o arada başka worker aldıysa eski worker kapanır. `WORKER_SINGLE_REPLICA=false` kilidi kaldırır.

## Ölçümü tekrarlamak

```bash
RATE_LIMIT_DEFAULT=1000000/minute RATE_LIMIT_CACHED=1000000/minute uvicorn src.api.app:app --port 8000
```

```bash
node scripts/load_test.mjs --mode mix --users 100 --duration 10
```

Betik yerel olmayan adresleri `--allow-remote` olmadan reddeder.
