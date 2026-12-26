# iOS uygulamasını App Store'a gönderme

Son kontrol: 26 Aralık 2026. Uygulama `mobile/` klasöründe, Expo SDK 58 ile yazıldı.
Apple ve Expo kuralları değişebildiği için göndermeden önce ilgili bağlantılara bir kez daha bakın.

## 1. Depoda hazır olanlar

| Konu | Durum |
| --- | --- |
| Simge | `mobile/assets/icon.png` (açık), `icon-dark.png` (koyu), `icon-tinted.png` (renklendirilmiş). 1024×1024, sitedeki H işaretinden üretildi. |
| Açılış ekranı | `splash-icon.png` ve `splash-icon-dark.png`. Zemin renkleri uygulamanın açık ve koyu zeminiyle aynı. |
| Derleme profilleri | `mobile/eas.json`: `development` (simülatör), `preview` (kayıtlı cihazlar), `production` (App Store). |
| Şifreleme beyanı | `usesNonExemptEncryption: false`. |
| Gizlilik bildirimi | `app.json` içindeki `privacyManifests`, 4. bölümdeki yanıtlarla aynı. |
| İzin metinleri | Yok. Uygulama kamera, konum, fotoğraf, rehber veya bildirim izni istemiyor. |
| Gizlilik bağlantısı | Piyasa ekranı > dişli simgesi (Ayarlar) > **Gizlilik**. Sitedeki `/gizlilik` sayfasını tarayıcıda açar (İnceleme Kuralı 5.1.1). Sayfada iOS uygulaması için ayrı bir bölüm var. |
| Otomatik kontrol | `node scripts/verify-ios-readiness.mjs` simge, `eas.json` ve güvenlik ayarlarını denetler. |

### Sürüm numarası kuralı

- `version` (mağazada görünen numara) elle değişir: `mobile/app.json` ve `mobile/package.json` birlikte güncellenir. Şu an `0.1.0`. İlk mağaza sürümünden önce `1.0.0` yapılması önerilir.
- Derleme numarasını EAS tutar ve her `production` derlemesinde bir artırır. `app.json` içindeki `buildNumber: "1"` yalnızca başlangıç değeridir, elle artırmayın.

## 2. Göndermeden önce kapanması gereken eksikler

Bunlar kapanmadan incelemeye göndermeyin.

1. **Asistan için izin istenmiyor.** Asistana yazılan soru ve takip listesindeki hisse kodları NVIDIA'ya gider. Apple, kişisel verinin üçüncü taraf bir yapay zekâ hizmetiyle paylaşılacağının açıkça söylenmesini ve önceden izin alınmasını istiyor ([İnceleme Kuralı 5.1.2(i)](https://developer.apple.com/app-store/review/guidelines/#data-use-and-sharing)). Asistan ekranında NVIDIA'nın adı geçmiyor ve izin sorulmuyor. İlk sorudan önce bir onay ekranı eklenmeli.
2. **Gizlilik sayfası canlıda açılmalı.** Uygulamadaki bağlantı ve App Store Connect kaydı `https://hisse-analizi.duckdns.org/gizlilik` adresini kullanıyor. Göndermeden önce sayfanın canlıda, iOS bölümüyle birlikte açıldığını kontrol edin.
3. **Destek adresi yok.** App Store Connect bir destek sayfası ister ve bu sayfada size ulaşılabilecek gerçek bir iletişim bilgisi olmalı. Hangi e-postanın yayımlanacağına siz karar verin.
4. **Veri kullanım hakkı.** Uygulama Borsa İstanbul fiyatları, KAP bildirimleri, TradingView teknik derecelendirmesi ve İş Yatırım önerileri gösteriyor. App Store Connect üçüncü taraf içeriği gösterip göstermediğinizi ve buna hakkınız olup olmadığını sorar. Doğru yanıt "gösteriyor"; hakkınız olduğunu onaylamadan önce kaynakların koşullarını doğrulayın.
5. **AL / SAT önerileri.** Tarama ekranında "AL önerisi" ve "SAT önerisi" adlı hazır taramalar var. Bunlar İş Yatırım'ın önerileri, uygulamanın değil. "Yatırım tavsiyesi değildir" notu tek başına yetmeyebilir; SPK kuralları açısından bir uzmana danışın.
6. **`hisseanalizi.com` size ait mi?** `app.json` ve bağlantı kodu bu alan adını uygulamanın adresi sayıyor. 26 Aralık 2026'da bu adreste kripto ve borsa yazıları yayımlayan başka bir site açılıyordu. Sizin değilse üç yerden çıkarılmalı: `associatedDomains`, `mobile/lib/externalLinking.ts` ve testleri.

