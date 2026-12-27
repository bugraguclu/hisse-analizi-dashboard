# KAP bildirimlerinin önem sınıflandırması

Her KAP bildirimi üç önem düzeyinden birini alır: **Yüksek** (`HIGH`), **İzle** (`WATCH`) ya da **Bilgi** (`INFO`). Bu düzey iki yerde kullanılır:

- KAP akışındaki önem filtresi;
- KAP alarmlarının hangi bildirimde push göndereceği (alarm kurulurken seçilen en düşük düzey).

Bu belge önem düzeyinin nasıl verildiğini, nasıl ölçüldüğünü ve bilinen sınırları anlatır.

Kod:
- [`src/services/kap_triage.py`](../src/services/kap_triage.py): istem, girdi ve korumalar;
- [`src/workers/triage_worker.py`](../src/workers/triage_worker.py): kuyruk ve push bekletme;
- [`src/services/event_service.py`](../src/services/event_service.py): sabit form tablosu ve kurallar;
- [`src/services/pdf_ocr.py`](../src/services/pdf_ocr.py): taranmış ekler.

## Akış

```mermaid
flowchart LR
    kap["Yeni KAP bildirimi"] --> fixed{"Sabit form mu?"}
    fixed -- evet --> table["Tablodaki önem<br/>(anında, modelsiz)"]
    fixed -- hayır --> rules["Kural önemi + push 5 dk bekletilir"]
    rules --> content["İçerik worker'ı:<br/>metin + PDF ekleri<br/>(taramalar görsel modelle)"]
    content --> llm["kap_triage worker'ı:<br/>model önemi + tek cümle özet"]
    llm --> release["Bekleyen push'lar<br/>model önemiyle gider"]
```

1. **Sabit formlar.** Önemi içerikten bağımsız olan KAP formları `FIXED_FORM_SEVERITY` tablosuyla, bildirim alınır alınmaz karara bağlanır. Model bu formları hiç görmez. Örnekler:
   - Finansal Rapor → Yüksek;
   - Pay Bazında Devre Kesici → İzle;
   - sorumluluk beyanı, faaliyet raporu, piyasa yapıcılığı, borçlanma aracı ihraçları, SPK işlem yasağı toplu duyurusu, hak kullanımı → Bilgi.

   Bildirimlerin yaklaşık yarısı bu yoldan geçer.
