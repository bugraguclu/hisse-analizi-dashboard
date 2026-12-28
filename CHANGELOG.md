# Değişiklik Günlüğü

## Yayımlanmamış

### Yapay zekâ yeni modellerde: KAP önemi Qwen4, asistan Nemotron 3.5 Super VL

- **Neden:** NVIDIA, `nemotron-3-ultra-550b-a55b` modelini 23 Aralık'tan beri "bulunamadı" (404) diye geri çeviriyordu; KAP önem ayrımı durmuştu. Beş model aynı işlerde denendi. KAP önemi artık `qwen/qwen4-35b-a3b` (`KAP_TRIAGE_MODEL`, yoğunlukta yedeği Super VL), asistan `nvidia/nemotron-3.5-super-vl-120b-a12b` (`LLM_MODEL`) kullanır.
- **KAP önemi:** yönerge netleşti: ulusal kredi notundaki kademe değişikliği, yaklaşık 1 milyar TL ve üzerindeki sözleşmeler ve pazar değişikliği "yüksek"; fon, banka ve yabancı kurumların alım satımları ile MKK'nın günlük pay listeleri "bilgi" (`TRIAGE_VERSION` 4).
- **Asistan:** milyar ile milyon karışırsa rakam veriyle karşılaştırılıp düzeltilir; yanıta karışan Çince sözcükler silinir; "BIST 100 bugün kaç?" gibi sorular veriye bakılmadan yanıtlanmaz.

### Borsa takvimi resmî kaynaktan, kendiliğinden

- **Tatiller ve yarım günler** Borsa İstanbul'un resmî tablosundan saatte bir okunur; sonradan eklenen ya da değişen bir gün siteye kendiliğinden geçer. 2027 tablosu şimdiden yüklü.
- **Ana kayıt ve doğrulama:** her yılın çalışma günleri ve tatilleri tek kayıtta durur (`GET /market/calendar`). Resmî kaynakta değişen bir gün, NVIDIA Nemotron aynı metni kendi başına okuyup aynı sonuca varınca kayda geçer. Farklı okursa kayıt değişmez, uyarı gelir.
- **Devre kesici, ani kapanış, durdurma:** Borsa İstanbul'un KAP duyurusundan 1–2 dakika içinde sitede görünür; yeniden başlama saati ve resmî duyurunun bağlantısıyla.
- **Site:** üst şerit "Resmî tatil", "İşlemler durdu · devam 16:24", "Piyasa Açık · 12:30'a kadar" gibi gerçek durumu yazar. Özel günlerde ve bir gün öncesinde kısa bir bilgi satırı çıkar. Hisse sayfası tatil günü artık "açık" göstermiyor.
- **Arka plan işleri, alarmlar ve asistan** aynı takvimi kullanır; yarım günlerde kapanış 12:40'ta kesinleşir.
- **Kontrol testi:** bekçi, resmî kaynakları uygulamadan bağımsız okuyup canlı siteyle karşılaştırır. Ayrıca takvim ile hisselerde gerçekten işlem geçip geçmediği karşılaştırılır. Fark varsa uyarı gelir. Ayrıntı: `docs/borsa-takvimi.md`.

### Gereksiz ince çizgiler kalktı

- Çizgi artık yalnızca iki öğenin arasında durur. Kart ve sayfa başlıklarının altındaki, listelerin sonundaki ve renkli gün bantlarının yanındaki çizgiler sitede ve iPhone uygulamasında kaldırıldı; satır araları duruyor.
- Yüksekliği sabitlenmiş kartlarda, yan panellerde ve pencerelerde başlığın altındaki çizgi yalnızca içerik başlığın altından kayarken görünür.
- Uyarı bantları, medyan ve seçili hisse satırları gibi renkli satırların yanında ayrıca çizgi yok.
- Kural `dashboard/AGENTS.md`'de yazılı; sitede ve iPhone uygulamasında bozulursa testler hata verir.
- Endeks grafiğinin altındaki rakamlar, ekonomik takvimin arama ve gün şeridi, KAP bildiriminin şirket bilgisi ayrı kutular gibi bölünmüyor.

### Süre standardı: her işin kaç milisaniye süreceği tek yerde

- **Yavaş kaynak bekletmiyor:** kayıtlı veri varken yeni yanıt en çok 1 saniye beklenir; gelmezse kayıtlı veri tarihiyle gösterilir, yenisi arkada alınıp ekrana kendiliğinden gelir. Önceden ziyaretçi 20 saniyeye kadar bekliyordu (temettü, analist önerisi, canlı oranlar, bilanço, makro, tarama).
- **Fiyat kartı** halka açıklık bilgisini en çok 2 saniye bekler, sonra son bilinen oranla gösterilir.
- **Göz kırpma yok:** yükleniyor işaretleri 200 ms'den önce görünmez; yenile düğmesinin işareti en az yarım saniye kalır.
- **Uzun beklemede açıklama:** 4 saniyede ne beklendiği, 10 saniyede kaynağın yavaş olduğu yazılır. Asistan geçen saniyeyi gösterir.
- **Yazma, mesaj ve kopyalama süreleri** sitede ve iPhone'da eşitlendi; geri al düğmeleri 10 saniye kalır. Zaman aşımına uğrayan istek sessizce iki kez daha denenmez.
- Tablo, kaynaklar ve gerekçe: `docs/sure-standardi.md`. Ölçüm: `scripts/latency_report.py`.

### Klavye odağı: her yerde aynı ve tam çerçeve

- **Tek çerçeve:** bütün sitede aynı renk, 2 piksel kalınlık ve aynı mesafe. Önceden dört ayrı mesafe, yer yer tarayıcının kendi çerçevesi (onay kutusu, makro grafikleri, "İçeriğe geç") vardı. Çerçeve artık solarak değil, hemen kendi renginde gelir.
- **Kesilmiyor:** tablolarda yapışkan sütun ve başlık, fiyat grafiğinde grafiğin kendisi, sekmelerde alt çizgi, dağılım çubuklarında yuvarlak kenar çerçeveyi örtüyordu. Ekranın altında ya da kaydırılan bir tablonun kenarında yarım kalan öğe bütünüyle görünür yere gelir; geriye doğru gezerken üst menü odaktaki öğeyi örtmez.
- **Takılı kalmıyor:** fareyle bir yere tıkladıktan sonra ok, Page Down ya da End ile sayfayı kaydırınca tıklanan yerde çerçeve belirmiyor. Fareyle tıklanan makro grafiğinde de çerçeve kalmıyor.
- **Alanlar ve menüler:** klavyeyle gelinen arama kutusu, liste ve metin alanı da aynı çerçeveyi alır; fareyle tıklanınca eskisi gibi yalnızca kenarlığı renklenir. Açılır menülerde seçili satır yalnızca gri zeminle değil çerçeveyle de gösterilir.
- **Filtre paneli:** Tab ile panelin sonundan çıkınca panel kapanır, odak panelin altında kalmaz. Yedekleme penceresindeki görünmeyen odak durağı kaldırıldı.
- Kaydırılan seçenek gruplarında ve makro bölüm menüsünde ilk öğenin sol kenarı artık soluk görünmüyor.
- **Onay kutusu:** ortak `Checkbox` (`ui/input.tsx`). Tarayıcılar onay kutusunda köşe yuvarlamayı yok saydığı için çerçeveyi kutunun sarmalı taşır.
- **Koruma:** `e2e/focus.spec.ts` sayfaları Tab ile gezip her durakta çerçeveyi ölçer; `design-usage.test.ts` elle yazılmış ikinci bir çerçeveyi yakalar.

### Ortak tasarım: tek buton, tek alan, tek pencere, tek hareket

- **Butonlar:** grafik, haber, hisse ve kart düzenleme ekranlarında elle yazılmış son butonlar da ortak `Button` bileşenine geçti; geçiş bekleyen dosya kalmadı.
- **Alanlar:** arama kutuları, seçim listeleri ve metin alanları tek bileşenden gelir (`ui/input.tsx`). Odak her yerde kenarlıkla gösterilir. Kart ayarları ve sayfa adı alanları iPhone'da sayfayı yakınlaştırmıyor.
- **Kartlar:** hisse, makro, ana sayfa, tarama ve not kartlarının başlık satırı aynı ölçüde (`ui/card.tsx`). Hata ve boş durum görünümü de tek.
- **Hareket:** makro açıklamaları, hisse seçici, sayfa menüsü ve çizim silme onayı diğer menüler gibi açılır. Yasal uyarı, yedekleme ve alarm pencereleri birden belirmek yerine yumuşak açılıp kapanır. Renk geçişleri tek süreyi kullanır; "hareketi azalt" ayarında kayma ve dönme olmaz.
- **Satır vurgusu ve odak halkası:** sekiz ayrı ton ve dört ayrı halka yerine birer tane.
- **Koruma:** `design-usage.test.ts` bu parçaların ikinci bir kopyası yazılırsa hata verir; `e2e/motion.spec.ts` açılış ve kapanış hareketini tarayıcıda ölçer. Görsel karşılaştırma masaüstünü sessizce atlıyordu, düzeltildi.

### Zor koşullar: eksik veri, baskı, tablet

- Sunucudan adı ya da kodu eksik bir satır gelirse yalnızca o satır atlanır; sayfa hata vermez.
- Sayfalar yazdırılabilir ve PDF olarak kaydedilebilir: menüler çıkmaz, kartlar ve satırlar ortadan bölünmez, koyu tema açık basılır.
- Tarayıcı veri saklamaya izin vermiyorsa favori, çizim ve maliyet değişiklikleri sayfa açık kaldıkça geçerlidir ve bu bir kez söylenir.
- Hafta içine denk gelen tatilde hisse sayfası ve grafik "Seans kapalı" yazar.
- Uzun makro grafikleri telefonu dondurmaz.
- Alarm formunda "Vazgeç"e basınca klavye odağı listeye döner.
- **iPhone ve iPad:** geniş ekranda içerik okunur genişlikte ortalanır; piyasa saatinde indirme anı değil fiyatın kendi saati yazar.

### Site metinleri kısaltıldı

- Atlas'taki 18 kavramda aynı bilgiyi ikinci kez veren maddeler ve cümleler çıkarıldı (tr/en/fr). Başlıklar, sayfa açıklamaları, sorular, adresler, formüller ve kaynaklar değişmedi.
- Kavram Rehberi, Atlas'taki uzun metni tekrarlamıyor: kısa tanımı ve formülü gösterip ayrıntı için Atlas sayfasına bağlanıyor. Seans kartı artık seans saatlerini de yazıyor.
- Hata, çevrimdışı, alarm, widget, tarama ve hisse kartı dipnotlarındaki tekrarlar kısaltıldı.
- **Yanlış bilgi düzeltildi:** Atlas, analiz karnesini beş başlıklı ve teknik trendi puanlayan bir özet gibi anlatıyordu. Karne dört başlıklıdır, teknik sinyaller girmez, büyüme enflasyon düşüldükten sonra puanlanır.

### Sunucu tarafı bölüm bölüm incelendi

**Rakamlar**

- Sektör tablosu, tarama ve benzer şirketlerdeki temettü verimi artık hisse sayfasıyla aynı hesabı kullanıyor: son 365 günde ödenen brüt temettü ÷ fiyat. Bir yıldan eski ödemeler sayılmıyor (ör. THYAO, DOHOL).
- Hisse sayfasındaki temettü verimi ve "Temettü dahil" çizgisi, son ödemeden sonra yapılan bedelsizi de hesaba katıyor.
- Mali yılı takvim yılından farklı 13 şirkette (Beşiktaş, Fenerbahçe, Galatasaray, Trabzonspor, Mavi…) enflasyon düzeltmesi raporun gerçek aylarına göre yapılıyor; son 12 ay tutarları düzeldi.
- Bölünme veya bedelsiz günü grafikler ve göstergeler gün içinde sahte bir düşüş göstermiyor.
- İş Yatırım temettü listesini boş gönderdiğinde "temettü yok" yazmak yerine kayıtlı ödemeler gösteriliyor.
- Dolar kurunun günlük değişimi, önceki günün bülteni okunamadıysa daha eski bir bültene göre hesaplanmıyor; boş kalıyor.

**Asistan**

- BIST 100 dışındaki bir şirketin KAP bildirimleri sorulunca "bildirim yok" denmiyor, şirketin KAP listesi canlı okunuyor. Tanınmayan hisse kodu ayrıca belirtiliyor.
- Alınamayan takvim, KAP listesi ya da eski veri artık "olay yok" gibi sunulmuyor.
- "THYAO alınabilir mi?", "500 TL olur mu?" gibi gündelik tavsiye soruları üç dilde de reddediliyor; "10 lot kaç TL eder?" yanıtlanıyor.
- Uzunluk sınırına takılan yanıt yarım bir rakamla bitmiyor.

**KAP, haber ve alarmlar**

- KAP bir bildirimin form adını ya da saatini değiştirirse bildirim ikinci kez kaydedilip yeniden bildirilmiyor.
- Okunamayan tek bir bildirim, eki ya da modelin yanıtlamadığı bir belge sıradakileri bekletmiyor. Aşırı büyük PDF sayfaları atlanıyor.
- Çalan bir KAP alarmı, sonraki bildirimlerin kaçmasına yol açmıyor.
- Kapanış fiyatları alınamazsa o akşam yeniden deneniyor; kapanışa bağlı alarmlar kaçmıyor.

**Güvenlik ve dayanıklılık**

- Bildirim aboneliği adresiyle sunucunun başka bir adrese istek göndermesi engellendi.
- Aynı alarm ya da not iki yerden aynı anda düzenlenirse biri sessizce kaybolmuyor; ikincisi uyarı alıyor. 0 TL'ye yuvarlanan alarm eşiği kabul edilmiyor.
- Süresi dolan kayıtlar bellekte birikmiyor. Veri kalitesi kontrolleri, tek bir sayfa ziyareti yüzünden "her şey güncel" demiyor.
- Kurulum betiği, veri kaynakları kapalıyken yeniden çalıştırılırsa kayıtlı şirketleri bozmuyor.

### Fiyat grafiği baştan sona denetlendi

- **Rakamlar:** karşılaştırılan hisse ya da endeks, işlem günleri farklı olsa da doğru güne oturur; önceden çubukları kaydırabiliyordu. İmleç etiketi ortalama çizgilerine değil fiyata yapışır. "Endeksin önünde / gerisinde" uzun dönemde puan yerine kat ya da oran gösterir.
- **Görünüm korunur:** yeni veri ya da tema değişimi imleci, yakınlaştırmayı, elle ayarlanan fiyat ölçeğini ve sürüklenen bölme yüksekliğini sıfırlamaz. Grafik açılır açılmaz bir tuşa basılırsa seçili dönem kaymaz.
- **Telefon:** dokununca o günün değeri okunur ve ekranda kalır. Tam ekranda kısa araç çubuğu kullanılır. Yatay tutulduğunda fiyat alanı sıkışıp ters dönüyordu; düzeltildi, sığmayan göstergeler belirtilir.
- **Okunurluk:** analist hedefi uzun dönemlerde ekseni 2036'ya kadar uzatmaz; olay işaretleri birbirine değmez, aynı gün yinelenen KAP bildirimi tek satırda "×4" diye sayılır. Çok büyüyen hisselerde "Logaritmik göster" önerilir. İndirilen görselde uzun adlar taşmaz.
- **İşlevler tek tek denendi:**
  - Ok tuşlarıyla görünen aralığın dışına yürürken günler atlanmaz; açılışta basılan tuş imleci doğru güne koyar.
  - "Maliyetim" alanına yazılan "1.250" artık 1,25 değil 1.250 TL'dir; dört ondalığa kadar olduğu gibi kalır. TL dışındaki görünümde çizginin nerede çizildiği yazar.
  - Çizimler gizliyken bir araç seçilirse çizimler geri gelir; önceden yapılan çizim ekrana düşmüyordu. Tam ekranda seçilen araç karta taşınıp ilk sürüklemede istenmeden çizmez.
  - Tam ekranda Esc önce elindeki aracı ya da açık menüyü bırakır, sonra çıkar. Tab tuşu grafiğin arkasındaki sayfaya kaçmaz.
  - Telefonda çizim araçlarının ve seçili çizimin düğmeleri (geri al, sil) ekranın dışında kalmaz.
  - Karşılaştırılan hissenin verisi gelmezse adı ve "Yeniden dene" görünür. Dönem yüklenemezse kart küçülüp sayfayı zıplatmaz. Bağlantı yoksa "Güncelleniyor" yerine "Çevrimdışı" yazar.
  - "Olaylar" kapatılınca beklenen temettü ve bilanço işaretleri de kalkar. Yarınki temettü "0 gün" değil "yarın" diye yazılır.
  - Bir menüde seçim yapıp Esc ile kapatınca klavye odağı menünün düğmesine döner; önceden sayfanın başına düşüyordu.
  - Aynı göstergeden ikincisi aynı uzunlukla eklenmez. Kısayol listesine ışın (Alt+J) eklendi.
  - Dönem değişince üstteki satırda bir an eski dönemin konumundan okunan yanlış fiyat görünmez.
  - Klavyeyle seçilen günün fiyat etiketi, ölçek sonradan değişse de o günün fiyatında kalır.
- **Testler:** 17 göstergenin hepsi bağımsız hesapla karşılaştırılır; grafik için masaüstü ve dokunmatik tarayıcı testleri eklendi (`e2e/chart.spec.ts`, `e2e/chart-tools.spec.ts`, `e2e/chart-touch.spec.ts`).

### Alarmlar: kaçan ve yanlış çalan alarmlar, sitede görünen sonuç