## 3. Yalnızca sizin yapabileceğiniz adımlar

### 3.1 Hesaplar

1. [Apple Developer Program](https://developer.apple.com/programs/enroll/) üyeliği açın. Yıllık ücretlidir. Bireysel üyelikte mağazada satıcı olarak adınız ve soyadınız görünür. Şirket üyeliği için D-U-N-S numarası gerekir.
2. [expo.dev](https://expo.dev/signup) hesabı açın.
3. App Store Connect'te **Business** bölümündeki sözleşmeleri kabul edin. AB ülkelerinde yayımlayacaksanız "trader" durumunuzu da bildirmeniz gerekir.

### 3.2 Projeyi EAS'e bağlama

```bash
npm install --global eas-cli
eas login
cd mobile
npm ci
eas init
```

`eas init`, `app.json` içine proje kimliğini yazar. Bu değişikliği depoya işleyin. Kimlik gizli değildir.

### 3.3 Deneme

```bash
# Simülatör. Apple üyeliği gerekmez.
eas build --platform ios --profile development
npx expo start

# Kendi iPhone'unuz. Üyelik gerekir, önce cihaz kaydedilir.
eas device:create
eas build --platform ios --profile preview
```

`development` derlemesi kodu bilgisayarınızda çalışan `expo start` komutundan alır. `preview` tek başına çalışır; açılış ekranını onunla kontrol edin.

### 3.4 App Store Connect kaydı

[App Store Connect](https://appstoreconnect.apple.com/apps) > **Apps** > **+** > **New App**:

| Alan | Değer |
| --- | --- |
| Platform | iOS |
| Name | 5. bölümdeki ad. Mağazada aynı ad varsa kayıt sırasında uyarır. |
| Primary Language | Turkish |
| Bundle ID | `com.hisseanalizi.app`. İlk derlemeden sonra değiştirilemez, 2. bölümün 6. maddesini önce çözün. |
| SKU | Kendi seçeceğiniz bir kod, örneğin `hisse-analizi-ios`. Mağazada görünmez. |

### 3.5 Derleme ve yükleme

```bash
eas build --platform ios --profile production
eas submit --platform ios --profile production
```

İlk seferde Apple hesabınızla giriş yapmanızı ister; sertifikayı ve profili EAS oluşturur. Yükleme önce TestFlight'a düşer. Mağazaya göndermeden önce uygulamayı TestFlight'tan gerçek bir iPhone'da deneyin.

### 3.6 Ekran görüntüleri

- En az bir, en çok on görüntü. PNG veya JPEG, saydamlık olmadan.
- iPhone: 1320×2868 piksel (büyük ekranlı Pro Max boyutu) yeterli; Apple diğer iPhone boyutlarına kendisi uyarlar.
- iPad: `supportsTablet: true` olduğu için 13 inç iPad görüntüsü de zorunlu. Ekranlar iPad için ayrıca düzenlenmedi. İlk sürümü yalnızca iPhone için çıkarmak isterseniz bu değeri `false` yapın. iPad desteği yayımlandıktan sonra geri alınamadığı için kararı ilk gönderimden önce verin.
- iPhone Duo: iOS 27.1 SDK'sı ile derlenen uygulamalar için Nisan 2027'den itibaren zorunlu.
- Önerilen sıra: Piyasa, hisse sayfası (mum grafiği), hisse sayfası (Teknik), Tarama, KAP bildirimleri, Kavram Atlası, Makroekonomi.
- Görüntüler yayımlanan sürümden alınmalı. Çizim araçları, bildirim ekranı veya widget gibi uygulamada olmayan özellikler gösterilmemeli.

Ölçülerin kaynağı: [Screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/).

### 3.7 Universal Link (isteğe bağlı)

Site bağlantılarının uygulamada açılması için `https://hisse-analizi.duckdns.org/.well-known/apple-app-site-association` dosyası gerekir. Şu an 404 dönüyor. Dosyada Team ID yazdığı için üyelikten sonra hazırlanabilir. Eksik olması incelemeyi engellemez; `hisseanalizi://` bağlantıları onsuz çalışır.

## 4. App Store Connect formlarının yanıtları

### Gizlilik (App Privacy)

Uygulama kodunun yaptığı:

- Üyelik, reklam, analiz aracı, ziyaret sayacı, hata bildirimi veya izleme yok.
- Tema ve ana sayfa düzeni telefonda kalır. Takip listesi de telefonda durur; yalnızca asistana soru sorulduğunda hisse kodları (en çok 40) soruyla birlikte gönderilir.
- İlk hisse sayfası ya da Alarmlar ekranı açıldığında rastgele bir anahtar üretilir ve telefonda saklanır. Sunucu, ilk not veya alarm kaydedildiğinde anahtarın özetini saklar.
- Notlar önce telefona yazılır, sonra sunucuya gönderilir ve orada şifrelenmeden durur. Alarmlar (hisse, koşul, eşik) sunucuda durur. İkisi de anahtarın özetine bağlıdır; kullanıcı silene kadar kalır.
- Asistana yazılan soru, aynı sohbetin son mesajları, açık hisse ve takip listesi sunucu üzerinden NVIDIA'ya gider. Sunucu bu metni kaydetmez. NVIDIA'nın ne kadar sakladığı kendi koşullarına bağlıdır; göndermeden önce okuyun.
- Aranan metin önce telefondaki hisse listesinde bulunmaya çalışılır. Sonuç yoksa sunucuya gider ve orada bir iki gün saklanır. Kimin aradığı yazılmaz.
- Sunucu her isteğin IP adresini, zamanını ve adresini (örneğin hangi hisse) kayda yazar. Kayıt alanı dolunca en eskiler silinir.

Apple, isteği yanıtlamak için gerekenden uzun saklanan veriyi "toplanan veri" sayıyor. Bu yüzden yanıtlar:

| Soru | Yanıt |
| --- | --- |
| Do you or your third-party partners collect data from this app? | Yes |
| User Content > Other User Content (notlar, alarmlar, asistana yazılanlar) | Yes. App Functionality. Kimliğe bağlı. İzleme için kullanılmıyor. |
| Identifiers > Device ID (rastgele anahtarın özeti) | Yes. App Functionality. Kimliğe bağlı. İzleme için kullanılmıyor. |
| Search History | Yes. App Functionality. Kimliğe bağlı değil. İzleme için kullanılmıyor. |
| Diagnostics > Other Diagnostic Data (IP adresli sunucu kaydı) | Yes. App Functionality. Kimliğe bağlı değil. İzleme için kullanılmıyor. |
| Diğer bütün türler | No |
| Privacy Policy URL | `https://hisse-analizi.duckdns.org/gizlilik` |

Notlar ve alarmlar için "kimliğe bağlı" seçildi, çünkü Apple bir cihaz kimliğine bağlı veriyi de böyle sayıyor. Anahtarın içinde ad veya iletişim bilgisi yok ve anahtar başka uygulamalarla paylaşılmıyor.

IP satırı bir yorum içeriyor: Apple, IP adresinin kullanım amacına göre beyan edilmesini istiyor. Burada istek sınırlama ve hata inceleme için kullanılıyor ve bir hesaba bağlanmıyor. IP'yi başka bir amaçla kullanırsanız yanıt değişir.

Notlar ve alarmlar sunucuda durduğu sürece "Data Not Collected" etiketi seçilemez. Yanıt değişirse `app.json` içindeki `NSPrivacyCollectedDataTypes` listesini ve sitedeki `/gizlilik` sayfasını da değiştirin.

### Gerekçe isteyen sistem çağrıları (Required Reason API)

`app.json`, uygulamanın kullandığı üç grubu bildiriyor. Uygulama kodu bunları doğrudan çağırmaz; React Native, AsyncStorage ve Expo paketleri çağırır.

| Grup | Gerekçe | Neden |
| --- | --- | --- |
| UserDefaults | `CA92.1` | Uygulamanın kendi ayarları (React Native, expo-constants) |
| File Timestamp | `C617.1` | Uygulamanın kendi klasöründeki dosyalar (AsyncStorage, React Native) |
| System Boot Time | `35F9.1` | Uygulama içi süre ölçümü (React Native) |

`pod install`, paketlerin kendi bildirimlerindeki diğer gerekçeleri bu listeye ekler (örneğin Expo'nun dosya paketi için disk alanı). Yeni bir native paket eklerseniz oluşan `PrivacyInfo.xcprivacy` dosyasına yeniden bakın.

### Şifreleme (Export Compliance)

Uygulama yalnızca iOS'un kendi HTTPS bağlantısını kullanıyor, kendi şifreleme kodu yok. `app.json` bunu beyan ettiği için App Store Connect'in her derlemede sormaması gerekir. Sorarsa "None of the algorithms mentioned above" seçin.

### Yaş sınırı

Şiddet, cinsellik, kumar, mesajlaşma ve reklam yok: hepsine "None" veya "No". Notlar diğer kullanıcılara gösterilmez, bu yüzden kullanıcı içeriği sorusu da "No". Form yapay zekâ asistanı veya sohbet robotu olup olmadığını sorarsa "Yes" deyin. Kısıtsız web erişimi de "No"; KAP ve haber bağlantıları uygulamanın dışında, tarayıcıda açılır.

### Diğer

| Alan | Değer |
| --- | --- |
| Birincil kategori | Finance |
| Fiyat | Ücretsiz. Uygulama içi satın alma yok. |
| İnceleme için giriş bilgisi | Gerekmiyor (Sign-in required: No) |
| Copyright | Yıl ve hak sahibinin adı. Siz yazın. |

App Review Notes için metin:

> The app shows delayed Borsa Istanbul prices, company disclosures (KAP) and Turkish macroeconomic data for information only. Notes and price alerts are stored under a random key created on the device; alerts are listed inside the app and no push notifications are sent. The optional data assistant answers questions from the app's own data using an AI model hosted by NVIDIA, shows its sources and refuses buy/sell advice. The app has no account, no login, no trading, no brokerage connection and no payments. Nothing in the app is investment advice. The interface is in Turkish. Prices are delayed by 15 minutes; outside Istanbul trading hours they do not change.

Kural 3.2.1(viii), alım satım ve para yönetimi uygulamalarını finans kuruluşlarının göndermesini istiyor. Bu uygulama işlem yaptırmıyor; notta bunu açıkça söylemek yanlış anlaşılmayı azaltır ama onay garantisi değildir.

## 5. Mağaza metni taslağı

**Ad** (en çok 30 karakter): `Hisse Analizi`

Ad alınmışsa: `Hisse Analizi: BIST Takip`

**Alt başlık** (en çok 30 karakter): `Borsa, KAP ve makro veriler`

**Anahtar kelimeler** (en çok 100 bayt; Türkçe harfler iki bayt sayılır):

```text
bist,temettü,bilanço,teknik analiz,rsi,macd,enflasyon,faiz,döviz,endeks,tarama,takip,senet,kur
```

**Tanıtım metni** (en çok 170 karakter):

> BIST hisselerini, KAP bildirimlerini ve Türkiye'nin makro verilerini üyelik açmadan tek uygulamada izleyin. Fiyatlar 15 dakika gecikmelidir.

**Açıklama** (en çok 4000 karakter):

```text
Hisse Analizi, Borsa İstanbul'daki şirketleri incelemek için hazırlanmış bir bilgi uygulamasıdır. Üyelik gerekmez.

PİYASA
• BIST 100, diğer endeksler ve günün yükselen, düşen, en çok işlem gören hisseleri
• Bölümlerini sıralayıp gizleyebileceğiniz ana sayfa

HİSSE SAYFASI
• 1 günden tüm geçmişe kadar çizgi veya mum grafiği ve işlem hacmi
• SMA, EMA, Bollinger, RSI ve MACD göstergeleri
• Destek ve direnç seviyeleri, hareketli ortalamalar
• Finansal oranlar, finansal tablolar ve sektör karşılaştırması
• Şirket karnesi, temettü geçmişi, ortaklık yapısı, benzer şirketler ve şirket haberleri
• Hisse başına kişisel not

TARAMA
• F/K, PD/DD, temettü verimi, özkaynak kârlılığı, RSI ve başka ölçütlerle filtreleme
• Hazır taramalar

KAP BİLDİRİMLERİ
• Önem derecesine ve hisseye göre süzülebilen bildirim akışı
• Bildirimin aslını KAP sitesinde açma

ENDEKS, SEKTÖR VE HABERLER
• Endeks ve sektör sayfaları: medyan oranlar ve hisse listesi
• Son 7 güne kadar şirket haberleri

ALARMLAR
• Fiyat, günlük değişim ve KAP alarmları; çalan alarmlar uygulamadaki listede görünür
• Uygulama kapalıyken bildirim gönderilmez

VERİ ASİSTANI (DENEYSEL)
• Soruları uygulamanın verileriyle, kaynak göstererek yanıtlar
• Yanıtları NVIDIA'nın sunduğu bir yapay zekâ modeli yazar; hata içerebilir

KAVRAM ATLASI
• Oranların ve göstergelerin açıklamaları ve formülleri

MAKROEKONOMİ
• TCMB politika faizi, TÜFE ve ÜFE, döviz kurları ve tahvil getirileri
• Ekonomik takvim

TAKİP LİSTESİ
• En çok 40 hisse; sürükleyerek sıralama
• Liste telefonunuzda durur; yalnızca asistana soru sorduğunuzda gönderilir

Fiyatlar 15 dakika gecikmelidir. Veriler eksik veya hatalı olabilir.

Bu uygulama yatırım tavsiyesi vermez ve alım satım yaptırmaz. Gösterilen oranlar, sinyaller, analist görüşleri ve karne puanları yalnızca bilgi amaçlıdır. Yatırım kararlarınız için yetkili bir kuruluşa danışın.
```

### Metinde söz verilmeyecekler

Bunlar web sitesinde var veya planlanıyor, iOS uygulamasında yok: uygulama kapalıyken gelen bildirim, çizim araçları, grafik karşılaştırması, dolar bazlı grafik, CSV indirme, kavram rehberi, widget, Siri, cihazlar arası eşitleme (sitedeki not ve alarmlar uygulamaya gelmez), İngilizce ve Fransızca arayüz.

Asistan, sunucuda model anahtarı tanımlı değilse uygulamada görünmez. İnceleme sırasında açık olduğundan emin olun ya da asistan bölümünü metinden çıkarın.

## 6. Bildirim eklenirse

`expo-notifications` paketi kaldırıldı: uygulama kodu kullanmıyordu ve kurulu kaldıkça derlemeye push yetkisi (`aps-environment`) ekliyordu. Uzaktan bildirim eklendiğinde:

1. `npx expo install expo-notifications` çalıştırın ve paketi `app.json` içindeki `plugins` listesine ekleyin.
2. `eas.json` içindeki `promptToConfigurePushNotifications` satırını kaldırın.
3. `scripts/ios-release-contract.json` içinde `requireNotificationConfig` değerini `true` yapın; yayın kontrolü ayarı yeniden denetler.
4. Gizlilik sayfasına ve 4. bölüme Apple bildirim adresini (push token) ekleyin.
