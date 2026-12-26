# Hisse Analizi iOS uygulaması

Expo Router / React Native uygulaması. Canlı API verisini kullanır.

## Ekranlar

- **Sekmeler:** Piyasa, Takip, Tarama ve Takvim. Piyasa ekranındaki Keşfet bölümü diğer ekranları açar.
- **Hisse sayfası:** Genel, Teknik, Temel ve Analiz sekmeleri; çizgi veya mum grafiği ve işlem hacmi,
  analiz karnesi, benzer şirketler, KAP bildirimleri, haberler ve hisse notu.
- **Endeksler ve sektörler:** liste ve ayrıntı sayfaları, medyan oranlar, bileşen hisseler ve hazır taramalar.
- **Haberler:** son 24 saat, 3 gün veya 7 gün; aynı haberi veren diğer kaynaklar tek satırda toplanır.
- **Kavram Atlası:** kavram açıklamaları, formüller ve ilgili ekranlara bağlantılar.
- **Veri asistanı:** yanıtlar kaynaklarıyla gelir. Sunucuda model tanımlı değilse girişi görünmez.
- **Makro** ekranı ve hisse, şirket veya endeks araması.
- **Alarmlar:** fiyat, günlük değişim ve KAP alarmları. Alarmları sunucu denetler; çalanlar uygulamadaki
  Tetiklenenler listesinde görünür.

## Bilinen sınırlar

- **Uygulama kapalıyken bildirim gelmez.** Sunucu yalnızca tarayıcılara bildirim gönderir.
- Gizlilik metni sitededir (`/gizlilik`); Ayarlar'daki "Gizlilik" satırı onu tarayıcıda açar. Yeni bir veri saklanır veya
  gönderilirse o sayfayı, `app.json` içindeki `privacyManifests` bölümünü ve `docs/ios-yayin.md` dosyasını birlikte güncelleyin.
- Alarmlar ve notlar bu telefona özel bir anahtarla saklanır; internet sitesindeki alarm ve notlardan ayrıdır.
  Notlar önce telefona yazılır, bağlantı gelince sunucuya gönderilir.
- Çizim araçları, grafik karşılaştırması, dolar bazlı grafik ve CSV dışa aktarma yalnızca web sürümündedir.

## Web ile ortak kod

`metro.config.js`, `../dashboard/src` klasörünü Metro'ya açar. Uygulama oradaki saf modülleri `.ts` uzantısıyla
içe aktarır. Yalnızca `@/` içe aktarmaları tür (`import type`) olan modüller kullanılabilir.

## Geliştirme ve doğrulama

```bash
npm ci
npm run check
npx expo export --platform ios --output-dir dist
npx expo prebuild --platform ios --no-install
pod install --project-directory=ios
```

API adresi EXPO_PUBLIC_API_URL ile değiştirilebilir. Varsayılan üretim API adresidir.
Minimum iOS sürümü Expo'nun kullandığı sürüme bağlıdır. HTTPS bağlantılarının cihazda
çalışması için AASA ve imzalı uygulamanın Team ID/bundle ID eşleşmesi kurulmalıdır.
TestFlight dağıtımı için imzalı arşiv ve gerçek cihaz kabulü gerekir.

PDF'deki 11. iş olan QR eşleştirme, WidgetKit, yerel hatırlatıcılar ve Siri
next-step dalında geliştirilir.