- **Kaçan alarmlar:** akşam kurulan alarm, ertesi gün piyasa eşiğin ötesinde açılırsa da çalar. Kapanış fiyatı da denetlenir. İki fiyat arasında eşiğe değip dönen hisse de yakalanır; bildirimde gün içinde görülen fiyat yazar.
- **Bölünme ve sermaye artırımı:** alarmın eşiği yeni fiyata göre güncellenir ve bildirilir; yanlış alarm çalmaz.
- **Alarm kurarken:** fiyat eşiği zaten geçmişse form uyarır, yönü tek dokunuşla değiştirir. "+%3", "+%5" gibi hazır eşikler ve eşiğe kalan uzaklık görünür. Bildirimler kapalıysa kayıttan sonra açma adımı gelir.
- **Çalan alarm sitede de görünür:** üstteki zil yeni alarmları sayar, listede "Yeni" işareti çıkar. Bildirim gönderilemediyse açık sayfada ileti belirir. `VAPID_*` anahtarları olmayan kurulumda da alarmlar denetlenir ve sitede listelenir.
- **Alarm listesi:** durum, son fiyat ve eşiğe uzaklık yazar. Bir kez çalıp biten alarm "Yeniden kur" ile tekrar kurulur.
- **Bildirim aboneliği** tarayıcı ya da anahtar değişince kendiliğinden yenilenir. Aynı KAP bildirimi için iki bildirim gelmez.

### Sitenin geri kalanı: kaybolan işler, sessiz hatalar ve telefonda kullanım

Yeni sayfa eklenmedi; düzenleme ekranındaki özen bütün sayfalara taşındı.

- **Silinen geri gelir:** alarm, taramadaki yıldız, yerel yedek, gönderilemeyen değişiklik ve asistandaki "Yeni sohbet" artık geri alınabilir. Alarm silerken çıkan tarayıcı onayı kalktı.
- **Alarmlar:** her alarm tek dokunuşla durdurulup açılır; "Düzenle" formu ekrana getirir; aynı alarm ikinci kez kurulmaz; kaydedilen alarm, sunucuya gönderilirken listeden bir an kaybolmaz; bilinmeyen hisse kodu reddedilir; formda şirket adı ve son fiyat görünür. "1.250" yazınca 1,25 TL değil 1.250 TL anlaşılır.
- **Favori listeleri** yeniden adlandırılır; hisse eklenemediğinde nedeni yazar.
- **Hisse Tarama, KAP, endeks ve sektör:** bütün filtreler tek düğmeyle temizlenir; bir hisseye girip dönünce arama ve sıralama yerinde durur; Türkçe yazılan "1.000" bin olarak okunur; sektör listesi telefonda da sıralanır.
- **Makro Ekonomi:** Merkez Bankası'nın son toplantısı için, karar tabloya girmeden "faiz sabit" yazılmaz. Telefonda bir kura dokununca grafiği ekrana gelir. Ekonomik takvimde seçilen olay artık filtreye takılıp kaybolmaz; başka tarih yüklenirken "olay yok" denmez; "Bugüne git" bugün olay yoksa en yakın güne gider. Sitedeki aramadan "Gram altın" doğru grafiği açar.
- **Hatalar kendini söyler:** bağlantı yoksa, sunucu yavaşsa ya da yenileme başarısızsa nedeni sayfanın dilinde yazar; eski veri gösteriliyorsa belirtilir. Tek bir veri kaynağının arızası bütün siteyi "Çevrimdışı" göstermez.
- **Yedek penceresi:** iletiler pencerenin içinde çıkar; önceden arkasında kaldığı için "geri al" düğmesine basılamıyordu.
- **Asistan:** yanıt kaynaklarıyla kopyalanır, yazılmakta olan metin silinmez, pencere yeniden açılınca sohbetin sonu görünür.
- Piyasanın açık ya da kapalı olduğu telefonda da görünür.

### Paylaşım, gizlilik sayfası ve hata kaydı

- **Paylaş düğmesi:** hisse sayfasında; telefonda sistemin paylaşım penceresini açar, bilgisayarda bağlantıyı kopyalar.
- Hisse sayfasındaki ana fiyat yenilenince arkasında kısa süreli, soluk bir yükseliş ya da düşüş rengi belirir; hareket azaltma açıksa gösterilmez.
- **Gizlilik sayfası** (`/gizlilik`, TR/EN/FR): tarayıcıda, sunucuda ve iOS uygulamasında nelerin tutulduğu, asistana yazılanların nereye gittiği, IP kayıtları, yedekler ve verilerin nasıl silineceği. Bağlantısı alt bilgide.
- **Arama motorları ve bağlantı önizlemeleri:** `robots.txt` eklendi; site haritası her hisse için bir sayfa içeriyor. Sayfaların kendi başlığı, açıklaması, asıl adresi ve paylaşım görseli var; hisse görselinde kod ve şirket adı yazar, fiyat yazmaz. "Sayfalarım" arama sonuçlarına kapatıldı.
- **Sekme başlığı:** sayfa açıldıktan sonra kısalmıyor; şirket adı kalıyor ve dil değişince başlık da çevriliyor. Gizlilik sayfasının başlığı "Sayfa bulunamadı" görünmüyor.
- **Tarayıcı hata kaydı:** ziyaretçinin tarayıcısında oluşan hatalar sunucuya bildirilir, aynı hata tek satırda sayılır. Kayda IP adresi, cihaz anahtarı ve tam sayfa adresi yazılmaz; mesajdaki adres, e-posta ve uzun sayılar çıkarılır. Günde en çok 200 yeni hata kaydedilir, 30 gün görülmeyen hata silinir (göç `033`). Liste: `scripts/client_error_report.py`.
- **Birden çok API kopyası** (isteğe bağlı, `REDIS_URL`): hız sınırları, asistan kotası, KAP istek sırası ve hazır yanıtlar kopyalar ve worker arasında ortak olur. Redis durursa site kendi belleğiyle çalışmayı sürdürür. Adımlar: [docs/olcekleme.md](docs/olcekleme.md).
- **Worker** başlarken veritabanında kilit alır; yanlışlıkla açılan ikinci worker aynı işi tekrarlamaz, ilki kapanınca devralır.
- **iOS uygulaması:** simge ve açılış ekranı eklendi; Ayarlar'a "Gizlilik" satırı kondu. Gizlilik bildirimi notları, alarmları, cihaz anahtarını, arama metnini ve sunucu kayıtlarını beyan ediyor. Kullanılmayan `expo-notifications` paketi kaldırıldı. `mobile/eas.json` derleme profillerini, [docs/ios-yayin.md](docs/ios-yayin.md) App Store adımlarını ve kalan eksikleri içerir; yayın kontrolü bu dosyaları da denetler.

### Tek yazı ölçeği, ortak düğmeler ve görsel testler

- **Yazı boyutları:** 22 farklı boyut yerine 8 basamaklı tek ölçek; en küçük yazı 11 piksel. Ölçek dışı boyut eklenirse `check:content` hata verir (`dashboard/scripts/type-scale.mjs`, `--write` düzeltir).
- **Düğmeler** ortak bileşene geçti (`components/ui/button.tsx`): aynı boyut, aynı odak çerçevesi, dokunmatik ekranda en az 44 piksellik alan. Silme düğmeleri kırmızı. Bilerek ayrı bırakılanlar ve başka dallarda düzenlendiği için bekleyen 20 dosya `button-usage.test.ts` içinde listelenir.
- Tema ve dönem seçiminde klavye odağı görünmüyordu; düzeltildi. Atlas, endeks ve sektör aramalarındaki çift temizleme işareti teke indi.
- **Fiyat grafiği:** birbirine çok yakın günlerin KAP, temettü ve bilanço işaretleri üst üste binmiyor; sığmayanlar "+3" gibi tek işarette toplanıyor.
- **Görsel karşılaştırma testi:** 19 sayfa, masaüstü ve telefon, açık ve koyu temada iki sürüm arasında karşılaştırılır (`npm run test:visual:base`, `npm run test:visual`). Pull request'lerde fark uyarı ve rapor olarak görünür, birleştirmeyi engellemez.
- Arama metni ve takip listesindeki kodlar, bir istek başarısız olduğunda da sunucu kaydına yazılmaz.
### Bütün ürün baştan sona incelendi

**Oranlar**

- Finansal tablolarını euro veya dolar cinsinden yayımlayan şirketlerde kur farkı yüzünden yanlış çıkan F/K, PD/DD, F/S ve FD/FAVÖK artık gösterilmiyor.
- Küçük bir sermaye artırımından sonra oranlar kartı güncel sermayeyi kullanıyor; F/K ve PD/DD sayfanın üstündeki değerlerle aynı çıkıyor.
- Son 12 ayın FAVÖK'ü hesaplanamayan şirketlerde asistanın karnesi de web'deki gibi son mali yılın FAVÖK'ünü kullanıyor.
- KAP'a kısa süre ulaşılamadığında şirket kartındaki sektör, pazar ve internet sitesi bilgileri artık kaybolmuyor.
- Son 12 ay yerine son mali yıldan hesaplanan oranlar (FD/FAVÖK gibi) web'de ve iPhone'da artık o yılın etiketini taşıyor.

**Fiyat geçmişi ve arşiv**

- Bölünme veya bedelsiz sonrası fiyat geçmişi indirilemezse ertesi gün yeniden denenir; grafikte sahte düşüş kalmaz.
- Bölünme sonrası yenilemede eski yılların fiyatları da yeni fiyata göre düzeltilir; uzun dönem grafikte sahte düşüş görünmez.
- Günlük arşivde alınamayan veri aynı akşam birkaç kez yeniden denenir; yine alınamazsa o gün eksik olarak işaretlenir ve dışa aktarımda önceki günün değerleri yazılmaz.
- Veri kalitesi listesinde duruma göre süzünce artık yalnızca güncel sonuçlar gelir; düzelmiş eski hatalar görünmez.
- Ekonomik takvimde yapılan serbest aramalar artık veritabanında saklanmaz; diğer özel sorguların kayıtlı kopya sayısı da sınırlıdır.
- Günlük arşiv işi artık veri kalitesi listesinde ve sunucu bekçisinde de izleniyor.

**Alarmlar ve bildirimler**

- Fiyat alarmı bildirimlerinde günlük değişim artık doğru yazılıyor: -%1,90 veya +%2,50.
- Bedelsiz, bölünme gibi nedenlerle hisse fiyatı yeniden belirlendiğinde fiyat alarmının eşiği aynı oranda güncelleniyor ve size bildiriliyor.
- Piyasa kapalıyken kurulan fiyat alarmı, hisse eşiğin ötesinde açılırsa artık bildirim gönderiyor.
- Fiyat ve günlük değişim alarmları artık kapanış fiyatına göre de kontrol ediliyor.
- Bir hissenin borsa kodu değiştiğinde alarmlarınız ve notlarınız yeni kodla çalışmaya devam ediyor.
- Borsadan çıkan bir hissedeki notunuzu düzenleyebilir veya silebilir, alarmınızı kapatabilirsiniz.
- Bildirim e-postaları düzgün Türkçe yazılıyor ve yayın zamanını Türkiye saatiyle gösteriyor.
- Önemi sonradan Yüksek'e çıkarılan KAP bildirimleri artık e-posta kurallarına da ulaşıyor.

**KAP ve haberler**

- BIST 100 dışındaki bir hisse için kurulan KAP alarmı artık çalışıyor; alarmdan önce yayımlanmış bildirimler için toplu bildirim gelmiyor.
- Haber akışında farklı şirketlerin benzer başlıklı haberleri ve farklı hedef fiyat haberleri artık tek haber gibi birleştirilmiyor.
- Asistanın KAP metin araması “ortaklık” ile “ortaklığımız”, “değişikliği” ile “değişiklik” gibi biçimleri de buluyor.
- Yeni KAP bildirimlerinde “45 milyon USD bedelli sözleşme” sermaye artırımı, “%52 artış” pay alım satımı, ana sözleşme değişikliği de yeni iş sayılmıyor.
- Teknoloji, hisse ya da para transferi haberleri ile Beşiktaş ilçesindeki şirket haberleri artık spor haberi sanılıp elenmiyor.
- Alarko Carrier ve Alarko GYO haberleri Alarko Holding'in, Garanti BBVA Yatırım ve Yapı Kredi Yatırım raporları da bankaların haberi olarak kaydedilmiyor.
- Yeni alınan KAP metinlerinde soru işareti içeren bağlantılar bozulmuyor.
- KAP sayfasındaki arama kutusu en fazla 100 karakter alıyor; uzun bir başlık yapıştırınca arama artık hata vermiyor.
- Google haber isteklerini sınırladığında atlanan şirketler bir sonraki turda önce taranıyor.
- Yoğun saatlerde yeni gelen KAP bildiriminin metni sıradaki eski bildirimlerden önce alınıyor.
- Son haberler listesi yoğun haftalarda da seçilen sürenin çok daha fazlasını kapsıyor.

**Asistan**

- Asistan, aranan konuda KAP bildirimi ya da temettü kaydı bulamadığında artık bunu açıkça söylüyor ve baktığı sayfayı kaynak gösteriyor.
- Küçük şirketlerin kâr, zarar ve borç tutarları asistanda artık 0,00 milyar TL yerine milyon TL olarak yazılıyor.
- Asistan, seçilen tarih aralığındaki toplam KAP bildirimi sayısını doğru veriyor ve ekonomik takvim listesi eksikse bunu belirtiyor.
- TCMB, TÜFE ya da BIST geçen genel sorular artık yatırım tavsiyesi sayılıp reddedilmiyor.
- "Hangi hisse yükselir?", "THYAO almak mantıklı mı?" gibi al-sat ve fiyat tahmini soruları artık her üç dilde de doğrudan reddediliyor.
- Asistan bankaların net faiz gelirini ve holdinglerin toplam hasılatını da gösterebiliyor.
- Asistan bir hissenin sektörünü, oranlarının sektör medyanına göre yerini, 1 yıllık getirisini ve temettü verimini yanıtlayabiliyor.
- Asistan, KAP önem düzeyinin bildirimin tamamı ve okunabilen PDF ekleri okunarak belirlendiğini doğru anlatıyor.
- Günlük soru sınırına ulaşıldığında asistan bekleme süresini saniye yerine saat olarak gösteriyor.

**Grafik, takvim ve tarihler**

- Kavram Atlası'ndaki şirket analiz karnesi, büyüme oranları ve teknik özet sayfaları artık karnenin gerçek kurallarını anlatıyor: dört başlık, enflasyon düşüldükten sonra puanlanan büyüme, teknik sinyal yok.
- "Dün" ve "yarın" gibi ifadeler artık İstanbul takvim gününe göre yazılıyor; aylar ve yıllar da "geçen yıl" yerine "11 ay önce" gibi sayıyla gösteriliyor.
- Ekonomik takvimde 124 güne kadar olan özel tarih aralıklarının son günleri artık eksik kalmıyor.
- 5 yıllık ve Tümü grafiklerindeki "Temettü dahil" çizgisi, temettüyü bir sonraki hafta veya ayda değil, hak kullanım tarihinin bulunduğu hafta veya ayda ekliyor.
- Ekonomik takvimin CSV dosyasında eksi yüzdelerin başına artık fazladan kesme işareti konmuyor.
- Grafik altın gramı, dolar veya euro ile gösterilirken çok küçük ATR değerlerinin ekseni artık değerlere uygun aralıklarla bölünüyor.
- Bedelsiz sermaye artırımından sonra temettü verimi ve "Temettü dahil" çizgisi güncel pay sayısına göre hesaplanıyor.

**Not, alarm, arama ve düzen**

- Bağlantı takıldığında kaydedilen not ya da alarm artık hemen sıraya alınıyor ve sekme kapansa da kaybolmuyor.
- Bir notu arka arkaya iki kez kaydetmek artık kendi değişikliğinizle çakışma uyarısı vermiyor.
- Sunucunun kabul etmediği bir alarmı düzenlemek ya da silmek artık işe yarıyor; değişiklik sırada takılı kalmıyor.
- Alarm fiyatına 1.250 veya 1,234.50 gibi binlik ayırıcıyla yazılan sayılar artık doğru okunuyor.
- Alarmda Düzenle'ye basınca form ekrana geliyor, kaydedince ya da vazgeçince listeye dönülüyor.
- Takip listesi dolduğunda veya liste sayısı sınırına gelindiğinde artık bunu söyleyen bir mesaj çıkıyor.
- Düzeni hiç değiştirilmemiş sayfalarda kaldırılan ilk kart da artık mesajdaki Geri al ile geri geliyor.
- Aramada hisse listesi yüklenmeden Enter'a basınca artık başka bir sayfa değil, yazdığınız hisse açılıyor.
- Tarayıcının depolama alanı dolu olsa da grafik türü ve gösterge seçimleri sayfa açık kaldıkça çalışıyor.
- Bildirime tıklamak artık açık sekmedeki sayfayı değiştirmiyor; yazmakta olduğunuz not silinmiyor.
- Geçersiz karakter ya da tarih içeren istekler artık sunucu hatası yerine açık bir hata yanıtı alıyor.
- Aynı anda çok sayıda KAP bildirimi açıldığında sitenin geri kalanı artık beklemiyor.

**Metinler ve diller**

- Widget galerisindeki fiyat özeti, analist görüşleri, finansal oranlar ve şirket profili açıklamaları artık kartlarda gerçekten bulunan bilgileri anlatıyor.
- KAP rehberi önem seviyesinin bildirimin içeriğine göre verildiğini, süren bir programın günlük geri alımlarının Orta sayıldığını açıklıyor.
- Aramadaki hazır AL taraması artık önerinin İş Yatırım'a ait olduğunu adında belirtiyor.
- Sayfa düzeni yardımı doğru düğme adını, «Düzenle»yi gösteriyor.
- İngilizce ve Fransızca kullanımda finansal tabloların satırları ve altındaki notlar, hata mesajları, alt sektörler ile endeks adları artık Türkçe kalmıyor; hata mesajlarında sunucu adresi görünmüyor.
- Fransızca sayfalarda TCMB için her yerde BCRT kısaltması kullanılıyor.
- Kavram Atlası F/K ve F/S için doğru kartı, şirket profilini gösteriyor.

**iPhone**

