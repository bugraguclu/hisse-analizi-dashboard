# Borsa takvimi: tatil, ani kapanış ve devre kesici

Site, borsanın açık olup olmadığını tek bir ana kayıttan okur. Kayıtta her yılın çalışma günleri, yarım günleri ve tatilleri durur; kaynağı Borsa İstanbul'un kendi yayınlarıdır.

## Kayıt nasıl güncellenir?

1. **Bak:** resmî tatil tablosu saatte bir, Borsa İstanbul'un KAP duyuruları 20 saniyede bir okunur.
2. **Karşılaştır:** kayıttan farklı bir gün varsa "bekleyen değişiklik" olur. Site eski kaydı göstermeyi sürdürür.
3. **Doğrula:** NVIDIA Nemotron aynı resmî metni kendisi okur. Programın ne bulduğu ona söylenmez, yalnızca "hangi günler kapalı ya da yarım gün?" diye sorulur.
4. **Güncelle:** ikisi aynı günleri bulduysa değişiklik kayda geçer; kimin, ne zaman, hangi belgeyle doğruladığı yazılır. Genellikle birkaç saniye sürer.

- Nemotron farklı okursa kayıt değişmez, hemen **Doğrulanmayan takvim değişikliği** uyarısı gelir. Son kararı siz verirsiniz; model saatte bir yeniden sorulur.
- Nemotron yanıt vermezse dakikada bir yeniden sorulur, 10 dakika sonra uyarı gelir. Yedek model yalnızca onaylayabilir; farklı okuması bir şey kanıtlamaz.
- Devre kesici ve gün içi durdurma doğrulama beklemez: hiçbir çalışma gününü değiştirmez, kısa sürer ve KAP'ta sabit bir formla yayımlanır.
- Bu ve gelecek yılın tabloları, değişmemiş olsalar da bir kez doğrulanır.

Kaydın tamamı `GET /market/calendar?year=2027` adresinde ya da komutla görülür:

```bash
docker compose exec worker python -m src.workers.calendar_worker --year 2027
```

Ayarlar: `MARKET_CALENDAR_VERIFY_MODEL` (boş bırakılırsa doğrulama yapılmaz), `MARKET_CALENDAR_VERIFY_FALLBACK_MODEL`. Anahtar asistanla ortaktır: `LLM_API_KEY`. Anahtar yoksa değişiklikler bekler ve uyarı gelir.

## Kaynaklar

| Bilgi | Resmî kaynak | Ne sıklıkla okunur | Sitede görünme |
|---|---|---|---|
| Endekse bağlı devre kesici, tüm hisselerde durdurma, yeniden başlama | Borsa İstanbul'un KAP bildirimleri | 20 saniyede bir (KAP listesi en çok 45 saniyelik kopya) | bildirimden sonra 1–2 dakika |
| Sonradan ilan edilen tatil, ani kapanış, yarım gün | Aynı bildirimler | aynı | 1–2 dakika |
| Yıllık tatil ve yarım günler | [Resmî tatil sayfası](https://www.borsaistanbul.com/resmi-tatil-gunleri) ve oradaki yıllık pay piyasası PDF'i | saatte bir; tatil ya da seans saati geçen bir bildirimden sonra hemen | en geç 1 saat |

- Metin kesin okunamazsa tahmin yürütülmez: takvim değişmez, **Okunamayan borsa duyurusu** uyarısı gelir.
- Kaynak yanıt vermezse son doğru takvim geçerli kalır. Hiç veri yoksa pakete gömülü resmî tablolar (2016–2027) kullanılır.
- Tek bir hissenin devre kesicisi borsanın durumunu değiştirmez.

## Takvim nerelerde kullanılır?

Üst şeritteki durum, özel günlerde şeridin altındaki bilgi satırı, fiyatların yenilenme saatleri, günlük barın kesinleşme saati (yarım gün 13:00), kapanış işleri, alarmlar, veri kontrolleri, asistan ve bekçi aynı takvimi okur. Durum herkese açık olarak `GET /market/session` adresindedir.

## Kontrol testi

Bir değişikliğin siteye ulaşmaması üç ayrı yoldan yakalanır:

1. **Bağımsız karşılaştırma** — `scripts/check_market_calendar.py` uygulamanın kodunu kullanmaz. Resmî sayfayı ve KAP'ı kendisi okur, canlı sitenin gösterdiğiyle karşılaştırır. Bekçi bunu her turda çalıştırır. Gelecek yılın tablosu sayfaya konana kadar yalnızca PDF olduğundan, o yıl için kanunla sabit tatiller denetlenir; dinî bayramları 3. yol ve gerçek işlemler kapsar.
2. **Gerçek işlemler** — takvim ne derse desin hisselerde hacmin artıp artmadığına bakılır. Açık görünürken 20 dakika işlem geçmezse ya da kapalı görünürken işlem geçerse uyarı gelir. Hiçbir duyuruya dayanmaz.
3. **Kaynak denetimi** — okunamayan sayfa ya da bildirim, eksik gelecek yıl tablosu ve birbiriyle çelişen resmî kaynaklar.

```bash
python3 scripts/check_market_calendar.py https://site-adresi
```

`TAMAM`: site güncel (çıkış kodu 0). `SORUN`: resmî bir değişiklik sitede yok (1). `OKUNAMADI`: kaynak yanıt vermedi, karar verilemez (2).

## Elle düzeltme

Okunamayan bir duyuru ya da doğrulanmayan bir değişiklik geldiğinde, worker çalışırken (kimlik uyarı mesajının sonunda yazar):

```bash
docker compose exec worker python -m src.workers.calendar_worker --show
docker compose exec worker python -m src.workers.calendar_worker --day 2027-03-12=closed   # half, open; clear geri alır
docker compose exec worker python -m src.workers.calendar_worker --ack 1720000             # bildirimle ilgilenildi
docker compose exec worker python -m src.workers.calendar_worker --approve table:2027      # bekleyen değişikliği kayda al
docker compose exec worker python -m src.workers.calendar_worker --reject table:2027       # bekleyen değişikliği at
```

Gömülü tabloları yenilemek isteğe bağlıdır: `python scripts/update_market_calendar_seed.py`.
