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
- **Bağlantı havuzu**: bir istek dış sağlayıcıyı beklerken veritabanı bağlantısı tutmaz. API'de boş
  bağlantı 5 sn içinde bulunamazsa ya da sorgu 15 sn'yi aşarsa `503` + `Retry-After` döner.
- **Hız sınırı**: önbellekten gelen yanıtlar `RATE_LIMIT_CACHED` (1500/dk), endpoint'i çalıştıran
  istekler ayrıca `RATE_LIMIT_DEFAULT` (300/dk) sayacına yazılır.
- **Bildirimler**: push kuyruğu `PUSH_CONCURRENCY` (5) paralel şeritte boşaltılır; yanıt vermeyen
  bir adres yalnızca kendi şeridini bekletir.

## Canlıya almadan önce: ziyaretçi adresi

Caddy'nin önünde başka bir vekil ya da tünel varsa, Caddy ziyaretçileri o vekilin adresiyle görür ve
**herkes tek hız sınırını paylaşır** (asistanın 60/gün sınırı dahil). Belirtisi, API günlüğündeki
`client_address_is_a_proxy` uyarısıdır. Çözüm, `.env` içinde o vekilin Caddy'den görünen adresi:

```
FRONT_PROXY_CIDRS=172.18.0.1/32
```

İki koşul sağlanmadan ayarlamayın:

1. Öndeki vekil `X-Forwarded-For` başlığını gönderiyor olmalı; göndermiyorsa ayar işe yaramaz.
2. Caddy'nin 80/443 portlarına internetten doğrudan ulaşılamamalı. Docker doğrudan gelenleri de aynı
   ağ geçidi adresiyle gösterebilir; o durumda isteyen herkes sahte adres yazıp sınırı aşabilir.

## Büyüdükçe sıradaki adım

| Belirti | Yapılacak |
|---|---|
| `dashboard` CPU'su sürekli %80 üstünde | `docker compose … up -d --scale dashboard=2` (durum tutmaz, Caddy yeni kopyayı kendisi bulur) |
| `database_busy` uyarıları | Önce yavaş sorguyu bulun; sonra `DB_POOL_SIZE` (API + worker toplamı 100'ün altında) |
| `app` CPU'su sürekli %80 üstünde | Aşağıdaki sınırı kaldırın, sonra ikinci API kopyası |
| Asistan sık sık "meşgul" | Sınır sağlayıcı kotasıdır; önce kota, sonra `ASSISTANT_MAX_CONCURRENT` |

**`app` ve `worker` tek kopya kalmalı.** API'nin önbellekleri, hız sınırları, asistan yuvaları ve
KAP istek aralığı süreç belleğindedir. İkinci kopya sınırları ikiye katlar ve dış sağlayıcılara iki
kat istek gönderir (KAP yoğun istekte IP'yi engeller). İkinci kopyadan önce bunların Redis gibi ortak
bir depoya taşınması gerekir. Worker'ın haber ve veri döngüleri de kopyaya hazır değildir.

## Ölçümü tekrarlamak

```bash
RATE_LIMIT_DEFAULT=1000000/minute RATE_LIMIT_CACHED=1000000/minute uvicorn src.api.app:app --port 8000
```

```bash
node scripts/load_test.mjs --mode mix --users 100 --duration 10
```

Betik yerel olmayan adresleri `--allow-remote` olmadan reddeder.