- Analist kartında her hedef fiyatın potansiyeli o hedefe ve son fiyata göre hesaplanır; İş Yatırım hedefi ayrı gösterilir.
- Finansal oranlar, karne ve teknik veriler yüklenirken ya da alınamadığında artık "veri yok" yazmaz; hata ve yeniden deneme düğmesi görünür.
- Eksik gelen bir yanıt, telefonda kayıtlı eksiksiz hisse verisinin yerine geçmez.
- Takvim sekmesinde "Daha fazla göster" ile 50'den eski KAP bildirimlerine de ulaşılır.
- Takip listesi 40 hisseye ulaştığında yeni hisse eklenemediği açıkça bildirilir.
- Sıfır veya negatif F/K ve PD/DD değerleri artık çarpan gibi gösterilmez, yerine "—" yazar.
- Analiz sekmesinde RSI ve MACD grafikleri çizilir; RSI grafiği kapatılsa da özetteki RSI değeri görünür.
- Arama endeksleri de bulur; klavyedeki ara tuşu listede olmayan bir kelime için hisse sayfası açmaz.
- Ana sayfa bölümleri VoiceOver ile gösterilip gizlenebilir ve sıralanabilir.
- Koyu temada mavi düğmelerin üzerindeki yazılar daha okunaklıdır.
- Büyük harfli başlıklarda "İ" harfi doğru yazılır.
- Bedelsiz sermaye artırımından sonra temettü verimi güncel pay sayısına göre hesaplanır.
- Haber listesi seçilen aralığın tamamını göstermediğinde bu, listenin altında belirtilir.

**Güvenlik ve kurulum**

- Arama sağlayıcısı yanıt vermediğinde hisse araması artık kayıtlı şirket listesinden sonuç gösteriyor; boş sonuç bir saat boyunca saklanmıyor.
- Filtreli tarama isteklerine ayrı bir sınır kondu; tek bir ziyaretçi çok sayıda istekle sunucunun belleğini dolduramıyor.
- Tarama isteğinde tanınmayan alanlar artık reddediliyor; bir ziyaretçinin yazdığı metin herkese giden varsayılan listeye karışmıyor.
- Kurulum betiği tek işlemcili sunucularda da çalışacak şekilde düzeltildi.
- Sunucu güncellemesi artık Caddy ayarlarındaki değişiklikleri de uyguluyor ve betiğin yeni sürümüyle devam ediyor.
- Başka bir alan adına kurulan sitelerde site haritası ve arama motoru bağlantıları artık o alan adını gösteriyor.
- Örnek ayar dosyasına eksik 28 ayar eklendi; KAP metinlerini arka planda indiren işi yavaşlatma ve kapatma ayarları da bunların arasında.
- README ve veri platformu belgesindeki haber kapsamı, haber saklama süresi, iPhone grafiği ve veritabanı parolası bilgileri düzeltildi.

### Fiyat alarmı yeniden kurulunca bildirim gitmiyordu

- Günlük değişim alarmının koşulu değiştirilince alarm aynı gün yeni koşul için yeniden çalabilir.
- Bir kez çalan fiyat alarmı düzenlenip yeniden kaydedildiğinde ya da kapatılıp açıldığında ikinci çalışında bildirim oluşmuyordu. Düzeltildi; web'i ve iPhone uygulamasını birlikte etkiler.

### Sağlamlık

- Alarm kaydedilir kaydedilmez düzenlenince çıkan yersiz "Alarm değişmiş" uyarısı giderildi.
- PostgreSQL yeniden başlarken ya da bağlantı kotası dolduğunda, veri sağlayıcısı çalıştığı sürece sayfalar hata vermez.
- KAP'ın yanıt vermediği tek bir bildirim, daha eski bildirimlerin metninin alınmasını durdurmaz; açılamayan tek bir ek dosya bütün KAP isteklerini 7 dakika bekletmez.

### Yedek ve sunucu uyarıları

- **Gece yedeği `.env` yüzünden durabiliyordu.** Yedek ve geri yükleme betikleri `.env` dosyasını kabuk komutu gibi çalıştırıyordu; örnek dosyadaki `ASSISTANT_RATE_LIMIT=6/minute;60/day` satırı yedeği alınmadan durduruyordu. Dosya artık yalnızca metin olarak okunur. Eksik ya da bozuk çıkan yedek saklanmaz. Yeni yedek geri yüklenemiyorsa ya da öncekilerin yarısından küçükse eski yedekler silinmez.
- **Sunucu dışına şifreli kopya** (isteğe bağlı): yedek ve `.env`, age ile şifrelenip rclone ile gönderilir. Gizli anahtar sunucuda durmaz; şifreleme anahtarı yoksa hiçbir şey gönderilmez.
- **Geri yükleme denemesi** (isteğe bağlı, haftalık ya da her gece): yedek geçici bir veritabanına yüklenip denetlenir. `restore.sh` artık yedeği yeni bir veritabanına yükleyebilir ve dolu bir veritabanının üzerine yazmaz.
- **Bekçi:** `scripts/watchdog.py` 5 dakikada bir Docker'ı, veritabanını, API'yi, siteyi, arka plan servisini, zamanlanmış işleri, yedeği ve diski denetler; sorunu ntfy, Telegram, e-posta ya da webhook ile bildirir. Kurulum betiği cron satırını ekler; kanal tanımlanana kadar mesaj gönderilmez. Worker konteynerinin sağlık denetimi de açıldı.
- CI, gerçek PostgreSQL üzerinde yedek alıp geri yükler ve iki veritabanını karşılaştırır. Kılavuz: [docs/yedek-ve-uyarilar.md](docs/yedek-ve-uyarilar.md).

### iPhone uygulaması web'e yaklaştı

- **Yeni ekranlar:** veri asistanı (yanıt kaynaklarıyla gelir), Kavram Atlası, endeks ve sektör sayfaları, alarmlar, haberler. Hisse sayfasına mum grafiği ve işlem hacmi, hisse notu ve benzer şirketler eklendi.
- Notlar önce telefona yazılır, bağlantı gelince gönderilir. Alarmlar ve notlar telefona özeldir; internet sitesindekilerden ayrıdır. **Uygulama kapalıyken bildirim gelmez.**
- "Yükümlülük / Özkaynak" etiketi, F/K kaynağı ve medyan adları web ile aynı. Genel ve Analiz sekmeleri aynı F/K ve PD/DD değerini gösterir.

### Rakam tutarlılığı: tarama, sektör ve hisse sayfası aynı hesabı kullanıyor

