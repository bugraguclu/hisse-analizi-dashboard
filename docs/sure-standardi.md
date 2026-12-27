# Süre standardı

Uygulamadaki her işin kaç milisaniye sürmesi gerektiği tek yerde duruyor:

- Ekran: `dashboard/src/lib/timing.ts` (hareketler `lib/motion.ts`), iPhone: `mobile/lib/timing.ts`
- Sunucu: `src/core/latency.py`

## Temel kural

**Veri bilerek bekletilmez.** "Fazla hızlı olmasın" yalnızca şunlar için geçerli: göz kırpıp kaybolan yükleniyor işareti, basıldığı anlaşılmayan düğme, okunmadan giden mesaj ve adım yazısı. Bunlar en az okunacak kadar ekranda kalır; veri hazırsa hemen gösterilir.

## Ekran

| Ne | Standart | Neden |
|---|---|---|
| Düğmeye basınca tepki | en çok 100 ms içinde başlar | 100 ms "anında" algılanıyor [1][2] |
| Açılan menü / pencere / kayma | 200 / 220 / 250–260 ms, en uzunu 400 | 100–400 ms aralığı; 500 ms sürükleniyor hissi [3] |
| Yükleniyor işareti | 200 ms'den önce görünmez (kutu başına tek animasyon, ek betik yok) | hızlı yanıtta göz kırpmasın [4] |
| Yenile düğmesinin işareti | en az 500 ms görünür | basıldığı anlaşılsın [4] |
| "Veri kaynağı bekleniyor" yazısı | 4 sn | sessiz bekleyiş bozuk sayfa sanılıyor |
| "Her zamankinden yavaş" yazısı | 10 sn | dikkat sınırı [1] |
| Yazarken arama (sunucuya giden) | son tuştan 300 ms sonra | iki tuş arası ortalama 239 ms [5] |
| Sayfadaki satırları süzme | 150 ms | istek yok, yalnızca gereksiz çizimi önler |
| Sayı aralığı (en az – en çok) | 500 ms | yarım sayı her şeyi eliyor |
| "Kopyalandı" | 2 sn | tek kelime |
| Bilgi / hata mesajı | 5 / 8 sn | hata daha uzun okunur |
| Geri al düğmeli mesaj | 10 sn | okuma, karar ve uzanma payı |
| Alarm mesajı | 20 sn | başka yere bakılıyor olabilir |
| Asistanın adım yazısı | en az 600 ms | okunabilsin; yanıt bunu beklemez |
| Aramanın / diğer isteklerin sınırı | 10 / 35 sn | aramayı kimse daha uzun beklemez |

Arama sonucunun toplam süresi 300 ms bekleme + 300 ms sunucu ile 1 saniyenin altında kalır.

## Sunucu

Her dört istekten üçü (p75) bu sürede yanıtlanmalı. "Önce" sütunu 23–26 Aralık 2026 canlı günlüğünden (32.943 istek), ms.

| İş | Standart | Önce (p75) |
|---|---|---|
| Arama, anlık fiyat, KAP akışı, haber | 300 | haber 6 (p50), KAP akışı 41 (p50), fiyat 215 |
| Fiyat grafiği, teknik analiz | 700 | grafik 1.083, sinyaller 212 (p50) |
| Tarama, sektör, makro | 1.000 | tarama 659, ekonomik takvim 1.629 |
| Şirket verileri | 1.000 | canlı oranlar 21.102, fiyat kartı 10.781, analist önerisi 10.227, temettü 10.199, bilanço tarihi 3.437, şirket bilgisi 2.934 |

Yavaşlığın sebebi: elde kayıtlı veri varken bile ziyaretçi, kaynağın yeni yanıtını 20 saniyeye kadar bekliyordu. Şimdi:

- Kayıtlı veri varsa yeni yanıt **1 saniye** beklenir. Gelmezse kayıtlı veri tarihiyle gösterilir, yeni veri arkada alınır ve ekran 4 saniyede bir sorup kendiliğinden yenilenir (en çok 5 kez).
- Fiyat taşıyan kayıt bir günden eskiyse böyle gösterilmez, yenisi beklenir.
- Fiyatın yanındaki ek bilgi (halka açıklık) **2 saniyede** gelmezse fiyat onsuz gösterilir; son bilinen oran kullanılır.
- Hiç kayıt yoksa beklenir; ekran ne beklendiğini yazar.
- Asistan ve arka plan işleri yeni veriyi beklemeye devam eder.

Ölçmek için (sunucuda; hisse ve ziyaretçi bilgisi yazmaz):

```bash
docker compose logs --no-log-prefix --since 24h api | python scripts/latency_report.py
```

## Asistan neden yavaşlatılmadı

240 kişilik bir çalışmada 2 saniyede başlayan yanıt, 9 saniyede başlayandan daha az düşünülmüş bulundu; ama yazarlar yapay gecikmenin aldatmaya yaklaştığı konusunda uyarıyor [6]. Beklerken yapılan işi göstermek memnuniyeti artırıyor [7]. Bu yüzden gecikme eklenmedi: gerçek adımlar okunabilir hızda gösterilir, uzun beklemede geçen saniye yazılır.

## Kaynaklar

1. [Nielsen – Response Times: The 3 Important Limits](https://www.nngroup.com/articles/response-times-3-important-limits/)
2. [web.dev – Core Web Vitals eşikleri](https://web.dev/articles/defining-core-web-vitals-thresholds)
3. [NN/g – Animation Duration](https://www.nngroup.com/articles/animation-duration/)
4. [Firefox Acorn – Loading indicators](https://acorn.firefox.com/latest/foundations/global-patterns/loading-indicators-SKyqf3Lj) (200 ms sınırı; en az gösterim orada 400 ms, burada 500)
5. [Dhakal vd. 2018 – 136 milyon tuş vuruşu](https://www.pokristensson.com/pubs/DhakalEtAlCHI2018.pdf)
6. [LLM yanıt gecikmesi, 2026, N=240](https://arxiv.org/html/2604.06183)
7. [Buell ve Norton 2011 – The Labor Illusion](https://www.hbs.edu/ris/Publication%20Files/Norton_Michael_The%20labor%20illusion%20How%20operational_f4269b70-3732-4fc4-8113-72d0c47533e0.pdf)

150, 500, 600 ms ile mesaj süreleri (5/8/10/20 sn) doğrudan bir ölçümden değil, bu kaynakların aralıklarından seçilmiş tasarım kararlarıdır.