2. **İçeriği değişen formlar.** Özel Durum Açıklaması, Pay Alım Satım, Geri Alım, Kredi Derecelendirmesi, Kâr Payı, Sermaye Artırımı gibi formlar önce eski anahtar kelime kurallarının önemini alır. Push kaydı `KAP_TRIAGE_HOLD_SECONDS` (varsayılan 300 sn) boyunca bekletilir.
3. **Tam metin.** İçerik worker'ı bildirimin metnini ve PDF eklerinin metnini önbelleğe alır. Metin katmanı olmayan, tam sayfa JPEG taramalar `KAP_OCR_MODEL` ile okunur (ek başına en fazla 3 sayfa) ve `ocr` durumuyla saklanır.
4. **Model kararı.** `kap_triage` worker'ı son `KAP_TRIAGE_LOOKBACK_HOURS` (72 sa) içindeki bildirimleri en yeniden başlayarak modele okutur. Modelin gördükleri:
   - şirket kodu ve adı (5'ten fazla şirketi ilgilendiren toplu duyurularda şirket sayısı ve ilk beş kod);
   - form adı ve konu;
   - bildirim metni (4.000 karakter);
   - eklerin metni (toplam 7.000, ek başına 4.000 karakter).

   Model JSON şemasıyla bir önem düzeyi ve tek cümlelik bir özet döndürür. Kuralların verdiği önem modele gösterilmez, böylece model ona yaslanamaz.
5. **Push.** Karar gelince bekleyen push kayıtları serbest bırakılır ve modelin önemiyle gider. Model geç kalırsa push kural önemiyle gider. Sonradan gelen karar önemi yükseltirse, son `KAP_TRIAGE_LATE_ALERT_MINUTES` (60 dk) içindeki bildirimler için kural başına tek seferlik gecikmeli push gönderilir.

Saklama: `normalized_events.triage_json` alanı şunları tutar:
- `source`: `ai` ya da `form`;
- `model` ve `v` (istem sürümü, `TRIAGE_VERSION`);
- `severity`, `summary`;
- `rule_severity`: yerine geçtiği eski önem; denetim ve ölçüm için.

API'de `EventOut.severity_source` (`ai` / `form` / `rules`) ve `EventOut.ai_summary` alanları bulunur. Panel model özetini "Yapay zekâ özeti" kutusunda ve ✦ işaretiyle gösterir.

## Korumalar

- **Rakam koruması:** özette metinde geçmeyen iki ya da daha fazla basamaklı bir sayı varsa özet atılır (`grounded_summary`). Önem kararı yine kullanılır.
- **Özet uzunluğu:** model en fazla 400 karakter yazabilir. Özet 240 karakterde, bir kelime sınırında `…` ile kesilir. Kesim cümle sonuna göre yapılmaz, çünkü "2. oturum" gibi sıra sayıları da ". " ile biter.
- **Şirket adı:** modele şirketin adı verilir ve istem başka bir şirket adı yazmasını yasaklar. Bildirimler çoğunlukla "Şirketimiz" der. Ad verilmediğinde model TCELL için "Türk Telekom" yazmıştı.
- **Sabit form önceliği:** bir form sonradan tabloya eklenirse yeniden sınıflandırma (`reclassify_events`, `POST /admin/events/reclassify`) o formun eski model kararlarını da tablodaki öneme çevirir. Diğer durumlarda model kararı kural değişikliklerinden etkilenmez.
- **Sağlayıcı hatası:** zaman aşımı ya da 429 alınırsa döngü `KAP_TRIAGE_BUSY_SECONDS` (120 sn) durur ve bildirim kural önemini korur. 429 sürerse yedek model (`KAP_TRIAGE_FALLBACK_MODEL`) bir kez denenir. Şemaya uymayan yanıtlar deneme sayılır ve 3 denemeden sonra bildirim kural önemiyle kalır.
- **Kapatma:** `KAP_TRIAGE_ENABLED=false` ya da dil modeli anahtarının olmaması eski kuralları aynen geri getirir. Bu durumda push bekletilmez.

## Ölçüm

### Yöntem

Önem düzeyinin tek bir "doğru" cevabı yoktur. Bu yüzden ölçüm ürünün kendi sorusuna göre yapıldı:

> "Bu hisseyi tutan bireysel yatırımcı bu bildirimi bugün telefonuna bildirim olarak ister mi?"

- **Yüksek:** evet.
- **İzle:** hisse akışında görmeye değer, acil değil.
- **Bilgi:** rutin, güvenle atlanabilir.

Örneklem ve etiketleme:
- Canlı veritabanından, istem ayarında ve ilk ölçümde kullanılmamış 160 bildirim rastgele seçildi. Sabit formlar dahil, bildirimlerin gerçek dağılımı korundu.
- Her bildirimi üç ayrı etiketçi (dil modeli) PDF ekleriyle birlikte okudu.
- Etiketçiler ne kuralların ne de sistemin kararını gördü. Sistem istemini de bilmiyorlardı.
- Doğru cevap çoğunluk oyuyla belirlendi: 111 Bilgi, 42 İzle, 7 Yüksek.
- Etiketçiler kendi aralarında %76–91 oranında anlaştı. Bu, ulaşılabilecek isabetin üst sınırı hakkında fikir verir.

Sistem gerçek modelle (Nemotron 3 Ultra) her bildirimde üç kez çalıştırıldı.

### Sonuçlar (160 bildirim, Aralık 2026)

| | Eski kurallar | Model, istem v2 | Model, istem v3 |
|---|---|---|---|
| Doğru önem | 69/160 (%43) | 95/160 (%59) | 99/160 (%62) |
| "Yüksek" dediklerinden gerçekten önemli olan | 5/38 (%13) | 6/15 (%40) | 6/11 (%55) |
| Gerçek "Yüksek"lerden yakalanan | 5/7 | 6/7 | 6/7 |
| İki kademe hata (Bilgi↔Yüksek) | 22 | 3 | 0 |
| Üç çalıştırmada kararı değişen | – | 4/81 | 5/79 |
| Yanlış bilgi içeren özet | – | 7/74 | 4/68 |

v3 sütunu, v2 ölçümünde bulunan hatalar düzeltildikten sonra **aynı** 160 bildirimde ölçüldü. Bu yüzden v3'teki iyileşme gerçek performansı olduğundan iyi gösterir. Yeni ve bağımsız bir örneklemle tekrar ölçülmelidir.

Diğer ölçümler:
- **İşletme:** 243 model çağrısında hata yok. Yanıt süresi medyan 2,7 sn, %90'lık dilimde 4,6 sn.
- **Kalan farkın çoğu Bilgi ile İzle arasında:** devre kesici, günlük geri alım işlemi, yöneticilerin pay alımları. Sistem bunlara İzle, etiketçiler Bilgi diyor. Bu fark varsayılan alarm düzeyinde (Yüksek) push'u etkilemez.
- **Tartışmalı "Yüksek"ler:** genel kurulda onaylanan kâr payı, yönetim kurulu başkanının vefatı, büyük bir iştirakin devrinin tamamlanması. İstem bunlara bilerek Yüksek der; etiketçiler İzle dedi.

İlk ölçüm (140 bildirim, %94 doğruluk, %93 Yüksek isabeti) istemi yazan kişinin kendi etiketleriyle yapılmıştı. Kuralları da yeni istemin ölçütüyle puanladığı için gerçek performansı olduğundan iyi gösterdi.

### Model değişikliği (27 Aralık 2026, istem v4)

Nemotron 3 Ultra bu anahtarda 23 Aralık'tan beri 404 döndürdüğü için önce `nemotron-3.5-super-vl-120b-a12b` denendi. Ultra'nın Aralık'ta karar verdiği 119 bildirim yeni modele verildi. İkisinin ayrıştığı 40 bildirim, modellerin kararları görülmeden etiketlendi (etiketleyen: Claude).

| 40 tartışmalı bildirim | Ultra, v3 | Super VL, v3 | Super VL, v4 |
|---|---|---|---|
| Doğru önem | 21 | 19 | 32 |

- v4 aynı 40 bildirime bakılarak yazıldı; bu sayı gerçek performansı olduğundan iyi gösterir.
- İstem ayarında kullanılmayan 50 bildirimde Super VL (v4) 44 kez Ultra ile aynı kararı verdi. Bunlar etiketlenmedi.

### Model yarışı (28 Aralık 2026, istem v4)

Anahtarda çalışan beş model aynı 89 etiketli bildirimle denendi: yukarıdaki tartışmalı bildirimlerin 39'u ve istem yazılırken hiç kullanılmayan, Ekim-Aralık'tan 50 yeni bildirim. Yeni 50'nin etiketleri modeller çalışmadan önce yazıldı (etiketleyen: Claude); 14'ünde iki önem de doğru sayıldı.

| Model | Tartışmalı 39 | Yeni 50 | Kaçan "Yüksek" (10) | Fazladan "Yüksek" |
|---|---|---|---|---|
| **qwen4-35b-a3b** | 33 | 48 | 0 | 5 |
| nemotron-3.5-super-vl-120b-a12b | 29 | 47 | 3 | 3 |
| laguna-xs-2.1 | 26 | 40 | 2 | 13 |
| nemotron-3.5-lightning-30b-a3b | 24 | 39 | 4 | 11 |
| nemotron-3-nano-omni-30b-a3b | 16 | 26 | 2 | 27 |

- Qwen4 ikinci turda 89'da 83 bildi ve yine "Yüksek" kaçırmadı. Yeni 50 bildirimde Super VL ile arasındaki 1 bildirimlik fark tek başına anlamlı değildir; seçim kaçırılan "Yüksek"lere ve özetlerin diline dayanır.
- İkisi de art arda çok istekte 429 verdi; sınır modele özeldir (Super VL reddederken Qwen4 yanıtladı). Bu yüzden asıl model Qwen4 (`KAP_TRIAGE_MODEL`), yedek Super VL'dir.
- Şirket adı verilmeyen denemede Qwen4 bir özette yanlış şirket adı yazdı. Canlıdaki gibi ad verilen turda yanıt gelen 53 bildirimde (16'sı 429) başka şirketin adı görülmedi, önem 50/53 doğruydu.
- Asistanda Qwen4 seçilmedi: SISE sorularının yarısında şirkete "Tüpraş" dedi ve ortanca yanıt süresi 7,8 sn oldu (Super VL 3,7 sn, bir gün önceki ölçüm).
- Kimi K3.1 Pro, GLM 5.3 Flash, MiniMax M3.1 Flash, Step 5 ve Inkling 2 Small bu anahtarla 80 saniyeden geç yanıt verdi ya da hiç vermedi; denenemedi.

## Bilinen sınırlar

- Taramalardan yalnızca tam sayfa JPEG olanlar okunur. Faks (CCITT), JBIG2 ve şerit taramalar "okunamadı" olarak modele bildirilir.
- Geriye dönük işleme yoktur: yalnızca son 72 saatin bildirimleri modele gider, daha eskiler kural önemiyle kalır. İstem sürümü değişince eski kararlar kendiliğinden yenilenmez.
- Model şirketin ölçeğini bilmez; tutarı ancak metinde yazıyorsa ölçekle karşılaştırabilir.
- Özetler rakam korumasından geçer, ama rakamın neye ait olduğu (üst sınır ya da gerçekleşen tutar, geçmiş ya da gelecek tarih) yalnızca istemle korunur. v3'te yanlış kalan 4 özetin hepsi bu türdendi: azami tutar gerçekleşmiş gibi yazıldı, geçmiş duruşma tarihi sonraki duruşma diye verildi, 295 uçak 295 motor diye yazıldı, ihaleye katılan firmalar ön yeterlilik almış gibi anlatıldı.
- NVIDIA kotası veri asistanıyla ortaktır. Çağrılar arasında 3 sn beklenir.