- **Hisse Tarama'daki F/K, PD/DD ve piyasa değeri** TradingView'in kendi hesabıydı ve hisse sayfasından farklıydı (kayıtlı örnekte SISE 8,00 ve 10,75; KCHOL'de hiç yoktu). Artık ikisi de fiyat × ödenmiş sermayeyi son 12 ayın ana ortaklık kârına ve son bilançonun özkaynağına bölüyor. ROE, net marj ve FD/FAVÖK de oranlar kartının kaynağından gelir (FD/FAVÖK günde bir hesaplanır; gün içinde oranlar kartındakinden biraz farklı olabilir). Endeks ve sektör sayfaları, sektör medyanı, benzer şirketler ve asistanın sıralamaları aynı satırları kullanır.
- Kayıtlı finansal tablosu olmayan şirkette sağlayıcının değeri gösterilmeye devam eder. Bankalarda net marj ve FD/FAVÖK taramada da gösterilmez. 15 aydan eski kârla F/K hesaplanmaz.
- **"Borç / Özkaynak" etiketi "Yükümlülük / Özkaynak" oldu**, çünkü oran yalnızca finansal borcu değil bütün yükümlülükleri sayar. Eski adla arama ve asistana soru çalışır; adresler ve API alanları değişmedi.
- Asistanın ve Atlas'ın "F/K TradingView'den gelir" açıklaması düzeltildi. Kullanılmayan eski oran hesabı silindi.

### Tarayıcı testleri ve erişilebilirlik

- **Uçtan uca testler (Playwright):** üretim derlemesi kayıtlı veriyle açılır; 18 sayfanın masaüstü ve telefon görünümü, menü, arama, favori, not, alarm, tarama, KAP çekmecesi, asistan, sunucu hatası ve çevrimdışı akışları denenir. Sayfada yakalanmamış hata olursa test kalır. Komut: `npm run build && npm run test:e2e`; CI'da ayrı iş.
- **Erişilebilirlik denetimi (axe, WCAG 2.1 AA)** her sayfayı açık ve koyu temada tarar. Bulunan kusurlar giderildi: açık temada yeşil, kırmızı ve sarı yazılar koyulaştırıldı; ekonomik takvimde hafta sonu günleri okunur hale geldi; yatay kayan tablolar klavyeyle kaydırılabiliyor; pasif sayfa düğmeleri ekran okuyucuya bağlantı olarak tanıtılıyor.

### Veri platformu canlı hatta taşındı

- Kurlar, göstergeler, endeksler, fiyat geçmişi ve finansal tablolar önce depodan sunulur; kaynak yanıt vermezse son kayıt, tarihiyle birlikte gösterilir. `/data/status` ve `/data/quality` uçları ile alt bilgideki veri durumu eklendi. Ayrıntılar: [docs/data-platform.md](docs/data-platform.md).
- **Göç `032`** (yalnızca indeksler) tabloları kilitlemeden kurulur (`CREATE INDEX CONCURRENTLY`).
- KAP bildirimleri ve haberler varsayılan olarak silinmez.

### Hisse sayfası: dört sekmenin baştan sona denetimi

Genel Bakış, Temel, Teknik ve Kombine sekmeleri sanayi şirketi, banka, GYO, holding ve zarar eden şirketle; masaüstü ve telefonda gezildi. Bulunanlar düzeltildi:

- **Aynı şirket, tek rakam.** Sektör ve Benzer Şirketler tablolarında hissenin kendi satırı, sayfanın üstündekinden farklı piyasa değeri, F/K, PD/DD ve temettü verimi gösteriyordu (THYAO: 465,4 / 469,5 Mr). Satır artık sayfanın rakamlarını kullanır. Diğer şirketlerin satırları tarama verisinden gelmeye devam eder.
- **Zarar eden şirketin F/K'sı.** Üstte "—", tabloda "Zarar", karnede eski yıllık kârdan hesaplanmış bir F/K yazabiliyordu (EKGYO). Üçü de "Zarar" yazar.
- **"bugün" yalnızca bugünse.** Hafta sonu ve tatilde günlük değişimin yanında ve 1 günlük grafikte "son seans" yazar.
- **Grafik:** uzak analist hedefleri fiyatı grafiğin dörtte birine sıkıştırıyordu. Fiyat artık yüksekliğin en az yüzde 55'ini tutar; sığmayan hedef kenarda okla ve değeriyle yazılır. Telefonda ve yarım genişlikteki kartta hedefler grafikte çizilmez (Analist görüşleri kartında durur). Tam ekranda fare grafiğin üstündeyken Esc ilk basışta çıkar.
- **Kombine:** fiyat grafiği ve temettü geçmişi eklendi; sütunlar birbirine yakın yerde biter.
- **Finansal rapor takvimi** hangi raporun beklendiğini yazar ("2026 yıllık rapor"). `GET /fundamentals/{ticker}/earnings-dates` satırlarına `Period` ve `Fiscal Year` eklendi.
- **Haberler:** son 7 gün boşsa kart kendiliğinden 30 güne açılır.
- **Benzer şirketler:** seçilme nedeni tablonun altında kendi satırında; ortak verisi yetersiz şirkete 0 yerine "—" yazılır.
- **Finansal oranlar** geniş kartta iki sütun.
- **Telefon:** tablolar daralıp ekrana sığar, sığmayanın sağ kenarı soluklaşır; kart başlığındaki seçimler başlığın hizasından başlar.
- **Okunurluk:** kartlardaki 9–10 px yazılar 11 px. Oy çubukları aynı hizada biter. Ortaklık yapısında "Merrıll Lynch Internatıonal" gibi bozuk ve yarım kesilmiş adlar düzeltildi, uzun adlar telefonda kesilmeden alt satıra geçer.

### Arayüz sadeleştirme: tekrarlar, süs öğeleri ve teknik dil

Yeni özellik eklenmedi; var olan ekranlar gezilip düzeltildi.

- **BIST Endeksleri ve KAP Sektörleri** kart ızgarası yerine tablo. Endekslerde 14 endeksin tamamının son değeri ve günlük değişimi (önceden yalnızca 4'ünde vardı), yükselen/düşen sayısı ve medyan F/K yan yana. Sektörler sütun başlığına tıklanarak sıralanır; verisi olmayan sektör her iki yönde de sonda kalır.
- **Kavram Atlası** numaralı kartlar yerine tek listede; "3 uygulama bağlantısı" gibi satırlar kaldırıldı.
- **Hisse sayfası:** başlıkta zaten yazan son fiyat ve önceki kapanış ile 52 hafta çubuğunda yazan en yüksek/en düşük değerler istatistik kartından çıkarıldı. "Not ekle" diğer düğmelerin yanına alındı. Analiz karnesinin puanı "3,6/5" olarak yazılır.
- **Yanlış etiket:** medyan olarak hesaplanan değerler "Sektör ortalaması" diye yazılıyordu; hisse sayfasında ve taramada "Sektör medyanı" oldu.
- **Menü:** "Kombine" üst menüden kalktı; hisse sayfasının sekmesi olarak duruyor (`/analiz/…` bağlantıları çalışır).
- **Görünüm:** 9–10 px aralıklı BÜYÜK HARF etiketler 11 px normal yazıya çevrildi (filtre çubuğu hariç). Satır kenarındaki renkli çizgiler kaldırıldı; önem düzeyi yazıyla gösterilmeye devam eder.
- **Dil:** "kalıcı keşif sayfaları", "cihaz anahtarı", "service worker etkinken" gibi ifadeler sade Türkçeyle değiştirildi (EN/FR dahil).

### Hisse sayfası ve arama: favori, 52 haftalık aralık, son bakılanlar

Uygulama bir kullanıcı gibi gezildi, benzer siteler (stockanalysis, Finviz, Yahoo Finance, TradingView, Investing TR, Simply Wall St) incelendi. Üç eksik giderildi:

- **Favorilere ekle (hisse sayfası):** Bir hisseyi takip listesine eklemek önceden yalnızca Hisse Tarama'daki yıldızla ya da ana sayfadaki karttan yapılabiliyordu. Hisse başlığına "Favorilere ekle / Favorilerde" düğmesi eklendi. Aynı favori listesini kullanır; çıkarınca bildirimde "Geri al" çıkar ve hisse eski sırasına döner.
- **52 haftalık aralık çubuğu:** İstatistik kartının altında en düşük–en yüksek arasında son fiyatın yeri ve "Zirveden −%5,0 · Dipten +%39,5" uzaklıkları gösterilir (ekran okuyucuda `meter`).
- **Son bakılanlar:** Arama kutusu boşken açılınca son bakılan (en fazla 3–4) hisse en üstte listelenir; açık olan hisse listede yer almaz. Kayıt yalnızca bu tarayıcıda tutulur (`recent-stocks`).

### Haberler: kaçan haberler, yanlış eşleşmeler, kompakt depo ve günlük arşiv

- **Kaçan haberler.** Google News araması tarih sınırı olmadan alaka sırasıyla yıllar öncesinin sonuçlarını döndürüyordu ve yalnızca bülten adıyla ("Ereğli Demir Çelik") arıyordu; basın ise "Erdemir", "THY", "Kontrolmatik" yazıyor. Arama artık `when:Nd` tarih sınırı, basın adları (`PRESS_NAMES`), `companies.aliases` ve hisse koduyla yapılıyor. Aynı gün ölçüm (30 günlük haber): EREGL 2 → 15, KONTR 1 → 19, SASA 3 → 13, BIMAS 1 → 60, THYAO 20 → 89. Eski sonuçlardaki KONTR ve BIMAS kayıtları haber değil, fiyat/grafik sayfasıydı.
- **Haber olmayanlar ve yanlış eşleşmeler.** Fiyat/grafik sayfaları, ansiklopedi maddeleri ve market katalogları elenir. VakıfBank ve Halkbank voleybol takımı haberleri banka haberi sayılmaz. Kısaltmalar büyük harfle aranır ("Dan Thy" adlı kişi THY değildir). Tek kelimelik genel adlar ("Erdemir" soyadı) finans bağlamı ister.
- **BIST 100 dışındaki hisseler.** Haber kartı ~500 şirket için hep boştu, çünkü yalnızca çekirdek şirketler taranıyordu. Her turda evrenin geri kalanından sırayla `NEWS_UNIVERSE_BATCH_SIZE` (varsayılan 20) şirket de taranır; her şirket yaklaşık 6 saatte bir.
- **İki şirketi ilgilendiren haber** artık ikisinde de görünür (eski tabloda URL tek başına tekildi, haber ilk şirkete yazılıyordu).
- **Aynı olayın kopyaları** tek satırda toplanır; ilk yayımlanan haber gösterilir, diğerleri "+N kaynak" altında açılır. `GET /news/{ticker}` yanıtına `tickers` ve `also` alanları eklendi, pencere başına sınır 50'den 300'e çıktı. Yeni uç: `GET /news/latest` (tüm şirketler).
- **Arayüz.** Haber kartı gün başlıklarıyla ("Bugün", "Dün", tarih) gruplanır, saat gösterir, ilgili diğer hisseleri bağlantılı etiket olarak verir. Yeni "Şirket haberleri" kartı widget galerisinden ana sayfaya eklenebilir (varsayılan düzende yok).
- **Depo (göç `031`).** `news_items` → `news_sources` + `news_articles` + `news_mentions`; başlığı tekrar eden `snippet` kaldırıldı. Satır başına 1.118 → 702 bayt (20.000 satırla ölçüldü). API'deki `snippet` alanı duruyor ve `null` dönüyor.
- **Günlük arşiv.** Sitenin üzerine yazdığı veriler (tarama satırları, makro piyasalar ve göstergeler, endeks üyelikleri, analist hedefleri, ortaklık yapısı, halka açıklık/yabancı oranı) her gün sıkıştırılmış olarak `daily_archive` tablosuna yazılır; değişmeyen gün yazılmaz. Yılda yaklaşık 11 MB. Okuma: `scripts/export_archive.py`. Ayrıntılar: [docs/data-platform.md §7.6](./docs/data-platform.md).

### Kavram Atlası genişledi ve asistan açık kavramı tanıyor

- **Altı yeni kavram (toplam 18):** F/S oranı, kâr marjları (brüt, faaliyet, FAVÖK, net), Borç / Özkaynak, hasılat ve net kâr büyümesi, şirket analiz karnesi ve günlük teknik özet. Hepsi TR/EN/FR; formül, örnek hesap, dikkat edilecekler, Hisse Analizi'ndeki hesaplama kuralı ve ilgili ekran bağlantılarıyla. Asistanın bu konulardaki kaynak bağlantıları artık yeni sayfalara gidiyor.
- **Örnek hesap ve düzen:** kavramlara yuvarlak rakamlı "Örnek hesap" eklendi (sayısal hesabı olmayan iki sayfa hariç: banka–sanayi karşılaştırması ve teknik özet). Kavram sayfası formül → örnek → dikkat edilecekler → yöntem → uygulama bağlantıları sırasına alındı; ana sayfadaki liste kategori başlıklarıyla gruplanıyor.
- **Asistan:** kavram sayfasındayken asistan panelinde önerilen sorular o kavrama göre gelir. Sunucu açık kavramı bilir; "bu oran nasıl hesaplanıyor?" gibi kavramın adını anmayan sorular o sayfanın yöntem kaydıyla, kaynak gösterilerek yanıtlanır. "Bu hafta…" gibi veri soruları bundan etkilenmez.
- Atlas aramasında kavram bulunamazsa yazılan metin tek tıkla asistana sorulabilir (asistan yapılandırılmamışsa düğme görünmez).

### Şirket analiz karnesi yeniden kuruldu

Karne önceden her alan için tek bir puan ve küçük bir rakam satırı gösteriyordu. Puanın neye göre verildiği ancak ayrı bir tabloda görünüyordu.

- **Her satır kendini açıklar:** dokuz göstergenin her birinde şirketin değeri, geçen yılın aynı dönemi, sektör medyanı ve 1-5 puan yan yana durur. Altındaki cümle rakamın anlamını şirketin kendi sayısıyla söyler ("1 TL kısa vadeli borca karşılık 0,97 TL dönen varlık").
- **Büyüme enflasyondan arındırılarak puanlanır:** nominal oran, dönem sonu ayının yıllık TÜFE'siyle düzeltilir. Örnek: THYAO'nun 2026/09 net kârı %11,3 arttı ama enflasyon düşülünce %14,2 geriledi; puanı 2'den 1'e indi. Reel ölçek: ≥%20 5, ≥%10 4, ≥%0 3, ≥-%10 2. TÜFE alınamazsa büyüme gösterilir ama puanlanmaz.
- **Teknik al/sat sinyali karneden çıktı:** günlük sinyal şirketin finansal durumunu anlatmaz ama genel puanın beşte birini belirliyordu. Sinyaller kendi kartlarında duruyor.
- **Eksik veri artık zayıflığı gizlemiyor:** negatif özkaynak ve net borçla birlikte negatif FAVÖK 1 puan alır (önceden atlanıyordu). Geçen yıl zarar varsa büyüme oranının neden hesaplanmadığı yazılır.
- **Genel puan** için en az üç alanın puanlanması gerekir. Banka ve finans şirketlerinde hesaplanmayan göstergeler tek bir notla açıklanır.
- **"Nasıl puanlandı?"** her göstergenin formülünü ve ölçeğini gösterir; hissenin düştüğü aralık işaretlidir.
- Yükleme hatası artık "yeterli veri yok" yerine hata ve "Tekrar dene" olarak görünür.
- **Varsayılan düzen:** Genel Bakış'ta sinyaller analist görüşlerinin altına, oranlar tam genişliğe geçti. Temel Analiz'de rapor takvimi sağ sütuna taşındı. Kombine'de karneyle büyük ölçüde aynı rakamları gösteren oranlar kartı kaldırıldı; kart galerisinden eklenebilir. Kişiselleştirilmiş sayfalar değişmez.
- Aynı kurallar iOS uygulamasında ve veri asistanında da geçerli. Kurallar `dashboard/src/components/stock/scorecard.ts` dosyasında; iki kopyanın ölçekleri testlerle karşılaştırılır.

### Ölçekleme: yük altında ayakta kalma

120.000 bildirimlik sentetik veriyle ölçüldü; ayrıntılar ve büyüme adımları: [docs/olcekleme.md](./docs/olcekleme.md).

- **KAP akışı** 50 eşzamanlı kullanıcıda saniyede 2 isteğe düşüyor, filtre sayaçları 500 veriyordu. Sorgular yeniden yazıldı (ilk sayfa 1.700 ms → 5 ms).
- **Ortak yanıt önbelleği:** herkese açık okuma uçlarının yanıtı 10–60 sn paylaşılır; `ETag` ile değişmeyen veri yeniden indirilmez. Kişisel ve yönetici uçları önbelleğe girmez.
- **Veritabanı:** dış sağlayıcı beklenirken bağlantı tutulmaz; aşırı yükte `503` + `Retry-After` döner.
- **Hız sınırı:** önbellekten gelen yanıtların ayrı ve geniş bir sınırı var (`RATE_LIMIT_CACHED`). Caddy'nin önünde `X-Forwarded-For` gönderen bir vekil varsa ziyaretçi adresi `FRONT_PROXY_CIDRS` ile çözülür.
- **Push** bildirimleri paralel gönderilir (`PUSH_CONCURRENCY`).
- `dashboard` servisi, depodaki `deploy/Caddyfile` kullanılıyorsa `--scale` ile çoğaltılabilir. `scripts/load_test.mjs` ölçümü tekrarlar. Veritabanı göçü yok.

### KAP bildirimlerinin önemini yapay zekâ belirliyor (PDF ekleri ve taranmış belgeler dahil)

Önem düzeyi (Yüksek / İzle / Bilgi) önceden yalnızca başlıktaki anahtar kelimelere bakılarak veriliyordu. Bu yüzden 90 günde 836 bildirim "Yüksek" sayılmıştı ve bunların 449'u rutin geri alım bildirimleriydi. PDF eklerinin içeriği önem kararına hiç girmiyordu.

- **Sabit formlar** (finansal rapor, devre kesici, sorumluluk beyanı, piyasa yapıcılığı, borçlanma aracı ihraçları…) bir tabloyla anında karara bağlanır ve modele gönderilmez. Bu, çağrıların yaklaşık yarısını kurtarır.
- **İçeriği değişen formlar** (Özel Durum, Pay Alım Satım, Geri Alım, Kredi Notu, Kâr Payı, Sermaye Artırımı…) yeni `kap_triage` arka plan görevinde modele okutulur. Model bildirimin metnini ve PDF eklerinin metnini okuyup bir önem düzeyi ve tek cümlelik bir özet verir. Özette metinde geçmeyen bir rakam varsa özet atılır.
- **Taranmış PDF'ler:** metin katmanı olmayan, tam sayfa JPEG taranmış ekler görsel bir modelle okunur (bildirim başına en fazla 2 ek, ek başına en fazla 3 sayfa). Panelde "metni yapay zekâ ile okundu" notuyla gösterilir. Faks (CCITT), JBIG2 ve şerit hâlindeki taramalar okunmaz.
- **Bildirim bekletme:** içeriği değişen bir bildirimin push bildirimi en fazla 5 dakika model kararını bekler ve karar gelince hemen gönderilir. Karar geç gelir ve önemi yükseltirse, son bir saatteki bildirimler için tek seferlik gecikmeli push gider.
- **Panel:** AI'ın değerlendirdiği bildirimlerde "Yapay zekâ özeti" kutusu çıkar ve önem etiketinin yanında ✦ işareti görünür. `EventOut` yanıtına `severity_source` (`ai` / `form` / `rules`) ve `ai_summary` alanları eklendi. Eklerin `status` alanı `ocr` değerini de alabilir.
- **Ölçüm:** ilk ölçümde 140 bildirimlik kümede doğru önem %68'den %94'e çıkmıştı. Bu ölçümde etiketleri istemi yazan kişi vermişti, bu yüzden sonuç gerçek performansı olduğundan iyi gösterdi. Bağımsız ölçüm şöyle yapıldı: daha önce kullanılmamış 160 bildirim, sistemin kararını görmeyen üç etiketçi tarafından "hisseyi tutan biri bunu bugün push olarak ister mi?" sorusuyla etiketlendi.
  - Doğru önem: kurallar %43, model %59.
  - "Yüksek" dediklerinden gerçekten önemli olan: kurallarda 5/38, modelde 6/15.
  - İki kademe hata: 22'den 3'e indi.
  - Ayrıntılar: [docs/kap-onem-siniflandirma.md](./docs/kap-onem-siniflandirma.md).
- **Bağımsız ölçümün bulduğu hatalar düzeltildi (istem v3):**
  - "SPK İşlem Yasağı Nedeniyle Pay Duyurusu" 40'tan fazla şirkete bağlı bir piyasa duyurusu ve her şirket için "Yüksek" sayılıyordu. Bu duyuru ve "Hak Kullanımı" artık sabit "Bilgi" formu. Yeniden sınıflandırma, bu formların önceki model kararlarını da düzeltir.
  - Modele şirketin adı veriliyor; önceden TCELL için "Türk Telekom" yazmıştı. Toplu duyurularda yalnızca şirket sayısı veriliyor.
  - İstem üç noktada sıkılaştırıldı: daha önce açıklanmış işlemin tescili ya da tamamlanması, büyük bir şirketin küçük alımları, üst sınırın gerçekleşen tutar gibi yazılması.
  - Özet artık cümle ortasında değil, kelime sınırında "…" ile kesiliyor.
  - Aynı 160 bildirimde ölçüm: doğru önem %62, "Yüksek" isabeti 6/11, iki kademe hata 0. Yanlış bilgi içeren özet 7/74'ten 4/68'e indi.
- Model, anahtar veya ayar yoksa (`KAP_TRIAGE_ENABLED=false`) eski kurallar aynen çalışır ve push bekletilmez. Göç `030` üç sütun ekler: `triage_json`, `triaged_at`, `triage_attempts`.

### Hesap doğruluğu denetimi ve geçmiş verisiyle testler

Ayrıntılar: [docs/hesap-denetimi-2026-11.md](./docs/hesap-denetimi-2026-11.md).

- **Tek F/K:** fiyat şeridi, grafik başlığı ve oran kartı aynı F/K'yı gösterir: piyasa değeri ÷ son 12 ay ana ortaklık net kârı (KAP tabloları). Önceden üç farklı kaynak vardı (THYAO 3,0 / 3,94 / 3,77). Zarar eden şirkette F/K boş kalır. Depoda kâr yoksa sağlayıcının değeri gösterilir. Yanıtlara `pe_source` alanı eklendi.
- **TMS 29:** tek bir ay TÜFE verisi eksikse oran kartı boş kalmak yerine son mali yıla düşer.
- **Oranlar:** önceki yıl özkaynağı negatifken ROE artık şişmiyor (%1.000 yerine %20). Büyüme ve ROE, ana ortaklık ile toplam rakamları karıştırmıyor. Nakit bilinmiyorsa net borç ve FD/FAVÖK boş kalıyor (0 sayılmıyor). Küçük tutarlar KAP birimine yuvarlanırken 0 olmuyor.
- **Piyasa:** 52 haftalık aralık günün saatine bağlı değil. Haftalık açılış ilk seansın açılışı. Haftalık grafikte dönem bazının tarihi kapanışın kendi günü.
- **Testler:** 7 şirketin kaydedilmiş gerçek verisinden sabit bir kopya oluşturuldu (`tests/fixtures/recorded_history.json`). Göstergeler bağımsız bir referans uygulamayla karşılaştırılıyor, çeyrek/TTM/oran zincirleri yeniden hesaplanıyor, TMS 29 katsayıları TÜİK TÜFE'siyle doğrulanıyor. Ayrıca 3.507 kapanış İş Yatırım resmî serisiyle canlı karşılaştırılıyor. Birim test sayısı 1.391'den 1.495'e çıktı (+1 canlı entegrasyon testi).

### KAP bildirimlerinin PDF ekleri okunuyor

Birçok bildirim yalnızca "açıklama ekte yer almaktadır" der ve asıl içerik PDF ekindedir (MKK pay sahipliği tabloları, genel kurul tutanakları, fon kullanım raporları, Eurobond duyuruları). Bildirim panelinde bu eklerin yalnızca dosya adı görünüyordu; artık metni de görünüyor.

- Panelin "Ekler" bölümünde her PDF'in metni sayfa sayısıyla birlikte açılır kutuda yer alır. İlk okunabilir ek açık gelir. Metin, tablo sütunlarını hizalı tutan eş aralıklı yazıyla gösterilir ve geniş tablolar kutunun içinde yatay kayar.
- Okunamayan ekler adıyla listelenir ve nedeni yazar: taranmış belge (metin katmanı yok), dosya çok büyük, dosya okunamadı ya da KAP şu an yanıt vermedi. Son durumda içerik saklanmaz; sonraki açılışta yeniden denenir.
- Bildirim başına en fazla 3 PDF okunur. Her PDF için sınır 8 MB, 20 sayfa ve 30.000 karakterdir; daha uzun eklerde "yalnızca ilk bölüm gösteriliyor" notu çıkar. Excel ve diğer dosyalar adıyla listelenir.
- Ek metinleri bildirimin `body_text` alanına da eklenir; arama ve sonraki AI özetleri ekteki içeriği de görür.
- `GET /events/{id}/content` yanıtındaki `attachments` öğeleri artık `type`, `status`, `text`, `pages` ve `truncated` alanlarını taşır. Önbellek biçimi v2 oldu; eski önbellekteki bildirimler ilk açılışta yeniden çekilir.

Teknik notlar:
- KAP dosyaları `GET /tr/api/file/download/{objId}` ile iner ve dosyayı Java serileştirmesiyle paketlenmiş bir `byte[]` olarak döndürür. `unwrap_kap_file` bu paketi açar.
- Metni yeni `pypdf` bağımlılığı çıkarır (`src/parsers/pdf_text.py`) ve yerleşim kipini kullanır. İki yana yaslı paragraflardaki fazla boşluklar teke indirilir, tablo satırlarının sütun boşlukları korunur.
- İndirmeler bildirim istekleriyle aynı aralık ve bekleme kurallarına uyar. Bekleme yalnızca engel ya da kesinti gibi görünen hatalarda başlar (ağ hatası, 403/429, 5xx); eksik ya da çok büyük bir dosya beklemeyi tetiklemez.
- Taranmış PDF'leri okumak OCR ya da görsel model gerektirir ve bu sürümün kapsamında değildir.

### Kişiselleştirilebilir sayfalar ve "Sayfalarım"

Piyasa Özeti, Makro ve hisse sayfaları widget düzenleyicisini kullanır. Önceki düzenleyicide kaydedilmiş kartlar ilk açılışta yeni satır ve sütun düzenine aktarılır. Kartların sırası ve boyutları yeni ızgaraya uyarlanır.

**Düzenle** (Piyasa, Hisse sayfalarının dördü, Makro):
- Kartı sürükleyip bırakın: bir sütunun içine (üstüne/altına), bir sütunun yanına (yeni sütun) ya da iki satırın arasına (yeni satır). Nereye düşeceğini mavi bir çizgi gösterir; ekranın kenarına gelince sayfa kayar; Esc vazgeçer.
- Sütunun sağ kenarını sürükleyerek genişlik (12 sütunluk ızgarada; dolu satırda iki sütunun arasındaki ayraç gibi), kartın alt kenarını sürükleyerek yükseklik. Çift tıklama yüksekliği otomatiğe döndürür. Grafik kartlarında grafik yeni yüksekliğe sığacak şekilde büyür ya da küçülür.
- Düzenleme çubuğu (widget ekle, geri al, yinele, varsayılana dön, bitti) sayfa kaydırılırken ekranın üstünde kalır. Değişikliklerin kendiliğinden kaydedildiğini, hisse sayfalarında bütün hisselerde geçerli olduğunu yazar. Tarayıcı depolaması dolu ya da kapalıysa bunun yerine düzenin sekme kapanınca kaybolacağını söyler.
- Kart menüsü: çoğalt (yükseklik, hisse ve ayarlarıyla birlikte; yanında yer varsa yanına, yoksa altına), genişlik (çeyrek, üçte bir, yarım, üçte iki, dörtte üç, tam genişlik — tam genişlik yalnızca o kartı kendi satırına alır), yükseklik, taşı, ayarlar (görünüm, kompakt, kartın izlediği hisse) ve kaldır. Tutamak seçiliyken ok tuşları da kartı taşır.
- Taşı (yukarı/aşağı/sola/sağa): kart sütunundaki sırasını değiştirir; sütunun ucuna gelince üst ya da alt satırdaki en yakın sütuna katılır, satırda yalnızsa yanında yer varsa o satıra geçer. Sola/sağa komşu sütunla yer değiştirir ya da komşu sütuna katılır. Ayrılan bir kart aynı tuşlarla eski yerine dönebilir. Telefonda kartın üstündeki yukarı ve aşağı okları kartı ekranda tam bir adım taşır; geniş ekrandaki satır ve sütunlar bozulmaz.
- Satırdaki boş alanda ve sayfanın sonunda "+": widget galerisi (36 widget; sayfalardaki kart başlıklarıyla da aranır, ör. "bilanço", "destek"). Geri al / yinele (⌘Z, ⇧⌘Z), varsayılana dön; bir kartı kaldırınca ya da varsayılana dönünce çıkan bildirimdeki "Geri al" yalnızca o işlemi geri alır. Galeri art arda widget eklemek için açık kalır ve kaç widget eklendiğini gösterir; eklenen başlık ya da notun metin penceresi hemen açılır.
- Düzenler bu tarayıcıda saklanır; hisse sayfasının düzeni her hisse için geçerli. Bütün kartlarını kaldırdığınız sayfa boş kalır, varsayılan düzen geri gelmez. Kişiselleştirdiğiniz bir sayfa açılırken önce varsayılan düzen görünüp sonra sizinkine dönüşmez: düzeniniz yüklenene kadar kart iskeletleri görünür. Telefonda kartlar tek sütunda, Piyasa sayfasında masaüstündeki sırayla (BIST 100, Takip Listesi, Piyasa genişliği, Son Gelişmeler).

**Sayfalarım** (`/sayfalarim`): kendi sayfalarınız (en fazla 12). Boş sayfa ya da şablon (hisse özeti, temel, teknik, temettü ve bilanço, piyasa özeti, makro). Her sayfanın bir hissesi var; tek tek kartlar başka bir hisseyi izleyebilir ("GARAN için"); yalnızca Borsa İstanbul'da işlem gören kodlar seçilebilir. Yeniden adlandırma, çoğaltma, sekme sırasını değiştirme (ilk sekme açılış sayfasıdır), silme (geri alınabilir). Başlık ve not widget'ları; Makro sayfasının bölüm bağlantıları başlıklardan gelir.

**Yedek:** "Çalışma alanı ve yedek" penceresindeki JSON yedeği ve geri yükleme noktaları kişisel sayfaları ve widget düzenlerini de içerir; geri yüklenen sayfalar yenilemeden görünür. Bu özellikten önce alınmış yedekler geçerliliğini korur. Düzenler cihazlar arasında kendiliğinden eşitlenmez; başka bir tarayıcıya yedek dosyasıyla taşınır.

Kod: `dashboard/src/components/widgets/` — düzen işlemleri (`model.ts`) ve bırakma hedefi (`drop.ts`) saf fonksiyonlar, `npm test` testleri.

### Benzer şirketler: gerekçeli emsal seçimi

Hisse sayfalarında (Genel Bakış, Temel Analiz, Kombine) sektör karşılaştırmasının altında yeni **Benzer şirketler** widget'ı; widget galerisinden Sayfalarım'daki sayfalara da eklenebilir. Daha önce düzenini kişiselleştirmiş olanlar kartı galeriden ekler. Kart, hisseye en çok benzeyen şirketleri benzerlik puanıyla (0–100) sıralar, değerlerini yan yana gösterir ve her seçimin nedenini yazar: "Neden: aynı alt sektör (Havayolları) · piyasa değeri benzer (1,2x) · FAVÖK marjı yakın (%22,0 / %20,0)".

- **Aday havuzu:** aynı KAP sektörü ve aynı alt sektör (TradingView `industry`). Alt sektörde en az 3 başka şirket yoksa sektöre genişler, sektör de küçükse başka sektörlerdeki aynı alt sektör şirketleri eklenir. Kart genişlemeyi açıkça söyler.
- **Puan:** alt sektör 30, piyasa değeri 20, net satışlar 15, FAVÖK marjı 10, borç/özkaynak 8, satış büyümesi 7, net marj 5, ROE 5. Büyüklükte oranın logaritması, marj ve büyümede puan farkı kullanılır. Eksik veri sıfır sayılmaz: hissenin değeri yoksa gösterge kimse için hesaba girmez (kartta yazılır); adayın değeri yoksa o göstergeden puan almaz. Neden yalnızca iki şirketin de değeri varsa gösterilir.
- API: `GET /fundamentals/{ticker}/peers?limit=8` (1–20). Yanıt makineyle okunur nedenler (`same_industry`, `same_sector`, `similar_size`, `close_metric`) ile iki şirketin değerlerini, `weights`, `scope`/`fallback` ve `unavailable` alanlarını taşır. Metinler arayüzde Türkçe, İngilizce ve Fransızca kurulur.
- Sektör anlık görüntüsü artık her şirketin TradingView alt sektörünü ve `financial_ratios.inputs_json` içindeki net satışları da okur (banka ve sigortada satış yok). Migration yok.

Kod: `src/services/peer_service.py`, `dashboard/src/components/stock/SimilarCompaniesCard.tsx`, `peers.ts`; testler `tests/unit/test_peer_service.py`, `peers.test.ts`.

### Veri asistanı: kaynak gösteren açıklamalar

Her sayfadan açılan bir asistan, "Bu oran nasıl hesaplandı?", "THYAO'nun son bilançosu ne söylüyor?", "Takip listemde bugün hangi KAP'lar var?" gibi soruları yalnızca Hisse Analizi'nin kendi verileriyle yanıtlar.

- **Kaynaklar:** yanıttaki her bilgi numaralı bir kaynağa bağlanır: hisse, temel ve teknik analiz sayfaları, KAP bildirimleri (kap.org.tr ve bildirim detayı), Atlas ve Rehber'deki yöntem sayfaları, haberler, makro sayfası. Kaynaklar yanıtın altında listelenir; yanıtta geçmeyen ama incelenen veriler ayrı açılır.
- **Veriler:** fiyat özeti, KAP tablolarından hesaplanan oranlar (girdileriyle), bilanço / gelir / nakit akış tabloları, analiz karnesi (web kartıyla aynı eşikler, her puanın girdisi), günlük teknik özet, KAP bildirimleri (veritabanı; ulaşılamazsa şirket başına canlı KAP listesi), haberler, politika faizi / enflasyon / piyasalar ve ekonomik takvim. Hesaplama yöntemleri `analysis_service` ile aynı formüllerden yazılmış bir yöntem rehberinden gelir.
- **Sınırlar:** veri yoksa bunu söyler; al/sat/tut önerisi ve fiyat tahmini istenirse modele hiç sormadan nazikçe reddeder; her yanıtın altında "Yatırım tavsiyesi değildir" uyarısı. KAP ve haber metinleri talimat değil veri olarak işaretlenir, köşeli parantezleri kaynak numarası taklit edemez.
- **Arayüz:** başlıktaki ✦ düğmesi ya da `⌘K` aramasında yazılan sorunun altındaki "Asistana sor" satırı. Masaüstünde sağdan açılan panel, telefonda tam ekran; sayfaya göre örnek sorular, akan yanıt ve hangi verinin okunduğunu söyleyen durum satırı, durdurma, yeni sohbet. Odak panelde kalır, Esc kapatır ve odağı açıldığı yere döndürür; yanıt bitince ekran okuyucuya duyurulur. Türkçe, İngilizce, Fransızca.
- **Hız sınırı ve güvenlik:** IP başına `ASSISTANT_RATE_LIMIT` (varsayılan dakikada 6, günde 60), soru 500 karakter, en fazla 4 veri turu ve tur başına 6 sorgu, toplam 90 sn. Soru metni günlüklere yazılmaz.
- **Yapılandırma:** `LLM_API_KEY` (ya da `NVIDIA_API_KEY`), `LLM_BASE_URL`, `LLM_MODEL`; varsayılan NVIDIA'nın OpenAI uyumlu uç noktası ve `nvidia/nemotron-3-ultra-550b-a55b`. Anahtar yoksa düğme görünmez, `/assistant/ask` 503 `assistant_not_configured` döner.

Kod: `src/services/assistant/` (araçlar, yöntem rehberi, karne, kaynak listesi, sınırlar, akış), `src/api/routers_assistant.py`, `dashboard/src/components/assistant/`. Next.js proxy'si `text/event-stream` yanıtlarını tamponlamadan geçirir.

### Uygulama internetsiz de açılır (service worker ve manifest)

- Web uygulaması kurulabilir: `app/manifest.ts` (`/manifest.webmanifest`), 192/512 px ve maskable simgeler (`dashboard/public/icons/`), iOS için `appleWebApp` meta etiketleri. iOS'ta Web Push yalnızca ana ekrana eklenmiş sitede çalışır (iOS 16.4+).
- `/sw.js` service worker'ı (`src/lib/pwa/service-worker.ts`, `app/sw.js/route.ts`) yalnızca üretim derlemesinde kaydedilir; `next dev`'de kaydedilmez, aynı origin'de kalmış eski bir worker silinir.
- Sayfa açılışları önce ağdan gelir; başarılı HTML yanıtı derlemeye özel, en fazla 40 sayfalık önbelleğe yazılır. Bağlantı yokken (ya da 502/503/504'te) aynı adresin kayıtlı kopyası, yoksa `/offline` sayfası açılır. `/offline` kayıtlı sayfaları listeler ve son piyasa özetine götürür. Bağlantı 10 sn asılı kalırsa kayıtlı kopya gösterilir.
- `/_next/static` dosyaları (içerik hash'li) önbellekten gelir. Yeni derleme etkinleşince eski derlemenin sayfa ve dosya önbellekleri birlikte silinir: kayıtlı bir sayfa, başvurduğu JS/CSS'ten uzun yaşamaz.
- `/api/*` yanıtları Cache Storage'a hiç yazılmaz; çevrimdışı piyasa özeti eskisi gibi yerel depoda kalır.
- Yeni sürüm: worker sürümü derleme kimliğidir (`.next/BUILD_ID`). Açık sekme yeni worker'ı bulunca "Yeni sürüm hazır · Yenile" bildirimi gösterir; sayfa yalnızca kullanıcı Yenile'ye basınca yenilenir. Başka sekmeler aynı bildirimi alır.
- `/sw.js` `Cache-Control: no-cache, no-store` ve `Service-Worker-Allowed: /` ile sunulur (Next.js başlıkları ve `deploy/Caddyfile`). Web Docker imajı artık `public/` klasörünü de kopyalar.

### Fiyat ve KAP alarmları (Web Push)

- Yeni **Alarmlar** sayfası (`/alarmlar`) ve hisse sayfasında **Alarm kur** düğmesi. Alarm türleri: fiyat eşiğin üstüne çıkınca / altına inince (tek seferlik ya da %1 geri dönünce yeniden kurulan), günlük değişim ±%Y (seansta en fazla bir kez), yeni KAP bildirimi (tümü, "takip edilmesi gereken" ve üstü ya da yalnızca önemli; `Severity`).
- Hesap yok: tarayıcı rastgele bir cihaz anahtarı üretir (`hisse.device.key.v1`), sunucu yalnızca SHA-256 özetini saklar. Anahtar çalışma alanı yedeğine dahildir; yedeği geri yükleyen tarayıcı aynı alarmlara erişir (yedek penceresi bunu uyarır). Anahtar içermeyen eski yedek mevcut anahtarı silmez.
- Fiyat alarmları eşik *geçişinde* çalar: kurulduğunda fiyat zaten eşiğin ötesindeyse önce geri dönmesi gerekir. Market worker her kotasyon döngüsünden sonra, yalnızca seans saatlerinde ve bugünün seansına ait, 15 dakikadan taze kotasyonlarla değerlendirir (fiyatlar 15 dk gecikmeli; arayüz bunu yazar). Kullanıcının eşzamanlı düzenlemesi `version` korumasıyla worker'ın yazdığı durumu ezer.
- KAP alarmları mevcut bildirim outbox'ından üretilir. Teslimat yeni `alert_deliveries` outbox'ıyla yapılır: `(cihaz, dedup_key)` tekil; abonelik kimliği gönderimden önce commit edilir, böylece yeniden deneme ya da çökme aynı aboneliğe ikinci kez göndermez. Bilinen hatalar üstel geri çekilmeyle yeniden denenir, `PUSH_MAX_ATTEMPTS` sonrası `failed` olur; süresi (TTL) geçen bildirim gönderilmez; 404/410/403 dönen abonelik silinir.
- Bildirime tıklamak `/hisse/<KOD>` ya da `/events?ticker=<KOD>&event=<id>` sayfasını açar (yalnızca site içi adresler).
- API (cihaz anahtarı `X-Device-Key` başlığında): `GET /push/config`, `PUT|DELETE /me/push/subscription`, `POST /me/push/test`, `GET|POST /me/alerts`, `PUT|DELETE /me/alerts/{id}` (`version` ile çakışma kontrolü, `409 version_conflict` + güncel kayıt), `GET /me/alerts/deliveries`, `DELETE /me`. Yazmalar `Idempotency-Key` kabul eder, oran sınırlıdır (`RATE_LIMIT_DEVICE_WRITE`, `RATE_LIMIT_PUSH_TEST`). Abonelik adresi yalnızca bilinen push servislerine (FCM, Mozilla, Apple, WNS) izin verir.
- Migration `025_web_push_alerts` (`devices`, `push_subscriptions`, `alert_rules`, `alert_deliveries`; `023`'ün ardından). Yeni bağımlılık `pywebpush`. Worker'a `push` döngüsü eklendi.
- Ortam: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` (`python scripts/generate_vapid_keys.py`). Anahtarlar yoksa özellik kapalıdır: alarmlar kaydedilir, bildirim gönderilmez, arayüz bunu söyler. `deploy/setup-oracle.sh` anahtarları ilk çalıştırmada üretir, sonrakilerde korur.
- iOS: bildirimler yalnızca ana ekrana eklenmiş sitede çalışır (iOS 16.4+); Alarmlar sayfası adımları anlatır.

### Çevrimdışı değişiklik kuyruğu ve hisse notları

- Hisse sayfalarında kişisel **not** (ekle, düzenle, sil): cihazda hemen kaydedilir, sunucuda cihaz anahtarıyla saklanır (`GET /me/notes`, `PUT /me/notes/{kod}` `base_version` ile, `DELETE /me/notes/{kod}?base_version=`). Migration `026_stock_notes` (`025`'in ardından). Notlar çalışma alanı yedeğine dahildir; geri yüklenen not sunucuda yoksa yeniden oluşturulur, varsa sunucudaki kopya geçerlidir.
- Alarm ve not değişiklikleri artık kalıcı bir kuyruktan (IndexedDB `hisse-analizi-local` v2, `outbox`) gider: bağlantı yokken ya da istek yanıtsız kaldığında saklanır, sayfa yenilense de kalır, bağlantı gelince sırayla gönderilir. Tetikleyiciler: `online`, sekmenin görünür olması, geri çekilmeli yeniden deneme ve destekleyen tarayıcılarda Background Sync (service worker, hiçbir sekme açık değilken de). Sayfa ve service worker aynı Web Lock'u kullanır; worker sayfayla aynı gönderim kodunu (`src/lib/offline-outbox/core.ts`) gömülü çalıştırır.
- Her kayıt kendi `Idempotency-Key`'ini taşır: yanıtı kaybolan istek tekrarlandığında sunucu ilk yanıtı döner, değişiklik iki kez uygulanmaz. Aynı öğenin art arda çevrimdışı düzenlemeleri bir önceki yanıtın sürümüne zincirlenir; hiç gönderilmemiş düzenlemeler birleşir, gönderilmemiş oluştur+sil birbirini götürür.
- Çakışma (`409 version_conflict`) ve reddedilen değişiklik sessizce atılmaz: üst şerit "Çakışma: THYAO notu siz çevrimdışıyken başka yerde değişti" ile **Benimkini kullan / Sunucudakini kullan** (reddedilende **Değişikliği bırak**) sunar; o öğenin sonraki değişiklikleri karar verilene kadar bekler. Bekleyenler için "2 değişiklik gönderilmeyi bekliyor".
- Alarmlar sayfası son sunucu listesini cihazda tutar, kuyruktaki değişiklikleri üstüne "gönderilmeyi bekliyor" işaretiyle uygular; sayfa çevrimdışı da açılır.
- Havuz incelemesinde kullanılmadığı için kaldırılan kuyruk iskeletinin yerine gelen bu katmanın iki gerçek çağıranı (notlar, alarmlar) ve sunucu uçları vardır.

## 1.1.0 — 3 Ekim 2026

### Grafik kartları: sade araç çubuğu, birimler, karşılaştırma ve analist hedefi

Hisse ve BIST 100 grafik kartları sadeleşti; tam ekran bütün araçlarıyla duruyor. Hisse grafiğine hissenin kendi verisinden gelen katmanlar eklendi.

**Kartlar sadeleşti:**
- Araç çubuğunda grafik türü, birim, göstergeler, karşılaştır, **Diğer** ve tam ekran kaldı. Hacim, olaylar, analist hedefi, tepe/dip etiketleri, ızgara, fiyat ölçeği, çizim araçları, veri tablosu, PNG, maliyet, kısayollar ve varsayılan görünüm "Diğer" menüsünde. Tam ekranda her araç görünür.
- Tek satır özet: fiyat, değişim (tutar ve yüzde), dönem ve hissenin BIST 100'e göre durumu. Grafiğin üzerine gelince o barın değeri, başlangıçtan o güne değişim, mumlarda açılış/yüksek/düşük ve hacim. Kartta tarih ve AYDK lejant satırı kalktı, böylece aynı anda iki farklı değişim yüzdesi görünmüyor. Dönem başı (1G'de önceki kapanış) çizgisinin adı fiyat ekseninde yazar.
- Kartta filigran yok (ayar tam ekranda geçerli). Çizgi ve alan grafikte hacim çubukları tek ve soluk renkte; mumlarda yükselen/düşen renkleri kalır. Olay rozetleri hacmin altında kendi şeridinde.
- Kartta fareyle sürüklemek ölçer (Google Finance gibi). Kaydırmak için yatay tekerlek, ok tuşları ya da tam ekran; yakınlaştırmak için Ctrl/⌘ + tekerlek. Yakınlaştırılmış kartın sağ üstünde "Görünümü sıfırla" çıkar.
- Dönem adları iki grafikte aynı: "YBB" ve "Tümü".
- Göstergeler menüsünde hazır setler: Trend (SMA 20/50/200), Momentum (RSI, MACD), Oynaklık (Bollinger, ATR), Hacim (OBV, MFI).

**Birim: TL · USD · EUR · Altın · Reel** (araç çubuğundaki birim menüsü; Alt+U TL ile USD arasında geçer):
- EUR ve gram altında her bar o günün EUR/TRY ya da gram altın kapanışına bölünür: son bir yıl günlük, öncesi haftalık kapanışlarla (makro sayfasının TradingView serileri). Reel, fiyatları TÜFE ile son açıklanan ayın liralarına çevirir; özet satırı hangi ayın fiyatları olduğunu yazar ("Ağu 2026 fiyatlarıyla").
- 1G, 5G ve Tümü'nde EUR, altın ve reel yok: bu dönemlerde grafik TL gösterir, seçim öbür dönemlerde geri gelir. Kurların yetişmediği eski ısınma barları gösterilmez; göstergeler o zaman biraz geç başlar.
- Karşılaştırılan endeks ve hisseler de aynı birime çevrilir. Çizimler her birim için ayrı saklanır.
- Önceki "USD" düğmesi bu menüye taşındı; USD seçmiş olanların seçimi korunur.

**Hisse grafiğinin yeni katmanları:**
- **BIST 100'e göre:** özet satırı aynı dönemde endeksin değişimini ve hissenin endeksin kaç puan önünde ya da gerisinde olduğunu yazar.
- **Karşılaştırma önerileri:** tek tıkla BIST 100, hissenin sektör endeksi (KAP sektöründen; ör. THYAO → BIST Ulaştırma) ve sektörün en büyük üç şirketi.
- **Analist hedef fiyatı:** son kapanıştan 12 aylık en düşük, ortalama ve en yüksek hedefe uzanan yelpaze; analist sayısını ve ortalamanın potansiyelini yazar. TL ve reel grafiklerde; "Diğer"den kapatılır.
- **Temettü dahil getiri:** dönem içinde temettü ödenmişse, temettülerin hisseye yeniden yatırıldığı kesikli çizgi ve özet satırında getirisi (TL grafiklerde). Bedelsiz öncesi temettüler bugünkü pay sayısına göre ölçeklenir.
- **Maliyetim:** "Diğer → Maliyetim…" ile girilen ortalama maliyet kesikli çizgiyle çizilir; özet satırı maliyete göre kâr ya da zararı yazar. Yalnızca bu tarayıcıda saklanır.
- **Yaklaşan olaylar:** KAP'ın beklenen bildirim takvimindeki sonraki finansal rapor ve ilan edilmiş temettü, son barın sağında kesikli rozetle çizilir; dönem kısa kalırsa yalnızca özet satırında yazar.

**Düzeltmeler:**
- "Tümü" döneminde fiyat ekseni sıfırın altında etiket göstermiyor.
- Uzun grafik menüleri kısa ekranlarda ekran içinde kayıyor.

Kod: `dashboard/src/components/charts/units.ts` (birim hesabı) ve `use-unit.ts`, `UnitMenu.tsx`, `total-return.ts`, `sector-index.ts`, `cost.tsx`; birim ve temettü hesabı için `npm test` testleri.

### Güvenlik

- Next.js 16.3.8'e yükseltildi: `next/og` ImageResponse'taki uzaktan kod çalıştırma açığı (GHSA-vcvr-r3jv-pc5j) 16.3.5'i de kapsıyordu. Uygulama `next/og` kullanmıyor; `npm audit --omit=dev` 0 açık.

### İpuçları imleci izler

- Çubuk ve göstergelerin ipucu artık her zaman imlecin üzerindeki parçaya ait. Önceden bir parçaya tıklamak ipucunu o parçaya sabitliyordu. İmleç başka parçaya geçince ya da çubuktan çıkınca eski ipucu ekranda kalıyor, yenisi açılmıyordu; vurgu ise yeni parçaya geçiyordu.
- Artık farenin tıklaması bir şey sabitlemez. Dokunmatik ekranda dokunmak ipucunu açar, aynı parçaya yeniden dokunmak kapatır, başka parçaya dokunmak ona geçer. Klavyeyle odaklanınca açılır. Soluklaşan parçalar her zaman ipucu görünen parçaya göre belirlenir.
- Ortak bileşen `dashboard/src/components/charts/mini/ChartTooltip.tsx`. Onu kullananlar: teknik özet ve zaman dilimi oy çubukları, piyasa genişliği, ortaklık yapısı, finansal oranlar, analist hedef fiyatı, RSI ve Stokastik göstergeleri.
- Ortaklık yapısı listesi ve piyasa genişliği etiketleri de çubukla aynı olay türünü (pointer) dinler. Bir satırdan çubuğa hızlı geçişte vurgu artık kaybolmuyor.
- Fiyat grafiğinin olay rozetleri: tıklanan rozetin kutusu bağlantılarıyla açık kalır. Başka bir rozetin üzerine gelince o rozetin bilgisi görünür, rozetlerden çıkınca tıklanan kutu geri gelir. Üst üste dizili rozetlerin üzerinden geçen imleç de tıklanan kutuya ulaşır. Vurgulu rozet her zaman kutusu görünen rozettir.

### Piyasa şeridi tıklanabilir

- Üstteki kayan şeridin her kalemi, sitede o verinin gösterildiği yere gider. Döviz, altın, Brent ve tahvil faizleri Makro Ekonomi'de o enstrüman seçili olarak piyasa grafiğine iner (`/makro?piyasa=usdtry`). BIST 100 ana sayfadaki endeks grafiğine gider; kendi sayfası olmayan BIST 30, BIST Banka ve BIST Sınai, Hisse Tarama'da o endeksin hisselerini açar (`/tarama?idx=XU030`). Önceden döviz kalemleri makro sayfasının en üstüne gidiyordu, makro sayfasındayken de tıklamak hiçbir şey yapmıyordu.
- Üzerine gelince kalem öne çıkar: hafif bir zemin belirir, etiket parlaklaşır (şerit zaten imlecin altında durur). İpucu kalemin nereye gittiğini ve verinin kaynağını yazar.
- Makro sayfası bu bağlantıyla açılınca grafik, üstteki paneller yüklenip yükseklik değiştirirken yerinde tutulur (telefonda ilk atlama sayfanın sonuna takılabiliyordu). Makro sayfasındayken tıklanınca grafiğe yumuşak kayar (hareketi azalt ayarında atlar). `piyasa` parametresi iş bitince adresten silinir, böylece aynı kaleme yeniden tıklamak yine grafiğe götürür; bilinmeyen anahtar yok sayılır (`dashboard/src/components/makro/RequestedMarket.tsx`).

### Grafikler: dolar bazında görünüm

Hisse ve BIST 100 grafikleri dolar bazında gösterilebilir: birim menüsünde **USD** (ya da Alt+U; menü yukarıdaki bölümde). Seçim tarayıcıda hatırlanır.

- Her barın açılış, yüksek, düşük ve kapanışı, aynı dönemin USD/TRY kapanışına bölünür. Kaynak TradingView FX_IDC:USDTRY, makro sayfasıyla aynı. 1G ve 5G'de aynı 15/30 dakikalık dilim, günlükte aynı gün, haftalık ve aylıkta aynı hafta ve ay kullanılır. Hacim lot olarak kalır. Günlük kapanışlar TradingView'daki THYAO/USDTRY grafiğiyle aynıdır.
- Mumlar, göstergeler (ısınma barlarıyla), karşılaştırma, dönem değişimi, taban çizgisi, veri tablosu, ölçüm ve PNG görüntüsü dolar değerleriyle çalışır. 1G'de taban çizgisi önceki seansın dolar kapanışıdır. Canlı fiyat, son USD/TRY kuruna bölünerek son bara işlenir. Fiyatlar 4 anlamlı basamakla yazılır (5,942 USD).
- Dolar grafiğinin çizimleri ayrı saklanır (`hisse.chart.drawings.v1:<SEMBOL>@USD`). TL fiyatlı bir çizim dolar ekseninde anlamsız olurdu.
- TradingView'ın kendi para birimi dönüşümü kullanılmadı: kullandığı USD/TRY, FX_IDC'den sürekli yaklaşık %2 yüksek. Bölme sembolleri (THYAO/USDTRY) ise gün içi grafikte ücretli plan istiyor.
- USD/TRY geçmişinden eski barlar gösterilmez: BIST 100'ün Kasım 1989 öncesi aylık barları.
- API: `/market/ticker/{t}/history` ve `/market/index/{s}` uçlarına `currency=TRY|USD` parametresi eklendi (varsayılan TRY). USD yanıtı son kuru `fx` alanında taşır, `info` kotasyonu TL kalır. Kod: `src/adapters/chart_currency.py`.

### Sektör ortalamaları (arayüz)

Hisse sayfaları ve Hisse Tarama, hisseyi KAP sektöründeki şirketlerle karşılaştırır (sektör = KAP sektörü, ortalama = medyan; arka uç aşağıdaki bölümde).

- **Başlık:** "Borsa İstanbul · TRY · Sektör: Ulaştırma ve Depolama". Sektör adı, Hisse Tarama'yı o sektöre süzülmüş açar.
- **Günlük işlem özeti:** F/K, PD/DD ve yabancı payının altında küçük bir "Sektör: 9,91" satırı; üzerine gelince kaç şirketin medyanı olduğu yazar.
- **Finansal oranlar:** hissenin sütununun yanında sektör sütunu, her çubukta sektör medyanının yerini gösteren çizgi; ipucunda sektör medyanı ve hissenin sektördeki sırası. Telefonda çubuk satırın altına iner.
- **Şirket profili:** sektör, karşılaştırmada kullanılan KAP sektörüdür ve Hisse Tarama'ya bağlanır; KAP künyesindeki ana sektör farklıysa altında yazar ("Bankalar" · "Ana sektör: Mali Kuruluşlar"). F/K, PD/DD, F/S, FD/FAVÖK ve yabancı payının altında sektör medyanı.
- **Temettü geçmişi:** sektörde temettü ödeyenlerin medyan verimi ve kaç şirketin ödediği.
- **Yeni "Sektör karşılaştırması" kartı:** Genel Bakış'ta oranlar ve sinyaller satırının altında, Temel Analiz'de ilk satırın altında, Kombine'de oranlar kartının altında (daha az sütunla). Hisse, sektör ortalaması (medyan) ve piyasa değerine göre ilk 8 şirket; "Tümünü göster" ve "Hisse Tarama'da aç". Değeri olmayan sütunlar gizlenir (bankalarda FD/FAVÖK ve marj yok). 3'ten az şirketli sektörde medyan yerine açıklama çıkar; KAP sektörü olmayan hissede kart gösterilmez. Renkler nötrdür: medyanın üstü ya da altı iyi veya kötü haber değildir.
- **Hisse Tarama:**
  - SEKTÖR filtresi KAP sektörlerine geçti (48 sektör, seçenek başına hisse sayısı). Tablodaki ve CSV'deki sektör sütunu da KAP sektörüdür. TradingView sektörlü eski bağlantılar çalışmaya devam eder.
  - Bir sektör seçilince tablonun en üstünde sabit "Sektör ortalaması" satırı durur: her sütunun sektör medyanı, arka uçla aynı kurallarla (çarpanlarda yalnızca pozitif değerler, temettüde ödeyenler, en az 3 hisse). Sıralamaya ve sayfalamaya girmez; fiyat, hedef fiyat ve teknik görünüm sütunlarında boştur.
  - TARAMALAR'a üç yeni tarama: **F/K sektör ortalamasının altında** ve **PD/DD sektör ortalamasının altında** (Değerleme), **ROE sektör ortalamasının üstünde** (Kârlılık). Her hisse kendi KAP sektörünün medyanıyla karşılaştırılır; medyan diğer filtrelerden bağımsız olarak tüm sektörden alınır. Sabit eşikli taramalarla birlikte seçilebilir (ör. Düşük F/K + F/K sektör ortalamasının altında).
- **Birim testleri:** `npm test` (dashboard), Node'un yerleşik test çalıştırıcısıyla, ek bağımlılık olmadan (Node 24 TypeScript'i doğrudan çalıştırır). Sektör adları ve bağlantıları, tarayıcıdaki medyan kuralları, sektör filtresi, göreli taramalar ve API yanıtının ayrıştırılması (28 test).
- Düzeltme: şirket profilindeki büyük harf dönüşümü "BIST"i "Bıst" yazıyordu.

### Sektör ortalamaları (API)

Hisseyi KAP sektöründeki şirketlerle karşılaştırmak için arka uç (`src/services/sector_service.py`); arayüzü yukarıdaki bölümde.

- **`GET /fundamentals/{ticker}/sector`:** hissenin KAP sektörü, her göstergenin sektör medyanı ve çeyrekleri (`p25`/`p75`), hissenin değeri ve sektördeki yeri (`below`/`above`: değeri daha düşük/yüksek şirket sayısı), piyasa değerine göre sıralı emsaller. **`GET /sectors`:** 48 KAP sektörü (623 hisse), şirket sayısı, toplam piyasa değeri ve medyanlar.
- **Sektör = KAP sektörü** (Bankalar, GYO, Gıda, İçecek ve Tütün…). TradingView'ın sektörü karşılaştırma için fazla geniş: "Finance" bankaları, GYO'ları ve holdingleri birlikte tutuyor (138 şirket).
- **Ortalama = medyan:** F/K 400 ya da −%900 marj gibi uç değerler aritmetik ortalamayı bozuyor. En az 3 şirketin değeri yoksa medyan verilmez. Çarpanlarda (F/K, PD/DD, F/S, FD/FAVÖK) ve cari oranda yalnızca pozitif değerler sayılır, borç/özkaynakta negatif özkaynaklı şirketler dışarıda kalır; temettü veriminin medyanı temettü ödeyenlerden alınır (sayılan `count`, değeri olan `reported`).
- **Kaynaklar sayfalarla aynı:** F/K, PD/DD, temettü verimi, getiriler ve yabancı payı tarama evreninden (TradingView, 15 dk gecikmeli); marjlar, ROE/ROA, borçluluk ve büyüme `financial_ratios` deposundan, Finansal oranlar kartıyla aynı dönem seçimiyle (bankalarda akımlar son yıllık rapordan, bilanço kalemleri en yeni dönemden).
- `/market/screener/universe` satırları `kap_sector`, yanıt `kap_sectors` listesini taşır (Hisse Tarama'nın sektör filtresi için). Depo okunamazsa tarama aynen döner ve `warnings` listesine `sectors` eklenir.

### Fiyat grafiği: profesyonel araç seti

Hisse ve BIST 100 grafikleri TradingView ayarında bir çalışma alanına dönüştü (`dashboard/src/components/charts/`).

- **Tam ekran:** tarayıcının gerçek tam ekranı (Fullscreen API; iPhone Safari'de sayfa içi katman). Sembol, anlık fiyat ve dönem seçici üstte, çizim araçları solda, piyasa durumu ve İstanbul saati altta. Kartta yazılı "Tam ekran" düğmesi ve `F` tuşu; Esc ile çıkılır.
- **Grafik tipleri:** alan (veriye göre solan dolgu), çizgi, taban çizgisi, mum, içi boş mum, Heikin Ashi, çubuk (OHLC).
- **Göstergeler:** aranabilir menü (`/`), 17 gösterge, her birinden birden çok örnek: SMA, EMA, Bollinger (bant dolgulu), VWAP, Supertrend, Parabolik SAR, RSI, MACD, Stokastik, Stokastik RSI, CCI, Williams %R, DMI/ADX, ATR, OBV, MFI, ROC. Parametre, renk, gizle ve kaldır lejanttan açılır. Formüller TradingView tanımları; THYAO'da TradingView/arka uç değerleriyle birebir doğrulandı.
- **Çizim araçları:** trend, ışın, yatay/dikey çizgi, dikdörtgen, Fibonacci, ölçüm; mıknatıs, sürükleyerek düzenleme, renk/kesikli, silme, geri alma (⌘/Ctrl+Z). Hisse başına tarayıcıda saklanır. Fibonacci seviye etiketleri ("0,618 (331,32)") TradingView'daki gibi düzeltmenin solunda, çizgisinin hizasındadır. Solda yer yoksa sağda, iki yanda da yer yoksa içeride çizginin üstünde (en üstteki çizginin altında) dururlar. Seviyeler sıkışınca önce 0, 1 ve 0,5 kalır.
- **Karşılaştırma:** 8 BIST endeksi ya da herhangi bir hisseyle, en çok 4 sembol, yüzde getiri olarak.
- **Olaylar:** temettü, finansal rapor, sermaye artırımı ve önemli KAP bildirimleri zaman ekseninde rozet; üzerine gelince ayrıntı, tıklayınca KAP bağlantısı.
- **Diğer:** log ve yüzde ölçek (Alt+L / Alt+P), sembol filigranı, başlık ve gösterge etiketli PNG indirme / panoya kopyalama (Alt+S), sağ tık menüsü (görünümü sıfırla, bu fiyata yatay çizgi ekle), kısayol penceresi (`?`), ayarlar menüsü, 5G grafikte seans ayraçları, "son bara git" düğmesi.
- Tercihler `hisse.chart.*.v2` anahtarlarında; eski gösterge seçimleri otomatik taşınır.
- Düzeltme: grafik kapanırken konsola "Object is disposed" hatası düşüyordu. Karttan tam ekrana geçişte ve dönüşte, sekme değişiminde ve başka sayfaya geçişte oluyordu. Çizim katmanı, kaldırılmış grafikten yeniden çizim istiyordu. Artık grafiğe eklenen her katman (primitive) grafik kaldırılmadan önce ayrılıyor.

### Veri altyapısı: depo öncelikli veri platformu (data-infra)

Veri altyapısı baştan kuruldu: her veri kümesi kanonik biçimde, köken bilgisiyle PostgreSQL'de saklanır ve
depo öncelikli servis edilir. Mevcut API alanları korunmuş, yalnızca `meta` bloğu ve yeni alanlar eklenmiştir.
Mimari sözleşme ve ölçülen kaynak gerçekleri [docs/data-platform.md](./docs/data-platform.md) dosyasındadır.

#### Şema (migration 020)

- Yeni tablolar: `market_indices`, `index_memberships`, `quotes`, `price_bars` (eski `price_data` yerine; kaynak anahtarda değil, sembol başına tek seri), `financial_facts`, `dividends`, `capital_increases`, `shareholders`, `analyst_targets`, `expected_disclosures`, `macro_series`, `fx_bulletins`, `data_snapshots`, `ingestion_runs`, `data_quality_checks`.
- `financial_statements` ve `financial_ratios` v2 biçimine geçti (kaynak, dönem `YYYY/MM`, tablo türü, sıralı `items_json`, yeniden ifade katsayısı; oranlarda `basis: ttm|annual`, `inputs_json` denetim izi). `companies` kimlik/katman kolonları kazandı (`isin`, `sector`, `industry`, `market_segment`, `kap_member_oid`, `free_float_pct`, `tracking_tier`, `listing_status`, `paid_in_capital`, …).
- İş kaydı: her worker işi `ingestion_runs` satırı yazar; `polling_state` satırları (`price`, `financials`) yeni işler tarafından güncellenmeye devam eder.

#### Veri kaynakları ve doğruluk (ölçülenler)

- **Evren:** Borsa İstanbul resmî bileşen dosyası + TradingView tarayıcı + KAP şirket sayfaları; 629 aktif hisse (100 çekirdek/BIST 100 + 529 evren), 86 endeks, 5.749 üyelik. XU100 üyeliği resmî dosya ile TradingView arasında 100/100, tüm endekslerde 592 bileşende sıfır fark. Halka açıklık oranı KAP/MKK'dan alınır (İş Yatırım ile ≤0,03 puan fark; TradingView 5,6 puana kadar sapıyordu). KOZAA/KOZAL borsa kodu değişimi (TRMET/TRALT) tespit edilip pasife alındı.
- **Kotasyon ve barlar:** TradingView tarayıcı tek istekte tüm evreni verir (15 dk gecikmeli, `delay_seconds: 900`); günlük barlar bölünme düzeltmeli TradingView serisidir. İş Yatırım `HG_KAPANIS` ile 566/566, Yahoo ile 576/576 birebir; tüm evrende 4.923 seansta sıfır uyumsuzluk. Eski `price_data` tablosundaki 6.421 barın 293'ü hatalıydı (seans ortasında yazılıp kapanış sayılan 10–14 Temmuz günleri, +21 eksik seans); yeniden yüklendi. Depo 634 sembol için 374.604 günlük bar taşır (çekirdek 5 yıl, evren 2 yıl). `HGDG_*` alanlarının temettü düzeltmeli olduğu, TradingView hacminin lot (Yahoo ile birebir), İş Yatırım `HG_HACIM`'in TL olduğu doğrulandı; TL ciro ve AOF İş Yatırım'dan alınır.
- **Değerleme özeti (hisse kartı):** pay adedi = ödenmiş sermaye (İş Yatırım OneEndeks `capital`, yoksa depodaki değer), piyasa değeri = son fiyat × pay adedi (TradingView'in hazine payı hariç sayısı BIMAS/EREGL/EKGYO/SASA'da PD'yi %1–2 şişiriyordu); PD/DD = PD / son çeyrek ana ortaklık özkaynağı (BIMAS 3,11 → 2,59, ASELS 6,95 → 5,67, GARAN 1,27 → 1,15; TradingView `price_book_ratio` yıl sonu özkaynağını kullanıyordu); lot ve TL hacim OneEndeks resmî değerleri (TradingView kapanış seansı işlemlerini kaçırıyor: SASA 20 mn lot); kotasyon zaman damgası kapanıştan sonra 18:10'da sabitlenir ve `session_state` eklenir. Grafik `warmup` parametresi (`?warmup=N`, en çok 300) depo öncelikli yolda desteklenir; günlük barlarda ciro/AOF geçmişi İş Yatırım'dan dolduruldu (çekirdek şirketlerde 2021'e kadar).
- **Finansal tablolar:** KAP finansal özet (ilk açıklanan, resmî) birincil; İş Yatırım MaliTablo çeyrekleri yalnızca KAP ile son iki ortak dönemde eşleştiğinde kullanılır ve IAS 29 yeniden ifade katsayısıyla (2025/12 0,8492, 2024/12 0,7640, 2023/12 0,6926) KAP bazına çevrilir. 24 şirkette toplam varlık/özkaynak/hasılat/net kâr KAP ile %0,000 fark. Banka/sigortacılarda İş Yatırım kapsam farkı nedeniyle yalnızca KAP dönemleri kullanılır. Pay adedi ödenmiş sermayeden alınır (TradingView KCHOL için 1,86 mr yerine doğrusu 2,54 mr).
- **Makro:** TCMB faiz/koridor sayfaları, TÜFE/ÜFE tabloları ve günlük kur XML'i (24 para birimi, 2 yıl arşiv) tam geçmişle depoda; borsapy ile 0 uyumsuzluk, USD/TRY bülteni ile TradingView kapanışı arasındaki fark ortalama −0,05 TL. EVDS3 isteğe bağlı (`MACRO_EVDS_API_KEY`).
- **IAS 29 ara dönem düzeltmesi:** İş Yatırım'ın önceki yıl ara dönem kolonları enflasyon muhasebesi uygulayan şirketlerde yeniden ifade edilmiş karşılaştırmalar taşıyor (BIMAS 2025/06 hasılat 409,3 mr vs KAP ilk açıklanan 309,8 mr); bu kolonlar artık kolon bazlı katsayıyla (bilanço dönem kârı / gelir tablosu ana ortaklık payı, şirketler arası medyanla teyit) ilk açıklanan baza çevrilir. Sonuç: TTM akımları %6–12 düşük, F/K %3–16 yüksek çıkıyordu; BIMAS TTM hasılatı 761,5 → 860,9 mr, AEFES F/K 13,19 → 10,78, FROTO 10,14 → 8,79; türetilmiş çeyreklerde negatif hasılat kalmadı; KCHOL "net kâr büyümesi %1.159" gibi mutlak değer üzerinden hesaplanan büyümeler düzeltildi (negatif bazda büyüme boş). Yıllık bazlı oranlar (banka/sigorta) bilanço kalemlerini en yeni dönemden alır (GARAN PD/DD 1,26 → 1,15). Sanayi dışı şirketlerde İş Yatırım kapsam farkı olduğunda yalnızca KAP dönemleri kullanılır.
- **TMS 29 tek çeyrek ve son 12 ay:** enflasyon muhasebesi uygulayan şirketlerde 2. ve 3. çeyrek artık şirketin kendi 3 aylık tutarı (önceki kümülatif tutar TÜFE ile çeyrek sonuna taşınarak çıkarılır; TÜİK aylık TÜFE makro deposundan). Düz fark önceki çeyreklerin enflasyon düzeltmesini sonraki çeyreğe yığıyordu: BIMAS 2026/Ç2 hasılatı 236,8 mr yerine KAP'taki 221,9 mr; TTM hasılat 860,9 → 822,7 mr (TradingView 823,0), ROE 16,62 → 16,11 (TradingView 16,11). 27 çekirdek TMS 29 şirketinde TTM hasılatı 26/27 TradingView ile %0,3 içinde (önce medyan %4,6 sapma). Tek çeyrek tablolarında `discrete_basis`, oranlarda `ttm_method` ve `inputs_json.ias29_quarter_factors` eklendi.
- **Referans:** temettü, sermaye artırımı, ortaklık yapısı (KAP/MKK ≥%5), hedef fiyat konsensüsü (hedeffiyat.com.tr), KAP beklenen bildirimler. hedeffiyat "kapsam yok" (0,00 ₺) durumu artık hedef olarak saklanmaz; İş Yatırım tarih damgalarının UTC gece yarısı olduğu tespit edilip eski temettü tarihlerindeki 1 günlük kayma düzeltildi.
- **Şirket adları:** KAP unvanında ASCII yazılan yabancı kelimeler (Grainturk, Granite, Carrier) ve sesli harfsiz kısaltmalar (MLP, BMS, DCT, TR) Türkçe küçük harf dönüşümünde bozulmuyor ("Graınturk", "Mlp" düzeltildi).
- **Kalite kontrolleri:** TCMB faiz serilerinin tazeliği son başarılı çekime göre (PPK faizi değiştirmediği sürece yeni gözlem gelmez), TÜİK serileri yayın gecikmesine göre değerlendirilir; hedef fiyat, F/K, PD/DD, TTM ve türetilmiş çeyrek kontrolleri TradingView ve KAP ile karşılaştırılır.

#### API

- Tüm veri yanıtlarında eklemeli `meta` bloğu; liste uçlarında `X-Data-*` başlıkları (CORS ile dışa açık).
- `GET /companies` çekirdek katmanı döner; `?tier=universe|all`, `?include_inactive=true` eklendi. `CompanyOut`, `PriceOut`, `FinancialStatementOut`, `FinancialRatioOut` yeni alanlar kazandı (hiçbir alan kaldırılmadı).
- Yeni: `GET /data/status`, `GET /data/quality`, `GET /data/quality/history`, `POST /admin/data/quality/run`, `POST /admin/data/refresh`, `POST /admin/financials/refresh`. `/macro/*` uçları depodan servis edilir (`/macro/calendar` değişmedi).
- `/recommendations` yanıtına `date` ve `source_code` eklendi.

#### Worker

- Yeni döngüler: `reference` (evren senkronu 07:30 + çekirdek şirket referans yenilemesi), `market` (seans içinde 60 sn kotasyon, 18:40 günlük bar, 20:00 İş Yatırım mutabakatı, arka plan geçmiş yükleme), `fundamentals` (çekirdek 72 saat / evren 14 gün, oranlar 19:00 sonrası), `macro` (10:00 ve 14:30 faiz, TÜİK yayın penceresi, 15:35 kur), `quality` (19:30 günlük kontrol + bakım). KAP trafiği tek kapıdan (`kap_get`/`kap_post`, ≥3 sn aralık, WAF sonrası 7 dk bekleme) geçer.
- Eski `polling_worker` yalnızca KAP'ı tarar; `price` ve `financials` yönetim "run once" uçları için kalır. Haber taraması çekirdek şirketlerle sınırlandı.

#### Geliştirme

- `docker-compose.dev.yml` overlay'i kaynakları konteynerlere bind-mount eder (`docker compose -f docker-compose.yml -f docker-compose.dev.yml up`), imaj yeniden derlemeden kod değişikliği çalışır.
- `tests/conftest.py` `pg_session` fixture'ı (gerçek PostgreSQL, süreç başına ayrı şema); canlı sağlayıcı testleri `tests/integration/`.

### KAP Haberleri (`/events`) baştan yazıldı

- **KAP veri hattı:** bildirimler artık KAP’ın genel listesinden (`POST /tr/api/disclosure/members/byCriteria`) döngü başına **tek istekle** alınır ve şirketlere hisse koduna göre dağıtılır. Şirket başına ~100 istek KAP’ın WAF’ına takılıyordu (tur başına 102 şirketin 100’ü “Server disconnected”); yeni tur 102 şirket için ~0,5 sn sürer, tarama aralığı 5 dk → 60 sn. Hata durumunda istek başına değil tur başına bir kez geri çekilir. Kesinti sonrası en fazla 7 gün geriye yakalar.
- **Gerçek başlıklar:** her bildirimin KAP özeti (“Tahsisli Sermaye Artırımı Kapsamında TTK 461 Raporu”), yayımlayan kurum, düzeltme ve ek dosya bilgisi saklanır; önceden yalnızca form adı (“Özel Durum Açıklaması (Genel)”) vardı. Geçmiş kayıtlar `scripts/backfill_kap_summaries.py` ile zenginleştirilir. Dedup anahtarları değişmedi (eski kayıtlarla birebir uyumlu).
- **Bildirim tam metni:** `GET /events/{id}/content` bildirimi ilk açılışta KAP’tan çekip başlık / alan / metin / tablo bloklarına çevirir (XBRL formları ve eski rapor formları) ve veritabanında önbelleğe alır; KAP’a ulaşılamazsa `503 upstream_unavailable`.
- **Kategoriler:** 7 yeni kategori (Pay Geri Alımı, Birleşme & Devralma, Pay Alım Satım, Borçlanma Aracı, Kredi Notu, Genel Kurul, Piyasa Duyurusu; migration 010). Sınıflandırma önce form adına, sonra KAP özetine bakar; “Diğer” oranı %89’dan belirgin şekilde düştü.
- **API:** `/events` çok şirketli bir bildirimi tek satır döndürür (aynı bildirim önceden 49 kez listelenebiliyordu; tüm hisseler `tickers` alanında), çoklu hisse filtresi (`ticker=THYAO,GARAN`), sıralama (`sort=newest|oldest|severity|ticker`) ve özette arama. Arama büyük/küçük harf ve Türkçe karakter duyarsızdır (“is bankasi” → “İş Bankası”). Yeni `GET /events/facets` filtre çubuğundaki sayıları verir (kategori, önem ve `ticker_facet` ile istenen hisseler; her eksen kendi filtresini yok sayar). `EventOut`’a `summary`, `tickers`, `company_name`, `publisher`, `category_code`, `is_correction`, `attachment_count` eklendi (geriye dönük uyumlu).
- **Sayfa:** gün gün gruplanan akış (Bugün / Dün / tarih), hisse–şirket önerili arama (`/` kısayolu), filtre çubuğu (aşağıda): TARİH (Bugün, Dün, Son 7/30 gün, Bu ay, Özel aralık), FİLTRELE (önem, kategori ve hisse, sayılarıyla), SIRALA (sıralama ve sayfa boyutu) ve takip listesi kısayolu; tüm durum URL’de, paylaşılabilir. Satırda saatin hemen yanında önem (“Yüksek” / “Orta”; rutin bildirimlerde boş, hisse kodları hizalı kalır), KAP özeti, şirket, form adı, yayımlayan kurum (Takasbank, Borsa İstanbul…), düzeltme ve ek dosya bilgisi. Detay panelinde bildirimin tam metni (alanlar, açıklamalar, tablolar), KAP bağlantısı, hisse sayfası, bağlantı kopyalama ve `j`/`k` ile önceki–sonraki bildirim. İlk sayfa dakikada bir kendini yeniler; KAP akışının canlı/gecikmeli durumu başlıkta. TR/EN/FR, açık/koyu tema.
- **Sınıflandırma düzeltmeleri:** devre kesici bildirimleri (“işlem sırasında … devre kesici devreye girmiştir”) artık işlem durdurma sayılıp “Yüksek” olmuyor; likidite sağlayıcılık / piyasa yapıcılık sözleşmeleri “Yeni İş” değil “Piyasa Duyurusu”.

### Filtre çubuğu (belif.tr düzeni)

- KAP Haberleri, Hisse Tarama ve Makro sayfasındaki ekonomik takvimin kutucuk kutucuk filtre alanları, belif.tr katalog sayfasındaki filtre çubuğuna çevrildi (ortak bileşen `dashboard/src/components/ui/filter-bar.tsx`): iki ince çizgi arasında tek çubuk; takvimde solda tek tıkla ulaşılan önem çipleri, sağda açılır menüler (KAP: TARİH, FİLTRELE ile önem, kategori ve hisse, SIRALA; Tarama: ENDEKS, SEKTÖR, TARAMALAR, KRİTERLER; takvim: TARİH ve durum, FİLTRELE ile ülke ve konu, SIRALA ile yön). Takvimin gün şeridi çubuğun altında aynen duruyor. Menünün kapalı hâli seçimi söyler (tek seçimde adı, fazlasında “N seçili”); ayrı “etkin filtre” çip şeridi kaldırıldı.
- FİLTRELE panelinde her eksen açılır bir alt başlık: yapışkan başlık, seçim sayısı, “Tümünü seç” (kısmi seçimde belirsiz hâl), her seçeneğin getireceği sonuç sayısı; sonuç getirmeyecek seçenek gizlenmez, sönük durur. İki eksenli panelde ikinci eksen başlığının altında katlı gelir ve panel ilk kaydırıldığında açılır. Alt şeritte panelin kendi Temizle’si ve “N … göster” düğmesi.
- Tek seçimli listeler (sıralama, tarih, endeks, sektör) fareyle seçilince kapanır, klavyeyle oklarla gezilirken açık kalır. Dışarı tıklamak ve Esc menüyü kapatır, odak menü başlığına döner; panel açıkken dışarıdaki bir bağlantıya/düğmeye ilk dokunuş yalnızca paneli kapatır. Açılan panel ekrana sığacak kadar sayfayı kaydırır; telefonda çipler kenardan kenara kayar, menüler iki sütun dizilir.

### Etkileşimli grafikler

- **Fiyat ve endeks grafikleri** (hisse Genel Bakış ve Teknik sayfaları, ana sayfadaki BIST 100) TradingView Lightweight Charts ile yeniden yazıldı (`dashboard/src/components/charts`): alan / çizgi / mum, hacim, SMA 20/50/200, Bollinger, RSI / MACD / Stokastik panelleri ve hissede XU100 ile yüzde getiri karşılaştırması. Sürükleyerek ölçüm (Shift + sürükle), ⌘/Ctrl + tekerlek ve sıkıştırmayla yakınlaştırma, sürükleyerek kaydırma, veri tablosu, PNG indirme ve tam ekran; seçimler tarayıcıda hatırlanır. Teknik sayfaya fiyat grafiği eklendi (mum, SMA 20/50, RSI ve MACD).
- **Klavye ve ekran okuyucu:** grafik Tab ile odaklanır; ←/→ çubuk çubuk gezer, Home/End ilk/son çubuğa gider, + / − yakınlaştırır, 0 sıfırlar, Esc ölçümü ya da tam ekranı kapatır. Her adım ekran okuyucuya duyurulur.
- **Doğruluk:** `/market/ticker/{t}/history` ve `/market/index/{s}` isteğe bağlı `warmup` parametresiyle dönemden önceki çubukları da döndürür (en fazla 300; verilmezse yanıt değişmez); hareketli ortalama ve RSI gibi göstergeler ilk görünen çubuktan itibaren doğrudur. Son çubuk canlı fiyatı izler, başlık ile grafik aynı fiyatı gösterir. Görünen aralığın en yüksek / en düşük etiketleri ve zaman ekseni etiketleri kenarda kesilmez.
- **Küçük grafikler** (`dashboard/src/components/charts/mini`): piyasa genişliği, al / nötr / sat oyları, ortaklık yapısı (ilk 4 ortak renkli, kalanlar gri), RSI / Stokastik / %B göstergeleri, finansal oran çubukları ve analist hedef fiyat aralığı; hepsinde fare, klavye ve dokunmayla açılan ipuçları.
- **Telefon:** dokunmatik ekranlarda hareket ipuçları (iki parmakla yakınlaştırma, yana kaydırma). Hareketli ortalamalar ve temettü tabloları 375 px ekranda sayfayı yana taşırıyordu; düzeltildi.

### Canlı ortam

- Uygulama [hisse-analizi.duckdns.org](https://hisse-analizi.duckdns.org) adresinde yayında: Oracle Cloud Always Free (Ampere A1) sunucusu, DuckDNS alan adı, Caddy ile Let's Encrypt sertifikası ve gece veritabanı yedeği.
- `deploy/setup-oracle.sh <alan-adı> [duckdns-token]`: boş bir Ubuntu sunucuya (Oracle Cloud Always Free Ampere A1 ile denendi) tek komutla kurulum. Docker, 80/443 için güvenlik duvarı (Oracle imajının `/etc/iptables/rules.v4` dosyasına yazılır, yeniden başlatmada korunur), İstanbul saat dilimi, `.env` (rastgele veritabanı şifresi ve `ADMIN_API_KEY`), prod yığını, seed, 5 dakikada bir DuckDNS güncellemesi ve her gece 04:30'da 14 gün saklanan veritabanı yedeği. Yeniden çalıştırılabilir; güncelleme için aynı komut.
- `ACME_EMAIL` kaldırıldı: Caddy sertifika hesabını iletişim adresi olmadan açar (Let's Encrypt süre dolum e-postası göndermiyor, yenileme otomatik).
- Worker konteyneri imajdaki API sağlık kontrolünü devralıp hep “unhealthy” görünüyordu; worker için kapatıldı.

### Dokümantasyon

- README yeniden yazıldı: canlı site bağlantısı, canlı siteden alınmış ekran görüntüleri (açık ve koyu tema; masaüstü ve telefon), güncellenmiş özellik ve veri kaynağı tabloları, mimari diyagramı, tek komutla sunucu kurulumu, teknolojiler ve proje yapısı. Veri kaynakları bölümündeki iki hata düzeltildi: nakit akışı İş Yatırım'dan gelir; `meta` bloğu yalnızca depo öncelikli uçlardadır.
- `PROJE_OZETI.md`: canlı sürüm bağlantısı, kurulum betiğiyle yayına alma adımları (ACME e-postası artık gerekmiyor), tarama şablonu sayısı (26).

### En çok yükselenler / düşenler → Hisse Tarama

- Ana sayfadaki piyasa genişliği kartında “En çok yükselenler” ve “En çok düşenler” başlıkları tıklanabilir (“Tümünü gör →”). Hisse Tarama, kartla aynı evrende (BIST 100) ilgili tarama seçili, Performans görünümünde ve günlük değişime göre sıralı açılır.
- TARAMALAR → Performans grubuna iki yeni tarama: **En çok yükselenler** (önceki kapanışın üzerindeki tüm hisseler, en çok yükselen başta) ve **En çok düşenler**. ±%5 eşikli “Günün yükselenleri / düşenleri” aynen duruyor; aynı alanı kullandıkları için birbirinin yerine geçerler.
- Kartın listeleri taramanın sıralama kuralını kullanır (iki ondalıklı değişim, eşitlikte piyasa değeri, sonra kod): ±%10 tavan/taban eşitliklerinde de kartın ilk beşi taramanın ilk beş satırıyla aynı sırada.

### Tek yasal uyarı

- Sitenin ilk açılışında bir kez “Yasal uyarı” penceresi çıkar: sitedeki hiçbir içerik yatırım tavsiyesi değildir; fiyatlar, grafikler, sinyaller ve analizler bilgilendirme amaçlıdır, veriler gecikmeli ya da hatalı olabilir. “Anladım” ya da Esc ile kapanır, seçim tarayıcıda hatırlanır (`hisse.legalNotice.v1`). Metin esaslı biçimde değişirse anahtarın sürümü artırılıp uyarı yeniden gösterilir. Sayfa altındaki “Yasal uyarı” bağlantısı pencereyi yeniden açar (`dashboard/src/components/layout/LegalNotice.tsx`).
- Kart ve satır altlarındaki tekrar eden “Yatırım tavsiyesi değildir” / “bilgilendirme amaçlıdır” notları kaldırıldı. Kaldırılan yerler: sayfa altı, hisse başlığındaki teknik sinyal açıklaması, finansal sağlık karnesi, analist önerileri, zaman dilimi sinyalleri, teknik özet, pivot seviyeleri ve Hisse Tarama kaynak satırı. Kaynak ve yöntem açıklamaları yerinde duruyor.
- “Fiyatlar gecikmeli olabilir” türü notlar da kaldırıldı; gecikme bilgisini yasal uyarı veriyor. Kaldırılan yerler: hisse başlığı, makro piyasa grafiğinin kaynak satırı, Hisse Tarama başlığındaki “Fiyatlar 15 dk gecikmeli”, Son fiyat sütununun ipucu, sektör karşılaştırması yöntem notu ve veri satırlarındaki (`DataMeta`) “15 dk gecikmeli” ibaresi. KAP akış durumundaki “Gecikmeli” (akışın kendisinin geride kalması) duruyor.
- Sayfa ve bölüm açıklama satırları kaldırıldı: KAP Haberleri (“… anlık akış”), Hisse Tarama, Makro Ekonomi sayfa açıklaması, makro bölüm açıklamaları (para politikası, enflasyon, piyasalar, ekonomik takvim, büyüme, dış denge), piyasa listesinin “Son fiyat ve günlük değişim — grafiği görmek için seçin” alt başlığı ve seçili enstrüman grafiğindeki dönem alt başlığı (“Son 6 ay”). Arama motoru açıklamaları (meta description) aynı kaldı.

### Kartlar yatırımcı için önem sırasında

Her sayfa yukarıdan aşağı yatırımcının ihtiyaç sırasıyla dizildi: özet ve hüküm kartları arkasındaki rakamlardan, temel analiz teknikten önce, tam finansal tablolar en sonda. Yan yana iki kartta soldaki (telefonda üstteki) daha önemli olandır.

- **Piyasa Özeti:** BIST 100 → takip listesi → piyasa genişliği ve en çok yükselen / düşenler → son KAP gelişmeleri. Geniş ekranda takip listesi ve piyasa genişliği grafiğin yanında sağ sütunda (uzun bir takip listesi grafiğin satırını uzatmaz); telefonda kartlar aynı sırayla alt alta.
- **Hisse sekmeleri:** Genel Bakış · Temel Analiz · Teknik Analiz · Kombine (temel analiz öne alındı).
- **Genel Bakış:** günlük işlem özeti ve grafik → şirket analiz karnesi ve analist görüşleri → KAP bildirimleri ve haberler → finansal oranlar ve zaman dilimlerine göre sinyaller → temettü geçmişi ve finansal rapor takvimi → finansal tablolar.
- **Temel Analiz:** karne ve altında finansal oranlar | analist görüşleri ve altında şirket profili (değerleme); iki sütun aynı çizgide biter → temettü geçmişi | ortaklık yapısı ve rapor takvimi → finansal tablolar.
- **Teknik Analiz:** teknik özet → grafik → hareketli ortalamalar ve zaman dilimlerine göre sinyaller → göstergeler → pivot seviyeleri.
- **Kombine:** temel analiz sütunu solda (karne, analist görüşleri, oranlar, şirket profili, ortaklık), teknik sütun sağda (teknik özet, sinyaller, göstergeler, pivot); dar ekranda temel sütun önce gelir.
- **Makro Ekonomi:** para politikası → enflasyon → piyasalar → ekonomik takvim → büyüme ve istihdam → dış denge; bölüm menüsü ve sayfa açıklaması da bu sırada.
- **Haberler kartı** varsayılan olarak son 7 günü gösterir (48 saat hafta sonları ve orta ölçekli hisselerde çoğu zaman boştu, KAP kartının yanında boş bir kart kalıyordu); yanındaki KAP kartı gibi ilk 10 haberi listeler, “Tümünü göster (N)” hepsini açar.

## 1.0.0 — 22 Eylül 2026

İlk üretim sürümü: veri doğruluğu, güvenlik, performans ve işletim tarafı baştan sona gözden geçirildi.

### Kaldırılanlar

- AI analiz raporu kaldırıldı: hisse sayfasındaki kart, `/ai/status` ve `/ai/report/*` uç noktaları (SSE akışı dahil), gece rapor worker’ı ve `ai_reports` tablosu (migration 009).
- Haberlerin AI duygu/etki etiketlemesi kaldırıldı: haber kartındaki etiket ve gerekçe satırı, `/news/{ticker}` yanıtındaki `sentiment`/`impact`/`rationale` alanları, günlük AI bütçesi, `ai_usage` tablosu ve `news_items` etiket kolonları (migration 011). Haberler Google News’ten toplanmaya devam eder.
- Proje artık hiçbir LLM sağlayıcısı kullanmıyor: `anthropic` ve `google-genai` bağımlılıkları ile `AI_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `ANTHROPIC_API_KEY`, `AI_CLASSIFIER_MODEL`, `AI_DAILY_BUDGET_USD`, `AI_NEWS_CLASSIFY_ENABLED`, `RATE_LIMIT_AI`, `AI_REPORT_*` ve `AI_NIGHTLY_BATCH_*` ayarları kalktı (`.env`’de kalmaları zararsızdır, yok sayılır).

### Veri doğruluğu

- Banka finansal tablolarında sunum birimi yalnızca ilk kolondan okunuyordu; 2026/06 rakamları 1000 kat küçük görünüyordu. Birim artık her kolon için ayrı okunur. GARAN’ın KAP eşleşmesi (“GARAN TGB”) düzeltildi.
- Canlı oranlar son 12 ay (TTM) üzerinden, en güncel çeyreğe kadar hesaplanır. FAVÖK = esas faaliyet kârı + amortisman (bankalarda boş). Veritabanındaki tarihsel oranlar aynı fonksiyonla hesaplanır (`compute_financial_ratios`).
- Hareketli ortalamalar her periyot için ayrı hesaplanır (önceden hepsi aynı değeri gösteriyordu, golden cross hiç tetiklenmiyordu). AL/SAT/NÖTR özeti TradingView’un resmî puanını kullanır.
- Grafik periyotları gerçek zaman penceresine kırpılır (1 yıllık grafik ~17 ayı kapsıyordu); 52 haftalık en yüksek/düşük, önceki kapanış ve günlük değişim düzeltildi. Pivot uç noktası artık hata vermiyor.
- Polling worker’ı günün bitmemiş barını kapanış olarak kaydetmiyor.
- Haber eşleştirmesi şirket adına göre filtrelenir (ör. “Mescid-i Aksa” artık AKSA haberi sayılmıyor); takip parametreleri temizlenir, aynı başlık tekrar kaydedilmez.
- KAP bildirimleri hisse koduna tam eşleşmeyle bağlanır; birden çok şirketi ilgilendiren bildirim her şirket için kaydedilir.
- Olay önem sınıflandırması yeniden yazıldı: rutin formlar “Bilgi”, genel ÖDA “Takip”, sermaye artırımı/temettü/geri alım/finansal rapor gibi önemli olaylar “Yüksek”.
- Şirket adları KAP resmi unvanlarından alınır; kısa adlarda Türkçe karakterler geri getirildi (ör. “Eczacibasi Ilac” → “Eczacıbaşı İlaç”).
- F/K ve PD/DD sayfanın her yerinde aynı kaynaktan (TradingView, konsolide TTM) gösterilir.

### Güvenlik

- Next.js 16.3.5’e yükseltildi (kritik RCE açığı); `npm audit` 0 açık.
- Yönetim anahtarı sabit zamanlı karşılaştırılır; production’da eksik/kısa anahtar, varsayılan veritabanı parolası veya `*` CORS ile uygulama başlamaz. `/notifications` ve `/outbox` yönetim anahtarı ister.
- Proxy arkasında her istemci kendi oran sınırı kovasını kullanır (`TRUSTED_PROXIES`, `TRUSTED_PROXY_HOPS`); site geneli varsayılan sınır (300/dk) devrede. İç hata metinleri istemciye gösterilmez; tüm hatalar Türkçe JSON döner ve `X-Request-ID` taşır.
- Next.js tarafında CSP ve production’da HSTS; proxy çerez/yetki başlıklarını backend’e iletmez, yönetim yollarını dışarı açmaz.

### Performans ve dayanıklılık

- Soğuk yanıt süreleri 7–18 sn’den çoğunlukla 0,2–2 sn’ye indi (tek TradingView taraması, paylaşılan in-flight istekler, doğru TTL’ler).
- Polling worker: advisory lock gerçekten çalışıyor, kaynak başına ayrı döngü, jitter’lı geri çekilme, SIGTERM’de temiz kapanış. KAP varsayılan tarama aralığı 5 dakika; KAP akışı tur başına bir kez indirilir.
- Bildirim outbox’ı en fazla `OUTBOX_MAX_ATTEMPTS` kez dener, eski olayları atlar, çift e-posta göndermez.

### Arayüz

- Ana sayfa bileşenlere ayrıldı; sistem sayaçları yerine piyasa genişliği ve günün en çok yükselen/düşen hisseleri gösteriliyor.
- Hisse sayfaları (Genel/Teknik/Temel/Kombine) ortak başlık ve sekmelerle birleşti; sayfa anında açılır, bölümler kendi iskeletleriyle yüklenir. Başlık günlük değişimi gösterir.
- Finansal tablolar dönem, birim ve kümülatif/çeyreklik etiketiyle; analiz karnesi “Nasıl hesaplandı?” açıklamasıyla.
- Olaylar sayfası sunucu tarafı filtre ve sayfalama; tarama ve makro sayfaları yenilendi; filtreler URL’de saklanır.
- Mobil çekmece menü, erişilebilir arama, çerezle kalıcı dil (TR/EN/FR), karanlık/açık tema, yükseliş/düşüş renkleri tek yerden (`--up`/`--down`).
- Ekonomik takvimde önem ve ülke filtresi; Türkçe kısaltmalarda bin basamağı “B” yerine “bin” (milyar ile karışmasın diye).

### Altyapı

- `docker-compose.yml` migration’ları otomatik çalıştırır (`migrate` servisi); `docker-compose.prod.yml` Caddy ile otomatik HTTPS, yalnızca 80/443 dışarı açık, kaynak ve log sınırları.
- `scripts/backup.sh` / `scripts/restore.sh`; `alembic` artık `DATABASE_URL_SYNC` kullanır (yerel geliştirmede de çalışır). Yeni migration’lar: 005 (sorgu indeksleri), 006 (bildirimler şirket başına), 007 (KAP aralığı), 008 (AI harcama kaydı), 009 (`ai_reports` kaldırıldı), 011 (`ai_usage` ve haber etiketleri kaldırıldı).
- CI: mypy, TypeScript kontrolü, migration gidiş-dönüş testi ve iki Docker imajının derlenmesi eklendi.
- Testler 88’den 589’a çıktı; mypy 99 hatadan 0’a indi.

### Bağımsız gözden geçirme sonrası düzeltmeler

- Grafiklerde dönem değişimi pencereden önceki son kapanıştan ölçülür (YTD önceki yıl sonundan). 5 yıllık grafik tam aralıkla başlar; 1 TL altı hisseler taramadan düşmez.
- Çeyreklik nakit akışında dönem sonu nakit ve döviz pozisyonu gibi anlık kalemler artık farkla hesaplanmaz; zarar eden şirketler karnede değerlemeden yüksek puan almaz.
- Tarihler izleyicinin saat diliminden bağımsız gösterilir; canlı fiyat güncellemesi kapanış seansını (18:10) kapsar.
- Proxy: parçalı yüklemelerde 1 MB sınırı uygulanır, API dokümantasyonu dışarı kapalı. Caddy HSTS başlığı doğru uygulanır; production migration’ı yapılandırma kontrolünü geçer; yarım kalan geri yükleme hata verir.
- CI action’ları Node 24 sürümlerine yükseltildi.

### Önceki hazırlık (11 Ağustos 2026)

- KAP finansal tablo parser’ı, dönem/sunum birimi metadata’sı ve canlı oran hesaplamaları düzeltildi.
- Screener, scanner ve sembol arama güncel BIST veri sözleşmesine uyarlandı.
- Finansal tablolar, temettü, hedef fiyat, ortaklık, kazanç takvimi ve teknik sinyal ekranlarındaki veri eşlemeleri düzeltildi.
- Makro, piyasa ve temel veri kalite testleri eklendi; upstream hataların boş veri gibi gösterilmesi engellendi.
- Next.js hata durumları ve aynı-origin API proxy’si tamamlandı.
- Repo tek README ve tek CI akışına indirildi; legacy arayüz, tekrar eden belgeler ve kullanılmayan kod kaldırıldı.
- Docker build context’i küçültüldü ve backend image’ı non-root kullanıcıya geçirildi.

## 0.8.0 — 12 Temmuz 2026

- Google News RSS ile hisse bazlı haber toplama eklendi.
- Haberler için AI duygu/etki sınıflandırması ve `news_items` migration’ı eklendi.
- Hisse sayfasına 48 saatlik haber bölümü eklendi.
- Haberler AI analiz snapshot’ına dâhil edildi.

## 0.7.0 — 12 Temmuz 2026

- AI sağlayıcısı Gemini veya Anthropic olarak seçilebilir hâle getirildi.
- Rapor girdisine fiyat, teknik, temel, KAP ve makro veriler eklendi.
- İçerik hash’i, günlük bütçe sınırı ve kanıta dayalı rapor formatı eklendi.

## 0.6.0 — 11 Temmuz 2026

- Cache’li AI hisse raporu ve SSE streaming endpoint’leri eklendi.
- `ai_reports` migration’ı ve gece rapor worker’ı eklendi.
- AI anahtarı olmayan kurulumların diğer özellikleri etkilememesi sağlandı.

## 0.5.1 — 10 Temmuz 2026

- Grafik periyotları, TCMB politika faizi, snapshot, endeks ve canlı oran veri eşlemeleri düzeltildi.
- Frontend API hataları görünür hâle getirildi ve API base URL merkezileştirildi.
- BIST 100 seed, sınırlı cache ve thread pool eklendi.
- Admin backfill parametreleri çalışır hâle getirildi.

## 0.5.0 — 21 Mart 2026

- Admin API key, CORS allowlist ve rate limiting eklendi.
- Worker API prosesinden ayrıldı.
- PostgreSQL atomik upsert, advisory lock, outbox claim ve bildirim idempotency kontrolleri eklendi.
- Production config doğrulaması ve UTC zaman standardı eklendi.

## 0.4.0 — 20 Mart 2026

- Next.js dashboard ve Docker Compose frontend servisi eklendi.
- Uygulama genel BIST analiz platformuna dönüştürüldü.

## 0.3.0 — 20 Mart 2026

- Finansal tabloların veritabanına yazılması ve sekiz finansal oran eklendi.
- Olay sınıflandırması ve ilk tam Alembic şeması eklendi.

## 0.2.0 — 15 Mart 2026

- Çoklu hisse desteği, teknik/temel/makro endpoint’leri ve tarama araçları eklendi.

## 0.1.0 — 14 Mart 2026

- FastAPI, PostgreSQL, KAP/fiyat worker’ı ve bildirim altyapısıyla ilk sürüm oluşturuldu.
