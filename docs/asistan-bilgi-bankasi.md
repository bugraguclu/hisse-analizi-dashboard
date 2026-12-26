# Asistan bilgi bankası

<!-- Bu dosya scripts/export_assistant_knowledge.py ile üretilir; elle düzenlemeyin. -->

138 konu, 330 örnek soru. Kaynak: `src/services/assistant/knowledge.json`.

Kullanıcı bu sorulardan birini (ya da benzerini) sorduğunda, altındaki açıklama modele hazır olarak verilir.
Güncel veri isteyen sorular (fiyat, oran, bildirim, haber) bu listede yoktur; onları asistan canlı veriden yanıtlar.

## Borsaya giriş (16 konu)

### 1. Borsa nedir?

- Borsa nedir?
- Borsa nasıl çalışır?
- Borsa İstanbul nedir?

> Borsa, şirket paylarının (hisselerin) ve başka yatırım araçlarının alınıp satıldığı düzenli pazardır. Bir semt pazarı gibi düşün: satıcı ve alıcı aynı yerde buluşur, fiyat da o an kimin ne kadara alıp satmak istediğine göre oluşur. Türkiye'deki borsa Borsa İstanbul'dur (BIST).

Kaynak sayfası: `/` · Kimlik: `borsa-nedir`

### 2. Hisse (pay) nedir?

- Hisse nedir?
- Hisse senedi ne demek?
- Hisse almak ne demek?

> Hisse, bir şirketin küçük bir parçasıdır. Bir hisse aldığında o şirketin ortaklarından biri olursun: şirket büyüyüp kâr ettikçe hissenin değeri artabilir ve kâr dağıtırsa pay alırsın (temettü). Şirket kötü giderse hissenin değeri düşer; yani kazanç da kayıp da mümkündür.

Kaynak sayfası: `/` · Kimlik: `hisse-nedir`

### 3. Hisse fiyatı nasıl oluşur, neden değişir?

- Hisse fiyatı nasıl belirlenir?
- Bir hisse neden yükselir ya da düşer?
- Fiyatı kim belirler?

> Fiyatı kimse tek başına belirlemez; alıcıların vermek istediği en yüksek fiyatla satıcıların istediği en düşük fiyat buluştuğunda işlem olur ve o fiyat ekrana yansır. Bir hisseyi almak isteyen çoğalırsa fiyat yükselir, satmak isteyen çoğalırsa düşer. Bu isteği şirketin kârı, haberler, faiz, kur ve genel piyasa havası etkiler.

Kaynak sayfası: `/` · Kimlik: `fiyat-nasil-olusur`

### 4. Borsada işlem yapmaya nasıl başlanır?

- Borsaya nasıl başlarım?
- Hisse nasıl alınır?
- Yatırım hesabı nasıl açılır?

> Hisse alıp satmak için bir banka ya da aracı kurumda yatırım hesabı açtırman gerekir; çoğu kurumda bu, mobil uygulamadan kimlik doğrulamasıyla yapılır. Hesaba para yatırdıktan sonra hisse kodunu (ör. THYAO) yazıp alış emri verirsin. Aldığın hisseler senin adına Merkezi Kayıt Kuruluşu'nda (MKK) saklanır. Hisse Analizi alım satım yaptırmaz; verileri ve hesaplamaları anlaman için vardır.

Kaynak sayfası: `/rehber` · Kimlik: `nasil-baslanir`

### 5. Aracı kurum nedir?

- Aracı kurum nedir?
- Banka mı aracı kurum mu?

> Aracı kurum, senin emirlerini borsaya ileten yetkili şirkettir; borsada doğrudan değil, onun üzerinden işlem yaparsın. Bankaların yatırım birimleri ve bağımsız aracı kurumlar SPK'dan yetki alır. Aralarındaki fark çoğunlukla komisyon oranı, uygulama kalitesi ve sundukları ek hizmetlerdir.

Kaynak sayfası: `/rehber` · Kimlik: `araci-kurum`

### 6. Hisse kodu (sembol) nedir?

- Hisse kodu nedir?
- THYAO gibi kısaltmalar ne demek?

> Borsadaki her hissenin 4-5 harflik kısa bir kodu vardır; işlem ekranlarında şirket adı yerine bu kod kullanılır. Örneğin Türk Hava Yolları THYAO, Garanti BBVA GARAN koduyla işlem görür. Hisse Analizi'nde arama kutusuna şirket adını ya da kodu yazarak hisseyi bulabilirsin.

Kaynak sayfası: `/` · Kimlik: `hisse-kodu`

### 7. Lot nedir?

- Lot nedir?
- 1 lot kaç hisse?

> Lot, hisse adedidir. Borsa İstanbul'da 1 lot = 1 adet hisse demektir. Fiyatı 50 TL olan bir hisseden 10 lot alırsan 500 TL ödersin (komisyon hariç).

Kaynak sayfası: `/rehber` · Kimlik: `lot`

### 8. Piyasa değeri nedir?

- Piyasa değeri nedir?
- Fiyatı düşük hisse ucuz mu demek?

> Piyasa değeri, bir şirketin borsadaki toplam fiyat etiketidir: hisse fiyatı × toplam hisse adedi. Hissesi 10 TL olup 1 milyar hissesi bulunan şirketin piyasa değeri 10 milyar TL'dir. Bu yüzden hisse fiyatının düşük olması şirketin küçük ya da ucuz olduğu anlamına gelmez; şirketleri karşılaştırırken fiyata değil piyasa değerine bakılır.

Kaynak sayfası: `/tarama` · Kimlik: `piyasa-degeri`

### 9. Halka açıklık oranı ve fiili dolaşım nedir?

- Halka açıklık oranı nedir?
- Fiili dolaşım ne demek?

> Halka açıklık oranı, şirket hisselerinin yüzde kaçının borsada serbestçe alınıp satılabildiğini gösterir; kalan kısım büyük ortakların elindedir. Fiili dolaşım da aynı fikri anlatır: gerçekten el değiştirebilen paylar. Oran düşükse az sayıda hisse dolaştığı için fiyat daha sert hareket edebilir.

Kaynak sayfası: `/tarama` · Kimlik: `halka-aciklik`

### 10. Yıldız Pazar, Ana Pazar, Alt Pazar ne demek?

- Yıldız Pazar ile Ana Pazar farkı nedir?
- Yakın İzleme Pazarı ne demek?

> Borsa İstanbul hisseleri büyüklük ve halka açık kısmın değerine göre pazarlara ayırır. Yıldız Pazar en büyük ve en çok işlem gören şirketleri, Ana Pazar orta büyüklüktekileri, Alt Pazar daha küçük şirketleri barındırır. Yakın İzleme Pazarı ise sorun yaşayan ya da şartları sağlayamayan şirketler içindir ve daha risklidir.

Kaynak sayfası: `/rehber` · Kimlik: `pazarlar`

### 11. Endeks nedir? BIST 100 ne anlama gelir?

- Endeks nedir?
- BIST 100 nedir?
- Borsa kaç puan ne demek?

> Endeks, bir grup hissenin ortalama gidişatını tek sayıyla gösteren göstergedir; sınıfın not ortalaması gibidir. BIST 100, Borsa İstanbul'un en büyük ve en çok işlem gören 100 şirketini izler; 'borsa bugün yükseldi' denirken genellikle BIST 100 kastedilir. Endekste büyük şirketlerin ağırlığı daha fazladır, bu yüzden endeks yükselirken bazı hisseler düşebilir.

Kaynak sayfası: `/endeks` · Kimlik: `endeks-nedir`

### 12. BIST 30, BIST 50 ve sektör endeksleri

- BIST 30 nedir?
- XBANK ne demek?
- Sektör endeksi nedir?

> BIST 30 en büyük 30, BIST 50 en büyük 50 şirketi izler; BIST 100'ün daha dar halleridir. Sektör endeksleri ise aynı işi yapan şirketleri toplar: örneğin XBANK bankaları, XUSIN sanayi şirketlerini gösterir. Bir sektörün borsaya göre nasıl gittiğini görmek için sektör endeksine bakılır.

Kaynak sayfası: `/endeks` · Kimlik: `bist30-bist50`

### 13. Sektör nedir, neden önemlidir?

- Sektör nedir?
- Şirketleri neden aynı sektörle karşılaştırırız?

> Sektör, aynı işi yapan şirketlerin grubudur: bankacılık, havacılık, perakende, enerji gibi. Aynı sektördeki şirketler benzer koşullardan etkilendiği için bir şirketin oranları en sağlıklı kendi sektörüyle karşılaştırılır. Bir bankanın F/K oranını bir teknoloji şirketininkiyle kıyaslamak yanıltıcı olur.

Kaynak sayfası: `/sektor` · Kimlik: `sektor-nedir`

### 14. Borsaya en az kaç parayla başlanır?

- Borsaya en az kaç parayla başlanır?
- Az parayla borsaya girilir mi?
- Borsa için ne kadar para lazım?

> Borsa İstanbul'da alt sınır yoktur: tek bir hisse (1 lot) alabilirsin. Fiyatı 20 TL olan bir hisseden bir tane almak için 20 TL ve küçük bir komisyon yeter. Bazı aracı kurumlar hesap açarken en düşük tutar ya da en düşük komisyon uygulayabilir. Küçük tutarla başlamak, gerçek parayla nasıl işlediğini düşük riskle görmeni sağlar.

Kaynak sayfası: `/rehber` · Kimlik: `kac-parayla`

### 15. Hisse ekranındaki sayılar ne demek? (son fiyat, değişim, önceki kapanış)

- Önceki kapanış ne demek?
- Günlük değişim yüzdesi neye göre hesaplanır?
- Açılış fiyatı ve kapanış fiyatı nedir?

> Son fiyat, hissenin en son el değiştirdiği fiyattır. Önceki kapanış, bir önceki işlem gününün bitiş fiyatıdır; günlük değişim yüzdesi son fiyatın buna göre ne kadar arttığını ya da azaldığını gösterir. Açılış günün ilk fiyatı, en yüksek ve en düşük ise gün içinde görülen uç fiyatlardır. Yeşil renk yükselişi, kırmızı düşüşü anlatır; internet sitesinde yükseliş ve düşüş renkleri mavi / turuncu seçildiyse mavi yükselişi, turuncu düşüşü gösterir.

Kaynak sayfası: `/` · Kimlik: `ekran-okuma`

### 16. 52 haftalık en yüksek ve en düşük ne demek?

- 52 haftalık en yüksek ne demek?
- Hisse zirvede ne demek?
- Tarihi zirve nedir?

> Hissenin son bir yılda (52 hafta) gördüğü en yüksek ve en düşük fiyattır. Bugünkü fiyatın bu aralığın neresinde olduğunu gösterir: zirveye mi yakın, dibe mi? Tek başına ucuz ya da pahalı demek değildir; fiyat zirvedeyken şirketin kârı da artmış olabilir. Bedelsiz ve temettü sonrası geçmiş fiyatlar düzeltilerek gösterilir.

Kaynak sayfası: `/tarama` · Kimlik: `52-hafta`

## Alım satım nasıl işler (16 konu)

### 17. Borsa kaçta açılır, kaçta kapanır?

- Borsa kaçta açılıyor?
- Borsa kaçta kapanıyor?
- Hafta sonu borsa açık mı?

> Borsa İstanbul pay piyasası hafta içi açıktır. Gün, 09:40-10:00 arasındaki açılış seansıyla başlar; asıl alım satım (sürekli işlem) 10:00-18:00 arasında yapılır ve gün, 18:00'den sonra birkaç dakika süren kapanış seansıyla biter. Hafta sonu ve resmi tatillerde borsa kapalıdır; arife günlerinde yarım gün çalışır.

Kaynak sayfası: `/rehber?konu=seans` · Kimlik: `seans-saatleri`

### 18. Emir nedir? Limit emir ve piyasa emri farkı

- Limit emir nedir?
- Piyasa emri ile limit emir farkı nedir?
- Emir nasıl verilir?

> Emir, 'şu hisseden şu kadar al ya da sat' talimatıdır. Limit emirde fiyatı sen söylersin: 'en fazla 50 TL'den al' dersin, fiyat oraya gelmezse emir bekler. Piyasa emrinde fiyat söylemezsin; emir o an tahtadaki en iyi fiyatlardan hemen gerçekleşir, ama fiyat beklediğinden farklı olabilir. Yeni başlayanlar için limit emir, ödeyeceğin fiyatı bildiğin için daha kontrollüdür.

Kaynak sayfası: `/rehber` · Kimlik: `emir-nedir`

### 19. Emir ne kadar geçerli kalır? (Günlük, KİE, iptale kadar)

- Emrim neden gerçekleşmedi?
- KİE ne demek?
- Günlük emir nedir?

> Günlük emir gün sonuna kadar bekler, gerçekleşmezse silinir. İptale kadar geçerli emir sen iptal edene (ya da belirlenen tarihe) kadar her gün yeniden bekler. 'Kalanı iptal et' (KİE) emrinde ise o an gerçekleşebilen kısım gerçekleşir, kalan kısım hemen iptal olur.

Kaynak sayfası: `/rehber` · Kimlik: `emir-suresi`

### 20. Zarar kes (stop-loss) emri nedir?

- Stop-loss nedir?
- Zarar kes emri nasıl çalışır?

> Zarar kes, 'fiyat şu seviyenin altına inerse sat' diye önceden verilen koşullu emirdir. Amaç, ekran başında olmasan bile kaybı belirlediğin sınırda durdurmaktır. Fiyat çok hızlı düşerse satış belirlediğin seviyeden biraz daha aşağıda gerçekleşebilir. Kâr al emri de aynı mantığın yukarı yönlüsüdür.

Kaynak sayfası: `/alarmlar` · Kimlik: `zarar-kes`

### 21. Derinlik ve kademe nedir?

- Derinlik nedir?
- Kademe analizi ne demek?

> Derinlik, bir hisse için bekleyen alış ve satış emirlerinin fiyat fiyat listesidir: hangi fiyattan kaç lot alıcı, hangi fiyattan kaç lot satıcı var görürsün. Her fiyat basamağına kademe denir. Derinlik, büyük bir emrin fiyatı ne kadar oynatabileceğini anlamaya yarar.

Kaynak sayfası: `/rehber` · Kimlik: `derinlik`

### 22. Alış-satış farkı (spread) ve fiyat adımı nedir?

- Alış ve satış fiyatı neden farklı?
- Spread nedir?

> Ekranda iki fiyat görürsün: alıcıların verdiği en yüksek fiyat (alış) ve satıcıların istediği en düşük fiyat (satış). Aradaki farka spread denir. Çok işlem gören hisselerde bu fark küçüktür; az işlem gören hisselerde büyür ve al-sat yaparken gizli bir maliyet olur. Fiyat adımı ise fiyatın değişebileceği en küçük basamaktır.

Kaynak sayfası: `/rehber` · Kimlik: `alis-satis-farki`

### 23. İşlem hacmi ve likidite nedir?

- İşlem hacmi nedir?
- Likidite ne demek?
- Sığ hisse ne demek?

> İşlem hacmi, bir hissede gün içinde el değiştiren toplam tutardır (ya da adet). Hacim yüksekse hisse likittir: istediğin zaman, fiyatı fazla oynatmadan alıp satabilirsin. Hacmi düşük hisselerde alıcı ya da satıcı bulmak zorlaşır ve fiyat küçük emirlerle bile sert hareket edebilir.

Kaynak sayfası: `/tarama` · Kimlik: `hacim`

### 24. Tavan ve taban nedir?

- Tavan ne demek?
- Hisse taban oldu ne demek?
- Bir hisse günde en fazla yüzde kaç yükselir?

> Bir hissenin fiyatı bir günde sınırsız değişemez. Genel kural olarak fiyat, önceki günün kapanışına göre en fazla yüzde 10 yükselebilir (tavan) ya da yüzde 10 düşebilir (taban). Hisse tavandaysa satıcı yok denecek kadar azdır, tabandaysa alıcı yoktur; bu durumda emrin sırada bekler. Borsa İstanbul olağanüstü dönemlerde bu sınırları değiştirebilir.

Kaynak sayfası: `/rehber` · Kimlik: `tavan-taban`

### 25. Devre kesici nedir?

- Devre kesici nedir?
- Hissede işlemler neden durdu?

> Devre kesici, fiyat kısa sürede çok sert hareket ettiğinde işlemlerin kısa bir süre durdurulmasıdır; amaç herkesin sakinleşip haberi değerlendirmesine zaman tanımaktır. Tek bir hissede çalışabileceği gibi, endeks sert düştüğünde tüm piyasada da devreye girebilir. Ara bittikten sonra işlemler yeniden başlar.

Kaynak sayfası: `/rehber` · Kimlik: `devre-kesici`

### 26. Takas ve T+2 ne demek?

- Takas nedir?
- T+2 ne demek?
- Sattığım hissenin parası ne zaman hesabıma geçer?

> Takas, alım satımın arka planda kesinleşmesidir: hisse alıcıya, para satıcıya geçer. Borsa İstanbul'da bu iki iş günü sonra tamamlanır; buna T+2 denir. Pazartesi sattığın hissenin parasını çarşamba günü hesabından çekebilirsin. Çoğu aracı kurum bu parayla aynı gün yeniden hisse almana izin verir.

Kaynak sayfası: `/rehber` · Kimlik: `takas`

### 27. Açığa satış nedir?

- Açığa satış nedir?
- Açığa satış yasağı ne demek?

> Açığa satış, elinde olmayan bir hisseyi ödünç alıp satmak ve sonra geri alıp iade etmektir. Fiyatın düşeceğini düşünen kişi önce pahalıya satıp sonra ucuza almayı umar. Fiyat yükselirse zarar eder ve bu zarar teorik olarak sınırsızdır; bu yüzden deneyimli yatırımcılar için bir araçtır. SPK bazı dönemlerde açığa satışı sınırlayabilir ya da yasaklayabilir.

Kaynak sayfası: `/rehber` · Kimlik: `aciga-satis`

### 28. Kredili işlem nedir?

- Kredili işlem nedir?
- Kaldıraç ne demek?

> Kredili işlem, aracı kurumdan borç alarak kendi paranla alabileceğinden daha fazla hisse almaktır. Hisse yükselirse kazancın büyür, düşerse kaybın da aynı oranda büyür; üstüne faiz ödersin. Hisse fazla düşerse kurum senden ek para ister ya da hisseni satabilir. Riski yüksek olduğu için yeni başlayanların dikkatle yaklaşması gereken bir işlemdir.

Kaynak sayfası: `/rehber` · Kimlik: `kredili-islem`

### 29. Aldığım hisseyi aynı gün satabilir miyim?

- Aldığım hisseyi aynı gün satabilir miyim?
- Hisseyi alır almaz satabilir miyim?

> Evet. Aldığın hisseyi aynı gün, hatta birkaç dakika sonra satabilirsin; takasın iki gün sonra tamamlanması buna engel değildir. Sattığın hissenin parasıyla da çoğu aracı kurumda aynı gün yeni alım yapabilirsin. İstisna, brüt takas tedbiri uygulanan hisselerdir: onlarda satıştan gelen para aynı gün başka alımda kullanılamaz.

Kaynak sayfası: `/rehber` · Kimlik: `ayni-gun-satis`

### 30. Ağırlıklı ortalama fiyat (AOF) nedir?

- AOF nedir?
- Ağırlıklı ortalama fiyat ne demek?

> Ağırlıklı ortalama fiyat, hissenin gün içinde yapılan bütün işlemlerinin, işlem büyüklüğüne göre ağırlıklandırılmış ortalama fiyatıdır. Büyük işlemler ortalamayı daha çok etkiler. Günün 'tipik' fiyatını gösterir; fiyat AOF'un üstündeyse gün içinde alanların çoğu kârda, altındaysa zarardadır.

Kaynak sayfası: `/rehber` · Kimlik: `aof`

### 31. Para girişi ve para çıkışı ne demek?

- Para girişi ne demek?
- Hisseye para girişi var deniyor, bu ne anlama gelir?

> Her işlemde bir alıcı ve bir satıcı vardır; yani hisseye giren para ile çıkan para aslında eşittir. 'Para girişi' denirken kastedilen, alıcıların satıcılardan daha istekli olması ve fiyatı yukarı iterek alım yapmasıdır. Farklı siteler bunu farklı yöntemlerle tahmin eder; kesin bir ölçü değildir ve tek başına karar göstergesi sayılmaz.

Kaynak sayfası: `/rehber` · Kimlik: `para-girisi`

### 32. Bir hissenin işlem sırası neden kapatılır?

- Hissenin işlem sırası neden kapatıldı?
- Hisse neden işlem görmüyor?
- Kottan çıkarma ne demek?

> Borsa İstanbul, önemli bir açıklama beklenirken, olağandışı bir gelişme olduğunda ya da şirket yükümlülüklerini yerine getirmediğinde hissenin işlemlerini geçici olarak durdurabilir. Amaç, herkesin bilgiye aynı anda ulaşmasını sağlamaktır. Sıra kapalıyken hisseyi alıp satamazsın; açılış duyurusu KAP'ta yayımlanır. Kalıcı çıkarılmaya ise kottan çıkarma denir.

Kaynak sayfası: `/rehber?konu=kap` · Kimlik: `islem-sirasi`

## Şirket olayları (15 konu)

### 33. Temettü (kâr payı) nedir?

- Temettü nedir?
- Temettü almak için hisseye ne zaman sahip olmam gerekir?
- Temettü ne zaman hesaba geçer?
- Temettü sonrası hisse neden düştü?

> Temettü, şirketin kazandığı kârın bir kısmını ortaklarına nakit olarak dağıtmasıdır. Hisse başına 2 TL temettü açıklanırsa 100 hissesi olan kişi (vergi kesintisinden önce) 200 TL alır. Temettüyü almak için şirketin duyurduğu temettü tarihinden bir önceki işlem gününün sonunda hisseye sahip olman gerekir. O tarihte hisse fiyatı temettü kadar aşağı düzeltilir, para da genellikle iki iş günü sonra hesabına geçer. Yani temettü bedava para değil, şirketin kasasından çıkan paradır. Her şirket temettü dağıtmaz.

Kaynak sayfası: `/atlas/temettu-verimi` · Kimlik: `temettu`

### 34. Temettü verimi nedir?

- Temettü verimi nedir?
- Temettü verimi nasıl yorumlanır?

> Temettü verimi, hisse başına ödenen temettünün hisse fiyatına oranıdır. Fiyatı 100 TL olan hisse yılda 5 TL temettü veriyorsa verim yüzde 5'tir. Mevduat faizi gibi düşünülebilir ama garantisi yoktur: şirket bir sonraki yıl temettü vermeyebilir. Hisse fiyatı düştüğü için verim yüksek görünüyor da olabilir, bu yüzden tek başına bakılmaz.

Kaynak sayfası: `/atlas/temettu-verimi` · Kimlik: `temettu-verimi`

### 35. Bedelsiz sermaye artırımı nedir?

- Bedelsiz nedir?
- Bedelsizde param artar mı?
- Hisse fiyatı neden bir günde yarıya indi?

> Bedelsizde şirket, ortaklarına para istemeden yeni hisse verir. Yüzde 100 bedelsizde 100 hissen 200 olur, ama hisse fiyatı da yarıya iner; toplam paran değişmez. Pastayı daha çok dilime bölmek gibidir: dilim sayısı artar, pasta büyümez. Hisse fiyatını daha ulaşılabilir yapar, şirketin değerini tek başına değiştirmez.

Kaynak sayfası: `/events` · Kimlik: `bedelsiz`

### 36. Bedelli sermaye artırımı ve rüçhan hakkı nedir?

- Bedelli nedir?
- Rüçhan hakkı ne demek?
- Bedelliye katılmazsam ne olur?

> Bedellide şirket yeni hisse çıkarır ve karşılığında ortaklarından para ister; yani şirkete dışarıdan nakit girer. Mevcut ortakların bu yeni hisseleri öncelikle ve genellikle düşük bir fiyattan alma hakkı vardır; buna rüçhan hakkı denir. Katılmak istemezsen rüçhan hakkını borsada satabilirsin. Katılmayan ortağın şirketteki payı azalır. Paranın ne için toplandığı (borç ödeme mi, yatırım mı) önemlidir.

Kaynak sayfası: `/events` · Kimlik: `bedelli`

### 37. Halka arz nedir, nasıl katılınır?

- Halka arz nedir?
- Halka arza nasıl katılınır?
- Eşit dağıtım ne demek?

> Halka arz, bir şirketin hisselerini ilk kez borsada yatırımcılara satmasıdır. Talep toplama günlerinde aracı kurumunun uygulamasından kaç lot istediğini girersin; talep çok olursa herkese istediğinden az hisse düşer (çoğu arzda eşit dağıtım yapılır). Hisseler birkaç gün sonra borsada işlem görmeye başlar. İlk günlerde fiyat sert hareket edebilir; her halka arz kazandırmaz. Şirketi tanımak için izahnamesine bakılır.

Kaynak sayfası: `/events` · Kimlik: `halka-arz`

### 38. Pay geri alımı nedir?

- Pay geri alımı nedir?
- Şirket neden kendi hissesini alır?

> Pay geri alımı, şirketin kendi hisselerini borsadan satın almasıdır. Dolaşımdaki hisse azaldığı için kalan her hisseye düşen kâr payı artar. Şirketler bunu genellikle hisselerini ucuz bulduklarında ya da ellerindeki nakdi ortaklara dolaylı yoldan döndürmek için yapar. Geri alım programları KAP'ta duyurulur.

Kaynak sayfası: `/rehber?konu=kap` · Kimlik: `geri-alim`

### 39. Genel kurul nedir?

- Genel kurul nedir?
- Hisse sahibi olarak oy hakkım var mı?

> Genel kurul, şirket ortaklarının yılda en az bir kez toplandığı karar toplantısıdır. Temettü dağıtılıp dağıtılmayacağı, yönetim kurulu üyeleri ve sermaye artırımı gibi konular burada oylanır. Hisse sahibi olarak katılma ve oy kullanma hakkın vardır; toplantılara elektronik olarak da katılınabilir.

Kaynak sayfası: `/events` · Kimlik: `genel-kurul`

### 40. KAP nedir, bildirimler neden önemlidir?

- KAP nedir?
- KAP bildirimi ne demek?
- Şirket haberlerini nereden takip ederim?

> KAP (Kamuyu Aydınlatma Platformu), borsadaki şirketlerin önemli gelişmeleri herkese aynı anda duyurduğu resmi sitedir. Bilanço, temettü kararı, yeni sözleşme, sermaye artırımı gibi her şey önce burada yayımlanır. Sosyal medyadaki söylentiler yerine haberin aslını görmek için KAP'a bakılır. Hisse Analizi'nde KAP bildirimleri kategori ve önem derecesiyle listelenir.

Kaynak sayfası: `/rehber?konu=kap` · Kimlik: `kap`

### 41. Bilanço dönemi (bilanço sezonu) nedir?

- Bilançolar ne zaman açıklanır?
- Bilanço dönemi ne demek?
- Çeyrek ne demek?

> Şirketler finansal sonuçlarını yılda dört kez, üçer aylık dönemler (çeyrekler) halinde açıklar. Sonuçların açıklandığı haftalara bilanço dönemi denir. Beklenenden iyi ya da kötü gelen sonuçlar hisse fiyatını sert oynatabildiği için bu dönemler yakından izlenir. Sonuçlar KAP'ta yayımlanır.

Kaynak sayfası: `/events` · Kimlik: `bilanco-donemi`

### 42. Tedbirli hisse, brüt takas ve tek fiyat ne demek?

- Brüt takas ne demek?
- Tedbirli hisse nedir?
- Tek fiyat ne demek?

> Bir hissede olağandışı fiyat ya da işlem hareketi görülürse Borsa ve SPK geçici kısıtlamalar uygular. Brüt takasta sattığın hissenin parasını aynı gün başka alımda kullanamazsın; kredili işlem ve açığa satış yasaklanabilir; tek fiyat yönteminde hisse gün içinde yalnızca belirli anlarda fiyatlanır. Bunlar yatırımcıyı korumak içindir ve o hissede riskin arttığına işaret eder.

Kaynak sayfası: `/rehber?konu=kap` · Kimlik: `tedbir`

### 43. Sermaye artırımı nedir? Bedelli ile bedelsiz farkı

- Sermaye artırımı nedir?
- Bedelli ile bedelsiz arasındaki fark nedir?
- Kayıtlı sermaye tavanı ne demek?

> Sermaye artırımı, şirketin hisse sayısını artırmasıdır. Bedelsizde yeni hisseler ortaklara para istenmeden verilir; şirketin kasasına para girmez, yalnızca hisse adedi artar ve fiyat aynı oranda düşer. Bedellide ise ortaklar yeni hisseler için para öder ve şirkete nakit girer. Kısaca: bedelsiz bir bölünme, bedelli ise şirketin ortaklarından para toplamasıdır.

Kaynak sayfası: `/events` · Kimlik: `sermaye-artirimi`

### 44. Bedelsiz sonrası maliyetim ve hisse adedim nasıl değişir?

- Bedelsiz sonrası maliyetim nasıl değişir?
- Bedelsiz hisseler ne zaman hesaba geçer?

> Bedelsizde hisse adedin oranında artar, ortalama maliyetin de aynı oranda düşer. 100 TL maliyetle 10 hissen varken yüzde 100 bedelsiz olursa 20 hissen olur ve maliyetin 50 TL'ye iner; toplam yatırdığın para aynıdır. Yeni hisseler bölünme günü hesabına geçer. Aracı kurum ekranında maliyet bazen birkaç gün eski göründüğü için kâr ya da zarar yanlış hesaplanmış görünebilir.

Kaynak sayfası: `/events` · Kimlik: `bedelsiz-maliyet`

### 45. Birleşme, devralma ve pay alım teklifi (çağrı) nedir?

- Pay alım teklifi nedir?
- Şirket satılırsa hisselerime ne olur?
- Ayrılma hakkı ne demek?

> Bir şirketin yönetim kontrolü el değiştirdiğinde, yeni sahibin diğer ortakların hisselerini de belirli bir fiyattan almayı teklif etmesi gerekir; buna pay alım teklifi ya da çağrı denir. Böylece küçük yatırımcı da çıkış hakkı kazanır. Birleşmede iki şirket tek şirket olur ve hisseler belirlenen oranla değiştirilir. Bu tür önemli kararlara karşı çıkan ortakların ayrılma hakkı doğabilir.

Kaynak sayfası: `/events` · Kimlik: `pay-alim-teklifi`

### 46. Ortakların ve yöneticilerin hisse alıp satması ne anlama gelir?

- Şirketin ortağı hisse sattı, bu ne anlama gelir?
- İçeriden öğrenenlerin ticareti nedir?
- Ortaklık yapısı neden önemli?

> Büyük ortaklar ve yöneticiler kendi şirketlerinin hissesini alıp sattığında bunu KAP'ta açıklamak zorundadır. Alım, şirketi en iyi tanıyanların hisseye güvendiği biçiminde yorumlanabilir; satışın ise nakit ihtiyacı gibi şirketle ilgisiz birçok nedeni olabilir. Henüz açıklanmamış bilgiyi kullanarak işlem yapmak (içeriden öğrenenlerin ticareti) suçtur.

Kaynak sayfası: `/rehber?konu=kap` · Kimlik: `ortak-satisi`

### 47. Şirket iyi kâr açıkladı ama hisse neden düştü?

- Şirket iyi kâr açıkladı ama hisse neden düştü?
- Fiyatlandı ne demek?
- Beklentilerin altında kaldı ne demek?

> Fiyat geçmişi değil beklentiyi yansıtır. Piyasa zaten iyi bir sonuç bekliyorsa bu beklenti açıklamadan önce fiyata girmiştir; sonuç beklenenden az iyi gelirse kâr yüksek olsa bile hisse düşebilir. Ayrıca kârın kalitesine bakılır: tek seferlik bir gelirden mi, asıl işten mi geliyor? Şirketin gelecek için verdiği sinyaller de açıklanan rakam kadar etkilidir.

Kaynak sayfası: `/events` · Kimlik: `kar-aciklandi-dustu`

## Temel analiz (31 konu)

### 48. Temel analiz nedir?

- Temel analiz nedir?
- Bir şirket nasıl incelenir?

> Temel analiz, bir şirketin işinin ne kadar sağlam olduğuna bakmaktır: ne kadar satıyor, ne kadar kâr ediyor, borcu ne kadar, büyüyor mu? Bunun için bilanço, gelir tablosu ve nakit akışı incelenir, F/K ve PD/DD gibi oranlarla fiyatın bu tabloya göre nerede durduğu değerlendirilir. Bir dükkânı satın almadan önce defterlerine bakmaya benzer.

Kaynak sayfası: `/rehber` · Kimlik: `temel-analiz`

### 49. Bilanço nedir?

- Bilanço nedir?
- Bilanço nasıl okunur?

> Bilanço, şirketin belirli bir gündeki fotoğrafıdır: nesi var (varlıklar), ne kadar borcu var (yükümlülükler) ve geriye ortaklara ne kalıyor (özkaynak). Kural basittir: varlıklar = borçlar + özkaynak. Evinin değeri 5 milyon, kredi borcun 2 milyon ise özkaynağın 3 milyondur; şirkette de aynı mantık işler.

Kaynak sayfası: `/rehber` · Kimlik: `bilanco`

### 50. Gelir tablosu nedir? Ciro ve net kâr farkı

- Gelir tablosu nedir?
- Ciro ile net kâr farkı nedir?
- Net kâr nedir?

> Gelir tablosu, şirketin bir dönemde ne kadar sattığını ve sonunda ne kadar kazandığını gösterir. En üstte satışlar (ciro, hasılat) vardır; maliyetler, giderler, faiz ve vergi düşüldükçe en alta net kâr kalır. Ciro kasaya giren toplam satıştır, net kâr ise her şey ödendikten sonra elde kalan paradır. Cirosu büyük bir şirket zarar ediyor olabilir.

Kaynak sayfası: `/rehber` · Kimlik: `gelir-tablosu`

### 51. Nakit akışı nedir?

- Nakit akışı nedir?
- Serbest nakit akışı ne demek?

> Nakit akış tablosu, şirketin kasasına gerçekten ne kadar para girip çıktığını gösterir. Kâr kâğıt üzerinde oluşabilir (örneğin vadeli satışta para henüz tahsil edilmemiştir), nakit ise gerçek paradır. İşletme faaliyetlerinden düzenli nakit üreten şirket, borcunu ve yatırımlarını kendi parasıyla karşılayabilir. Serbest nakit akışı, yatırım harcamalarından sonra kalan nakittir.

Kaynak sayfası: `/rehber` · Kimlik: `nakit-akis`

### 52. Özkaynak ve defter değeri nedir?

- Özkaynak nedir?
- Defter değeri ne demek?

> Özkaynak, şirketin tüm varlıklarından tüm borçları çıkarıldığında ortaklara kalan kısımdır; buna defter değeri de denir. Şirket bugün her şeyini satıp borçlarını ödese kâğıt üzerinde geriye kalacak tutardır. Özkaynağın eksiye düşmesi, borçların varlıkları aştığı anlamına gelir.

Kaynak sayfası: `/atlas/pddd-orani` · Kimlik: `ozkaynak`

### 53. F/K oranı nedir?

- F/K nedir?
- F/K kaç olmalı?
- Düşük F/K iyi mi?

> F/K (fiyat/kazanç), şirketin bugünkü kârıyla piyasa değerini kaç yılda kazanacağını gösterir. F/K 8 ise, kâr hiç değişmezse şirket değerini 8 yılda kazanır demektir. Düşük F/K ucuzluk işareti olabilir ama kârın düşeceği beklentisinden de kaynaklanabilir; yüksek F/K ise hızlı büyüme beklentisini yansıtabilir. En anlamlı karşılaştırma aynı sektördeki şirketlerle ve şirketin kendi geçmişiyle yapılır. Zarar eden şirkette F/K hesaplanmaz.

Kaynak sayfası: `/atlas/fk-orani` · Kimlik: `fk`

### 54. PD/DD oranı nedir?

- PD/DD nedir?
- PD/DD 1'in altında ne demek?

> PD/DD, şirketin piyasa değerinin özkaynağına (defter değerine) oranıdır. PD/DD 2 ise piyasa, şirketin defterindeki her 1 TL'lik özkaynağa 2 TL ödüyor demektir. 1'in altı, şirketin defter değerinden ucuza fiyatlandığını gösterir; ama bunun nedeni düşük kârlılık da olabilir. Bankalar gibi varlık ağırlıklı şirketlerde daha çok kullanılır.

Kaynak sayfası: `/atlas/pddd-orani` · Kimlik: `pddd`

### 55. FAVÖK ve FD/FAVÖK nedir?

- FAVÖK nedir?
- FD/FAVÖK ne demek?

> FAVÖK, şirketin faiz, vergi ve amortisman düşülmeden önceki kârıdır; işin kendisinin, borç ve vergi etkisi olmadan ne kadar kazandırdığını gösterir. FD/FAVÖK ise şirketin tamamının (piyasa değeri + net borç) bu kazancın kaç katına fiyatlandığını anlatır. Borcu da hesaba kattığı için borçlu şirketleri F/K'dan daha adil karşılaştırır. Bankalarda kullanılmaz.

Kaynak sayfası: `/atlas/fd-favok` · Kimlik: `favok`

### 56. Özkaynak kârlılığı (ROE) nedir?

- ROE nedir?
- Özkaynak kârlılığı ne demek?

> ROE, şirketin ortaklarının koyduğu her 100 TL'lik özkaynakla bir yılda kaç TL kâr ettiğini gösterir. ROE yüzde 30 ise 100 TL'lik özkaynak 30 TL kâr üretmiş demektir. Yüksek ROE verimli bir işe işaret eder; ancak çok borçlu şirketlerde özkaynak küçük olduğu için oran yapay olarak yüksek çıkabilir. Yüksek enflasyon döneminde enflasyonla birlikte değerlendirmek gerekir.

Kaynak sayfası: `/atlas/roe-ozkaynak-karliligi` · Kimlik: `roe`

### 57. Kâr marjı nedir?

- Kâr marjı nedir?
- Net kâr marjı nasıl yorumlanır?

> Kâr marjı, şirketin her 100 TL'lik satıştan kaç TL kâr bıraktığını gösterir. Net kâr marjı yüzde 15 ise 100 TL'lik satıştan 15 TL net kâr kalmıştır. Brüt marj yalnızca üretim maliyetini, FAVÖK marjı faaliyet giderlerini, net marj ise her şeyi düşer. Marjlar sektöre göre çok değişir: marketlerde düşük, yazılım şirketlerinde yüksektir.

Kaynak sayfası: `/atlas/roe-ozkaynak-karliligi` · Kimlik: `kar-marji`

### 58. Net borç ve Net Borç/FAVÖK nedir?

- Net borç nedir?
- Net Borç/FAVÖK ne anlatır?
- Şirketin borcu çok mu nasıl anlarım?

> Net borç, şirketin finansal borçlarından kasasındaki nakit çıkarıldıktan sonra kalan borçtur. Net Borç/FAVÖK, şirketin bu borcu bugünkü kazancıyla kaç yılda ödeyebileceğini gösterir: oran 2 ise yaklaşık 2 yıl. Oran yükseldikçe borç yükü ağırlaşır ve faiz arttığında şirket daha çok zorlanır. Nakdi borcundan fazla olan şirket 'net nakit' pozisyondadır.

Kaynak sayfası: `/atlas/net-borc-favok` · Kimlik: `borcluluk`

### 59. Cari oran nedir?

- Cari oran nedir?

> Cari oran, şirketin bir yıl içinde nakde dönecek varlıklarının bir yıl içinde ödemesi gereken borçlara oranıdır. Oran 1,5 ise her 1 TL'lik kısa vadeli borca karşılık 1,5 TL'lik dönen varlık var demektir. 1'in altı, kısa vadede ödeme sıkıntısı riskine işaret edebilir. Bankalarda bu oran kullanılmaz.

Kaynak sayfası: `/atlas/net-borc-favok` · Kimlik: `cari-oran`

### 60. TTM (son 12 ay) ne demek?

- TTM ne demek?
- Son 12 ay ne demek?

> TTM, 'son 12 ay' demektir: takvim yılını beklemeden, en son açıklanan dört çeyreğin toplamı alınır. Böylece oranlar hep en güncel bir yıllık veriyle hesaplanır. Örneğin eylül sonuçları açıklandıysa TTM, geçen yılın ekim ayından bu yılın eylül sonuna kadar olan dönemi kapsar.

Kaynak sayfası: `/atlas/ttm-son-12-ay` · Kimlik: `ttm`

### 61. Büyüme nasıl ölçülür? Reel büyüme nedir?

- Reel büyüme nedir?
- Satış büyümesi nasıl ölçülür?

> Büyüme, satışların ya da kârın geçen yılın aynı dönemine göre yüzde kaç arttığıdır. Yüksek enflasyonda rakamlar kendiliğinden büyür: satışlar yüzde 50 artmış ama enflasyon yüzde 60 ise şirket aslında küçülmüştür. Enflasyon etkisi çıkarıldıktan sonraki artışa reel büyüme denir ve asıl anlamlı olan odur.

Kaynak sayfası: `/atlas/reel-getiri` · Kimlik: `buyume`

### 62. Enflasyon muhasebesi (TMS 29) nedir?

- Enflasyon muhasebesi nedir?
- TMS 29 ne demek?
- Parasal kazanç nedir?

> Enflasyon muhasebesi, yüksek enflasyon dönemlerinde finansal tablolardaki tutarların paranın bugünkü alım gücüne göre yeniden hesaplanmasıdır. Yıllar önce alınmış bir fabrikanın değeri güncellenir, geçmiş dönem rakamları bugünün parasına çevrilir. Bu yüzden enflasyon muhasebesi uygulanan tablolarda kâr, uygulanmayan döneme göre çok farklı görünebilir; dönemleri karşılaştırırken dikkat etmek gerekir.

Kaynak sayfası: `/rehber` · Kimlik: `enflasyon-muhasebesi`

### 63. Bankalar neden farklı değerlendirilir?

- Banka hisseleri nasıl analiz edilir?
- Bankalarda neden FAVÖK yok?

> Bankaların işi para alıp vermek olduğu için borç onlar için ham maddedir. Bu yüzden FAVÖK, net borç ve cari oran gibi sanayi şirketi ölçüleri bankalarda anlam taşımaz. Bankalarda PD/DD, özkaynak kârlılığı (ROE), net faiz marjı ve sermaye yeterliliği gibi göstergelere bakılır.

Kaynak sayfası: `/atlas/banka-ve-sanayi-oranlari` · Kimlik: `banka-farki`

### 64. Sektör medyanı (ortancası) nedir?

- Sektör medyanı nedir?
- Sektör ortalaması ile karşılaştırma ne anlatır?

> Medyan, sıralanmış değerlerin tam ortasındakidir. Sektör medyanı, o sektördeki şirketlerin tipik değerini gösterir ve ortalamadan farklı olarak uç değerlerden etkilenmez: bir şirketin F/K'sı 500 çıksa bile medyan bozulmaz. Bir hissenin oranı sektör medyanının altındaysa sektörüne göre düşük, üstündeyse yüksek fiyatlanıyor demektir.

Kaynak sayfası: `/atlas/sektor-medyani` · Kimlik: `sektor-medyani`

### 65. Hedef fiyat ve analist önerisi ne demek?

- Hedef fiyat nedir?
- Analist önerisi ne demek?

> Hedef fiyat, bir aracı kurum analistinin şirket için genellikle 12 ay sonrasına yaptığı fiyat tahminidir; 'al', 'tut', 'sat' önerileri de bu tahmine dayanır. Bunlar varsayımlara bağlı görüşlerdir, garanti değildir ve kurumdan kuruma çok değişebilir. Hisse Analizi hedef fiyat ya da al-sat önerisi üretmez.

Kaynak sayfası: `/rehber` · Kimlik: `hedef-fiyat`

### 66. Bir hissenin ucuz mu pahalı mı olduğu nasıl anlaşılır?

- Bir hissenin ucuz mu pahalı mı olduğu nasıl anlaşılır?
- İskontolu hisse ne demek?
- Değerleme çarpanı nedir?

> Hissenin fiyatına tek başına bakılmaz; fiyat, şirketin kazancı ve varlıklarıyla karşılaştırılır. Bunun için F/K, PD/DD ve FD/FAVÖK gibi çarpanlar kullanılır ve şirketin kendi geçmişiyle ve aynı sektördeki şirketlerle kıyaslanır. Sektöründen düşük çarpanla işlem gören hisseye iskontolu, yüksek olana primli denir. Düşük çarpan her zaman fırsat değildir; zayıf büyüme ya da yüksek riskten kaynaklanabilir. Bu bir değerlendirme yöntemidir, kesin sonuç vermez.

Kaynak sayfası: `/tarama` · Kimlik: `degerleme`

### 67. Hisse başına kâr (HBK) nedir?

- Hisse başına kâr nedir?
- HBK ne demek?

> Hisse başına kâr, şirketin net kârının toplam hisse sayısına bölünmesidir: her bir hisseye ne kadar kâr düştüğünü gösterir. Net kârı 1 milyar TL, hisse sayısı 500 milyon olan şirketin hisse başına kârı 2 TL'dir. F/K oranı da hisse fiyatının bu sayıya bölünmesiyle bulunur. Hisse sayısı değiştiğinde (örneğin bedelsizde) geçmiş değerler de buna göre düzeltilir.

Kaynak sayfası: `/atlas/fk-orani` · Kimlik: `hbk`

### 68. F/S (fiyat/satış) oranı nedir?

- F/S oranı nedir?
- Fiyat/satış oranı ne anlatır?

> F/S, şirketin piyasa değerinin yıllık satışlarına oranıdır: piyasa, şirketin her 1 TL'lik satışına kaç TL değer biçiyor? Henüz kâr etmeyen ya da kârı çok dalgalanan şirketlerde F/K yerine kullanılır. Kâr marjı yüksek işlerde F/S doğal olarak yüksek, düşük marjlı işlerde (örneğin perakende) düşük olur; bu yüzden yalnızca benzer şirketler arasında karşılaştırılır.

Kaynak sayfası: `/tarama` · Kimlik: `fs`

### 69. Konsolide tablo ve ana ortaklık payı ne demek?

- Konsolide ne demek?
- Ana ortaklık payı nedir?
- Azınlık payı ne demek?

> Bir şirketin bağlı şirketleri varsa hepsinin sonuçları tek tabloda toplanır; buna konsolide tablo denir. Ancak bağlı şirketlerin bir kısmı başka ortaklara ait olabilir. Net kârın şirketin kendi ortaklarına düşen kısmına ana ortaklık payı, diğer ortaklara düşen kısmına azınlık payı (kontrol gücü olmayan paylar) denir. F/K ve hisse başına kâr hesaplanırken ana ortaklık payı kullanılır.

Kaynak sayfası: `/atlas/fk-orani` · Kimlik: `konsolide`

### 70. Tek seferlik gelir ve esas faaliyet kârı farkı nedir?

- Tek seferlik gelir nedir?
- Esas faaliyet kârı ne demek?
- Kârın kalitesi nasıl anlaşılır?

> Esas faaliyet kârı, şirketin asıl işinden (ürün satmak, hizmet vermek) elde ettiği kârdır ve her yıl tekrarlanması beklenir. Tek seferlik gelir ise bir bina satışı, bir yeniden değerleme ya da bir davadan gelen para gibi tekrarlanmayacak kazançtır. Net kâr bu yüzden bir dönem çok yüksek görünebilir. Kârın sürdürülebilir olup olmadığını anlamak için esas faaliyet kârına bakılır.

Kaynak sayfası: `/rehber` · Kimlik: `tek-seferlik`

### 71. Finansman gideri ve kur farkı zararı nedir?

- Finansman gideri nedir?
- Kur farkı zararı ne demek?
- Şirketin işi iyi ama neden zarar açıkladı?

> Finansman gideri, şirketin borçları için ödediği faiz ve benzeri maliyetlerdir. Döviz borcu olan şirkette kur yükseldiğinde borcun TL karşılığı artar; bu artış kur farkı zararı olarak yazılır ve kasadan henüz para çıkmamış olsa bile net kârı düşürür. Bu yüzden işi iyi giden bir şirket, faiz ve kur yükü nedeniyle zarar açıklayabilir.

Kaynak sayfası: `/atlas/net-borc-favok` · Kimlik: `finansman-gideri`

### 72. Ertelenmiş vergi geliri ne demek?

- Ertelenmiş vergi geliri nedir?
- Şirket vergi geliri yazmış, bu ne demek?

> Ertelenmiş vergi, muhasebe kuralları ile vergi kuralları arasındaki zamanlama farkından doğar: şirket bugün kâğıt üzerinde bir vergi geliri ya da gideri yazar, ama nakit etkisi ileriki yıllarda ortaya çıkar. Ertelenmiş vergi geliri net kârı yükseltir fakat kasaya para girmez. Bu yüzden kârın büyük kısmı ertelenmiş vergiden geliyorsa temkinli yorumlanır.

Kaynak sayfası: `/rehber` · Kimlik: `ertelenmis-vergi`

### 73. Amortisman nedir?

- Amortisman nedir?
- FAVÖK'te amortisman neden geri eklenir?

> Amortisman, makine, bina ya da araç gibi uzun ömürlü varlıkların maliyetinin kullanıldığı yıllara yayılmasıdır. 10 milyon TL'ye alınan ve 10 yıl kullanılacak makine için her yıl 1 milyon TL gider yazılır. Bu bir muhasebe gideridir; o yıl kasadan para çıkmaz. FAVÖK hesaplanırken amortisman bu yüzden kâra geri eklenir.

Kaynak sayfası: `/atlas/fd-favok` · Kimlik: `amortisman`

### 74. İşletme sermayesi nedir?

- İşletme sermayesi nedir?
- Şirket kâr ediyor ama neden nakit sıkıntısı çekiyor?

> İşletme sermayesi, şirketin günlük işini döndürmek için bağladığı paradır: stoklar ve müşterilerden alacaklar eksi tedarikçilere borçlar. Şirket malı satıp parasını geç tahsil ediyor ama tedarikçisine erken ödüyorsa işletme sermayesi ihtiyacı büyür ve kâr etse bile nakit sıkışabilir. Bu yüzden kârın yanında alacak ve stokların gidişine de bakılır.

Kaynak sayfası: `/rehber` · Kimlik: `isletme-sermayesi`

### 75. Holding nedir? Net aktif değer (NAD) iskontosu ne demek?

- Holding nedir?
- Holding iskontosu ne demek?
- Net aktif değer nedir?

> Holding, başka şirketlerin hisselerine sahip olan şirkettir. Sahip olduğu şirketlerin toplam değerine net aktif değer (NAD) denir. Holdinglerin piyasa değeri genellikle bu toplamın altındadır; aradaki farka holding iskontosu denir. Nedenleri arasında holdingin kendi giderleri, vergiler ve yatırımcının o şirketleri doğrudan alabilmesi sayılır. İskontonun kapanacağının garantisi yoktur.

Kaynak sayfası: `/sektor` · Kimlik: `holding-iskontosu`

### 76. GYO (gayrimenkul yatırım ortaklığı) nedir?

- GYO nedir?
- Gayrimenkul yatırım ortaklığı ne demek?

> GYO, parasını gayrimenkule ve gayrimenkul projelerine yatıran, hisseleri borsada işlem gören şirkettir. Hissesini alarak küçük bir tutarla alışveriş merkezi, ofis ya da konut projelerine ortak olursun. GYO'lar genellikle PD/DD ve net aktif değerle değerlendirilir, çünkü değerleri sahip oldukları mülklere dayanır. Gayrimenkul fiyatları, kira gelirleri ve faiz bu hisseleri doğrudan etkiler.

Kaynak sayfası: `/sektor` · Kimlik: `gyo`

### 77. Katılım endeksi (faizsiz finansa uygun hisseler) nedir?

- Katılım endeksi nedir?
- Katılıma uygun hisse ne demek?
- Helal hisse nasıl belirlenir?

> Katılım endeksleri, faizsiz finans ilkelerine uygun kabul edilen şirketlerin hisselerinden oluşur. Şirketin faaliyet alanına ve bilançosundaki faizli borç ile faiz gelirinin belirli sınırların altında olmasına bakılır. Liste belirli aralıklarla güncellenir; bir hisse endekse girebilir ya da çıkabilir. Güncel listeyi Borsa İstanbul'un katılım endeksi duyurularından kontrol edebilirsin.

Kaynak sayfası: `/endeks` · Kimlik: `katilim-endeksi`

### 78. Temettü yatırımcılığı nedir?

- Temettü yatırımcılığı nedir?
- Temettü emekliliği ne demek?
- Temettü dağıtım oranı nedir?

> Temettü yatırımcılığı, düzenli kâr payı dağıtan şirketlerin hisselerini uzun süre tutup gelen temettüleri yeniden hisseye yatırma yaklaşımıdır. Amaç, zamanla artan düzenli bir gelir akışı oluşturmaktır. Bakılan şeyler şirketin temettü geçmişi, kârının ne kadarını dağıttığı ve bu kârın sürdürülebilir olup olmadığıdır. Geçmişte temettü vermiş olması gelecekte de vereceğini garanti etmez.

Kaynak sayfası: `/atlas/temettu-verimi` · Kimlik: `temettu-yatirimi`

## Teknik analiz (15 konu)

### 79. Teknik analiz nedir?

- Teknik analiz nedir?
- Temel mi teknik mi?

> Teknik analiz, şirketin işine değil fiyat grafiğine bakar: fiyat geçmişte nasıl hareket etti, hangi seviyelerde durdu, işlem hacmi nasıldı? Amaç, alıcı ve satıcıların davranışından eğilimi okumaktır. Göstergeler geçmiş fiyattan hesaplanan mekanik kurallardır; geleceği garanti etmez. Temel analiz 'neyi' sorar, teknik analiz 'ne zaman' sorusuna yardımcı olmaya çalışır.

Kaynak sayfası: `/rehber` · Kimlik: `teknik-analiz`

### 80. Mum grafik nasıl okunur?

- Mum grafik nasıl okunur?
- Yeşil mum ve kırmızı mum ne demek?

> Her mum bir zaman dilimini (örneğin bir günü) anlatır ve dört bilgi taşır: açılış, kapanış, en yüksek ve en düşük fiyat. Kalın gövde açılışla kapanış arasını gösterir; yeşil mum fiyatın o dönemde yükseldiğini, kırmızı mum düştüğünü anlatır (internet sitesinde yükseliş ve düşüş renkleri mavi / turuncu seçildiyse yükselen mum mavi, düşen mum turuncudur). Gövdenin üstündeki ve altındaki ince çizgiler (fitiller) o dönemde görülen en yüksek ve en düşük fiyattır.

Kaynak sayfası: `/rehber` · Kimlik: `mum-grafik`

### 81. Trend nedir?

- Trend nedir?
- Boğa piyasası ve ayı piyasası ne demek?

> Trend, fiyatın genel yönüdür. Fiyat her seferinde bir öncekinden daha yüksek tepe ve daha yüksek dip yapıyorsa yükselen trend, daha düşük tepe ve dipler yapıyorsa düşen trend vardır. Belirgin bir yön yoksa fiyat yatay seyrediyordur. Trend, gün içi dalgalanmalara takılmadan büyük resmi görmeye yarar.

Kaynak sayfası: `/rehber` · Kimlik: `trend`

### 82. Destek ve direnç nedir?

- Destek ve direnç nedir?
- Direnci kırdı ne demek?

> Destek, fiyatın düşerken alıcı bulup geçmişte defalarca durduğu seviyedir; zemin gibi düşün. Direnç ise fiyatın yükselirken satıcıyla karşılaşıp zorlandığı seviyedir; tavan gibi. Bu seviyeler kesin sınır değildir: fiyat direnci aşarsa o seviye çoğu zaman yeni destek olur, desteği kırarsa düşüş hızlanabilir.

Kaynak sayfası: `/rehber` · Kimlik: `destek-direnc`

### 83. Hareketli ortalama nedir? (SMA, altın kesişim)

- Hareketli ortalama nedir?
- Altın kesişim ne demek?
- 200 günlük ortalama neden önemli?

> Hareketli ortalama, fiyatın son belirli sayıda gündeki ortalamasıdır; günlük iniş çıkışları yumuşatıp yönü gösterir. 50 günlük ortalama orta vadeyi, 200 günlük ortalama uzun vadeyi temsil eder. Fiyatın ortalamanın üstünde olması güçlü, altında olması zayıf görünüm sayılır. 50 günlük ortalamanın 200 günlüğü yukarı kesmesine altın kesişim, aşağı kesmesine ölüm kesişimi denir.

Kaynak sayfası: `/atlas/sma-kesisimleri` · Kimlik: `hareketli-ortalama`

### 84. RSI nedir?

- RSI nedir?
- RSI 70'in üstünde ne demek?
- Aşırı alım ne demek?

> RSI, fiyatın son dönemde ne kadar hızlı yükselip düştüğünü 0 ile 100 arasında bir sayıyla gösterir. 70'in üstü hissenin kısa sürede çok alındığını (aşırı alım), 30'un altı çok satıldığını (aşırı satım) anlatır. Bu bir uyarı işaretidir, kesin dönüş sinyali değil: güçlü bir yükselişte RSI uzun süre 70'in üstünde kalabilir.

Kaynak sayfası: `/atlas/rsi` · Kimlik: `rsi`

### 85. MACD nedir?

- MACD nedir?

> MACD, iki farklı hızdaki hareketli ortalamanın arasındaki farka bakarak fiyat hareketinin güçlenip zayıfladığını gösterir. MACD çizgisi sinyal çizgisini yukarı keserse hareketin yukarı yönde güçlendiği, aşağı keserse zayıfladığı yorumu yapılır. Yatay piyasalarda sık sık yanıltıcı sinyal üretebilir.

Kaynak sayfası: `/rehber` · Kimlik: `macd`

### 86. Bollinger bantları nedir?

- Bollinger bantları nedir?

> Bollinger bantları, fiyatın hareketli ortalamasının üstüne ve altına çizilen iki çizgidir; aralarındaki mesafe fiyatın ne kadar oynak olduğuna göre açılır ya da daralır. Fiyat çoğu zaman bu iki bant arasında kalır. Bantların iyice daralması, sakin dönemin ardından sert bir hareketin gelebileceğine işaret sayılır; yönünü söylemez.

Kaynak sayfası: `/rehber` · Kimlik: `bollinger`

### 87. Volatilite (oynaklık) ve beta nedir?

- Volatilite nedir?
- Beta ne demek?

> Volatilite, fiyatın ne kadar sert inip çıktığıdır. Bir günde yüzde 1 oynayan hisse sakin, yüzde 8 oynayan hisse oynaktır; oynaklık arttıkça hem kazanç hem kayıp ihtimali büyür. Beta ise hissenin endekse göre ne kadar hareket ettiğini gösterir: beta 1,5 ise endeks yüzde 1 oynadığında hisse ortalama yüzde 1,5 oynamıştır.

Kaynak sayfası: `/rehber` · Kimlik: `volatilite`

### 88. Günlük, haftalık, aylık grafik farkı nedir?

- Günlük ve haftalık grafik farkı nedir?
- Grafikte zaman dilimi ne demek?

> Zaman dilimi, grafikteki her mumun ne kadar süreyi gösterdiğidir. Günlük grafikte her mum bir gün, haftalıkta bir hafta, aylıkta bir aydır. Kısa zaman dilimleri ayrıntıyı ve kısa vadeli hareketi, uzun zaman dilimleri büyük resmi gösterir. Aynı hisse günlük grafikte düşüyor, aylık grafikte yükseliyor görünebilir; bu yüzden göstergeler farklı zaman dilimlerinde farklı sinyal verebilir.

Kaynak sayfası: `/rehber` · Kimlik: `zaman-dilimi`

### 89. Fibonacci düzeltme seviyeleri nedir?

- Fibonacci düzeltme seviyeleri nedir?
- Fibo ne demek?

> Fibonacci düzeltme seviyeleri, bir yükselişin ya da düşüşün ne kadarının geri alınabileceğini tahmin etmek için kullanılan yatay çizgilerdir. En çok bakılan oranlar yüzde 38,2, yüzde 50 ve yüzde 61,8'dir. Birçok kişi aynı seviyeleri izlediği için bu noktalarda alım ya da satım yoğunlaşabilir. Kesin bir kural değildir; fiyat bu seviyelerde durmak zorunda değildir.

Kaynak sayfası: `/rehber` · Kimlik: `fibonacci`

### 90. Formasyon nedir? (OBO, çanak, bayrak, üçgen)

- Formasyon nedir?
- OBO formasyonu ne demek?
- Çanak formasyonu nedir?

> Formasyon, fiyat grafiğinde tekrar tekrar görülen şekillerdir. Omuz-baş-omuz (OBO) yükselişin sona erebileceğine, ters OBO ve çanak düşüşün bitebileceğine, bayrak ve üçgen ise mevcut hareketin kısa bir aradan sonra sürebileceğine işaret sayılır. Formasyonlar olasılık söyler, kesinlik değil; şekil tamamlanmadan yorum yapmak sık yapılan bir hatadır.

Kaynak sayfası: `/rehber` · Kimlik: `formasyon`

### 91. Grafikteki boşluk (gap) nedir?

- Gap nedir?
- Hisse neden boşluklu açıldı?

> Boşluk, hissenin bir önceki günün kapanışından belirgin biçimde yukarıda ya da aşağıda açılmasıyla grafikte oluşan aralıktır. Genellikle borsa kapalıyken gelen bir haberden (bilanço, önemli bir açıklama) kaynaklanır. Temettü ve bedelsiz günlerinde görülen fiyat farkı ise gerçek bir boşluk değil, fiyat düzeltmesidir.

Kaynak sayfası: `/rehber` · Kimlik: `gap`

### 92. Pivot seviyeleri nedir?

- Pivot seviyeleri nedir?
- R1 ve S1 ne demek?

> Pivot seviyeleri, önceki dönemin en yüksek, en düşük ve kapanış fiyatlarından basit bir formülle hesaplanan olası destek ve direnç noktalarıdır. Ortadaki pivot noktasının üstündeki seviyeler direnç (R1, R2), altındakiler destek (S1, S2) olarak adlandırılır. Kısa vadeli işlem yapanlar gün içi hedef ve sınır belirlemek için kullanır.

Kaynak sayfası: `/rehber` · Kimlik: `pivot`

### 93. Hacimli yükseliş ve hacimsiz yükseliş farkı nedir?

- Hacimli yükseliş ne demek?
- Hacim neden önemli?

> Fiyat hareketi yüksek işlem hacmiyle birlikte geliyorsa harekete çok sayıda yatırımcı katılıyor demektir ve hareket daha güvenilir sayılır. Düşük hacimle gelen yükseliş ya da düşüş ise az sayıda işlemle oluşmuştur ve kolayca geri dönebilir. Bu yüzden teknik analizde fiyatın yanında hacme de bakılır; hacim hareketin 'gücünü' gösterir.

Kaynak sayfası: `/rehber` · Kimlik: `hacim-teyidi`

## Ekonomi ve piyasa (12 konu)

### 94. Enflasyon nedir, borsayı nasıl etkiler?

- Enflasyon nedir?
- Enflasyon borsayı nasıl etkiler?
- TÜFE ne demek?

> Enflasyon, fiyatların genel olarak artması ve paranın alım gücünün düşmesidir. Yıllık enflasyon yüzde 40 ise geçen yıl 100 TL'ye aldığın sepet bu yıl 140 TL'dir. Yüksek enflasyonda insanlar paralarını korumak için hisse gibi varlıklara yönelebilir; ama enflasyon aynı zamanda faizi yükselttiği ve şirketlerin maliyetini artırdığı için etkisi tek yönlü değildir. Türkiye'de enflasyon TÜFE ile ölçülür ve TÜİK tarafından her ay açıklanır.

Kaynak sayfası: `/rehber?konu=enflasyon` · Kimlik: `enflasyon`

### 95. Reel getiri nedir?

- Reel getiri nedir?
- Hissem enflasyona yenildi mi nasıl anlarım?

> Reel getiri, kazancından enflasyon çıkarıldıktan sonra elinde kalan gerçek artıştır. Hissen bir yılda yüzde 50 yükseldi ama enflasyon yüzde 40 ise alım gücün yaklaşık yüzde 7 artmıştır; hissen yüzde 30 yükseldiyse aslında alım gücü kaybetmişsindir. Yatırımın işe yarayıp yaramadığını anlamak için reel getiriye bakılır.

Kaynak sayfası: `/atlas/reel-getiri` · Kimlik: `reel-getiri`

### 96. Politika faizi nedir, borsayı nasıl etkiler?

- Faiz artarsa borsa ne olur?
- Politika faizi nedir?
- PPK ne demek?

> Politika faizi, Merkez Bankası'nın (TCMB) bankalara borç verirken uyguladığı ana faizdir; mevduat ve kredi faizleri buna göre şekillenir. Faiz yükselince mevduat cazip hale gelir, şirketlerin borçlanması pahalılaşır ve bu genellikle hisseler üzerinde baskı yaratır. Faiz düşünce tersi olur. Kararı Para Politikası Kurulu (PPK) belirli tarihlerdeki toplantılarında verir.

Kaynak sayfası: `/rehber?konu=politika-faizi` · Kimlik: `faiz`

### 97. Döviz kuru hisseleri nasıl etkiler?

- Dolar yükselirse hangi şirketler etkilenir?
- Kur artışı borsayı nasıl etkiler?

> Kur yükseldiğinde her şirket aynı etkilenmez. Geliri dövizle olan ihracatçılar ve turizm şirketleri genellikle bundan faydalanır; ham maddesini ya da borcunu dövizle ödeyen, satışını TL ile yapan şirketler zorlanır. Bu yüzden şirketin döviz borcuna ve gelirinin hangi para biriminde olduğuna bakılır. Yabancı yatırımcılar da getirilerini dolar bazında hesaplar.

Kaynak sayfası: `/makro` · Kimlik: `kur`

### 98. CDS (risk primi) nedir?

- CDS nedir?
- Risk primi ne demek?

> CDS, bir ülkenin borcunu ödeyememe riskine karşı yapılan sigortanın fiyatıdır; ülkenin risk primi olarak da anılır. CDS düşüyorsa yabancı yatırımcı ülkeyi daha güvenli görüyor demektir ve bu genellikle borsaya yabancı ilgisini artırır. CDS yükseliyorsa risk algısı artıyordur.

Kaynak sayfası: `/makro` · Kimlik: `cds`

### 99. Yabancı yatırımcı ve takas oranı neden izlenir?

- Yabancı takas oranı nedir?
- Yabancı yatırımcı neden önemli?

> Yabancı fonlar büyük paralarla işlem yaptığı için borsaya girişleri ve çıkışları fiyatları belirgin biçimde etkileyebilir. Yabancı takas oranı, hisselerin yüzde kaçının yabancı yatırımcılarda olduğunu gösterir. Oranın artması yabancı ilgisinin arttığına işaret eder; ancak bu veri gecikmeli açıklanır ve tek başına yön göstermez.

Kaynak sayfası: `/makro` · Kimlik: `yabanci-yatirimci`

### 100. Ekonomik takvim nedir?

- Ekonomik takvim nedir?
- Bu hafta hangi veriler açıklanacak, neden önemli?

> Ekonomik takvim, piyasayı etkileyebilecek verilerin ve kararların açıklanacağı tarihlerin listesidir: enflasyon verisi, Merkez Bankası faiz kararı, büyüme rakamı, ABD Merkez Bankası (Fed) toplantısı gibi. Bu günlerde fiyatlar normalden sert hareket edebildiği için yatırımcılar tarihleri önceden bilmek ister.

Kaynak sayfası: `/makro` · Kimlik: `ekonomik-takvim`

### 101. Fed kararları Borsa İstanbul'u neden etkiler?

- Fed faiz kararı bizi neden etkiler?
- Fed nedir?
- Dolar endeksi (DXY) ne demek?

> Fed, ABD'nin merkez bankasıdır ve doların faizini belirler. ABD'de faiz yükseldiğinde dünyadaki yatırımcılar parasını daha güvenli gördükleri dolara çeker; Türkiye gibi gelişmekte olan ülkelerden para çıkabilir, kur ve borçlanma maliyeti artabilir. Faiz düştüğünde ise riskli varlıklara ilgi artar. Bu yüzden Fed toplantıları Türkiye'deki yatırımcılar tarafından da izlenir.

Kaynak sayfası: `/makro` · Kimlik: `fed`

### 102. Büyüme (GSYH), cari açık ve PMI ne demek?

- Cari açık nedir?
- GSYH ne demek?
- PMI nedir?

> GSYH, bir ülkede bir yılda üretilen tüm mal ve hizmetlerin toplam değeridir; artışına ekonomik büyüme denir. Cari açık, ülkenin yurt dışına ödediği dövizin kazandığından fazla olmasıdır ve kur üzerinde baskı yaratabilir. PMI ise şirket yöneticileriyle yapılan anketten çıkan bir göstergedir: 50'nin üstü sanayide canlanmayı, altı yavaşlamayı gösterir.

Kaynak sayfası: `/makro` · Kimlik: `buyume-cari`

### 103. Petrol ve emtia fiyatları şirketleri nasıl etkiler?

- Petrol fiyatı yükselirse hangi şirketler etkilenir?
- Emtia nedir?

> Emtia, petrol, altın, çelik, bakır ve buğday gibi ham maddelerdir. Fiyatları değiştiğinde bunu üreten şirketler ile kullanan şirketler ters yönde etkilenir: petrol yükselirse rafineri ve enerji üreticilerinin geliri artabilir, havayolu ve ulaştırma şirketlerinin yakıt maliyeti büyür. Bir şirketi anlamak için en büyük maliyet kaleminin hangi ham madde olduğuna bakılır.

Kaynak sayfası: `/makro` · Kimlik: `emtia`

### 104. Tahvil faizi yükselince borsa neden etkilenir?

- Tahvil faizi yükselince borsa neden düşer?
- Gösterge faiz nedir?
- Risksiz getiri ne demek?

> Devlet tahvilinin faizi, risksiz kabul edilen getiridir. Bu faiz yükseldiğinde yatırımcı risk almadan daha çok kazanabildiği için hisseden beklediği getiri de yükselir ve hisselere olan ilgi azalabilir. Ayrıca şirketlerin gelecekteki kârları bugüne daha yüksek bir oranla indirgendiği için değerlemeler düşer. Faiz düştüğünde bu etki tersine döner.

Kaynak sayfası: `/makro` · Kimlik: `tahvil-faizi`

### 105. Haberler ve jeopolitik gelişmeler borsayı nasıl etkiler?

- Jeopolitik gelişmeler borsayı nasıl etkiler?
- Seçim dönemlerinde borsa neden dalgalanır?

> Piyasalar belirsizliği sevmez. Seçim, savaş, yaptırım ya da beklenmedik bir ekonomi kararı gibi gelişmeler yatırımcıların riskten kaçınmasına ve fiyatların kısa sürede sert hareket etmesine yol açabilir. Etki çoğu zaman haberin kendisinden çok, beklenenden ne kadar farklı olduğuna bağlıdır. Bu tür hareketlerin ne kadar süreceği önceden bilinemez.

Kaynak sayfası: `/makro` · Kimlik: `secim-jeopolitik`

## Diğer yatırım araçları (9 konu)

### 106. Altın yatırımı hisseden nasıl farklıdır?

- Altın mı borsa mı?
- Gram altın nasıl hesaplanır?

> Altın bir şirket değildir; kâr üretmez, temettü vermez. Değeri dünya altın fiyatına (ons, dolar cinsinden) ve dolar kuruna bağlıdır: gram altın = ons fiyatı × dolar kuru ÷ 31,1. İnsanlar altını daha çok belirsizlik ve enflasyon dönemlerinde değer saklamak için tutar. Hisse ise bir işletmenin büyümesine ortak olmaktır; hareketi şirketin kazancına bağlıdır.

Kaynak sayfası: `/makro` · Kimlik: `altin`

### 107. Yatırım fonu ve borsa yatırım fonu (ETF) nedir?

- Yatırım fonu nedir?
- ETF nedir?
- Fon mu hisse mi?

> Yatırım fonu, birçok yatırımcının parasını bir havuzda toplayıp profesyonel bir yöneticinin hisse, tahvil ya da altın gibi araçlara yatırmasıdır. Küçük bir tutarla onlarca varlığa birden ortak olursun; karşılığında yıllık yönetim ücreti ödersin. Borsa yatırım fonu (BYF, ETF) ise hisse gibi borsada alınıp satılan fondur ve genellikle bir endeksi izler. Fonlar TEFAS üzerinden de alınabilir.

Kaynak sayfası: `/rehber` · Kimlik: `fon`

### 108. Tahvil, bono ve Eurobond nedir?

- Tahvil nedir?
- Eurobond nedir?

> Tahvil, devlete ya da bir şirkete borç vermektir: belirli bir süre paranı kullanırlar, karşılığında sana faiz öderler ve vade sonunda anaparanı geri verirler. Vadesi bir yıldan kısa olana bono denir. Eurobond ise dolar ya da euro cinsinden çıkarılan tahvildir. Hisseden farkı, ortak değil alacaklı olmandır: getirisi baştan bellidir ama şirket büyüse de payın artmaz.

Kaynak sayfası: `/makro` · Kimlik: `tahvil`

### 109. VİOP ve vadeli işlem nedir?

- VİOP nedir?
- Vadeli işlem ne demek?

> VİOP, Borsa İstanbul'un vadeli işlem ve opsiyon piyasasıdır. Burada bir hisseyi, endeksi, dövizi ya da altını gelecekteki bir tarihte bugünden anlaşılan fiyattan alıp satmak için sözleşme yapılır. Küçük bir teminatla büyük tutarlı işlem yapılabildiği için (kaldıraç) hem kazanç hem kayıp katlanır; yatırdığın teminatın tamamını kısa sürede kaybedebilirsin. Deneyim gerektiren, yüksek riskli bir piyasadır.

Kaynak sayfası: `/rehber` · Kimlik: `viop`

### 110. Varant nedir?

- Varant nedir?

> Varant, bir hisseyi ya da endeksi belirli bir tarihte belirli bir fiyattan alma ya da satma hakkı veren, borsada işlem gören bir üründür. Küçük parayla büyük hareketlerden pay almayı sağlar, ama süresi vardır: beklediğin hareket vadeye kadar gerçekleşmezse yatırdığın paranın tamamı sıfırlanabilir. Bu yüzden hisseden çok daha risklidir.

Kaynak sayfası: `/rehber` · Kimlik: `varant`

### 111. Mevduat, repo ve para piyasası fonu nedir?

- Para piyasası fonu nedir?
- Hesabımda boşta duran parayı nasıl değerlendiririm?
- Mevduat mı borsa mı?

> Mevduat, paranı belirli bir süre bankaya yatırıp baştan belli bir faiz almaktır. Repo ve para piyasası fonları da benzer biçimde kısa vadeli, düşük riskli getiri sağlar; yatırım hesabında boşta duran parayı değerlendirmek için sık kullanılır. Getirileri baştan büyük ölçüde bellidir, hissedeki gibi büyüme potansiyeli ya da sert düşüş riski taşımazlar.

Kaynak sayfası: `/makro` · Kimlik: `mevduat-repo`

### 112. Bireysel emeklilik (BES) nedir?

- BES nedir?
- Bireysel emeklilikte devlet katkısı ne demek?

> BES, düzenli katkı payı ödeyerek emeklilik için birikim yaptığın sistemdir. Paran, seçtiğin emeklilik fonlarında (hisse, tahvil, altın gibi) değerlendirilir ve devlet ödediğin katkının belirli bir oranında katkı ekler. Sistemde belirli bir süre ve yaşa kadar kalmak gerekir; erken çıkışta devlet katkısının bir kısmı alınamaz ve kesinti yapılır. Güncel oran ve koşulları emeklilik şirketinden öğrenebilirsin.

Kaynak sayfası: `/rehber` · Kimlik: `bes`

### 113. Yurt dışı hisseleri (ABD borsaları) alınabilir mi?

- ABD hisseleri nasıl alınır?
- Nasdaq nedir?
- Burada yabancı hisseler var mı?

> Evet; yurt dışı işlem hizmeti veren aracı kurumlar üzerinden ABD ve Avrupa borsalarındaki hisseleri alabilirsin. Bu hisseler dolar ya da euro ile işlem gördüğü için kazancın hem hissenin hem de kurun hareketine bağlıdır. Vergi kuralları Borsa İstanbul hisselerinden farklıdır ve kazancı beyan etmen gerekebilir. Hisse Analizi yalnızca Borsa İstanbul verilerini kapsar.

Kaynak sayfası: `/rehber` · Kimlik: `yurt-disi`

### 114. Döviz ya da altın tutmak ile hisse almak arasındaki fark nedir?

- Dolar mı borsa mı?
- Döviz tutmak ile hisse almak arasındaki fark nedir?

> Döviz ve altın kendi başına gelir üretmez; kazanç yalnızca fiyatın değişmesinden gelir. Hisse ise kâr eden, büyüyebilen ve temettü dağıtabilen bir işletmedeki paydır; buna karşılık fiyatı daha sert dalgalanır ve şirkete özgü riskler taşır. Hangisinin daha çok kazandıracağı önceden bilinemez; çoğu yatırımcı bu yüzden birikimini farklı araçlara böler.

Kaynak sayfası: `/makro` · Kimlik: `doviz-yatirimi`

## Vergi ve masraf (2 konu)

### 115. Hisse alıp satarken hangi masraflar ödenir?

- Hisse alırken ne kadar komisyon ödenir?
- Borsada hangi masraflar var?

> Her alış ve satışta aracı kurumuna işlem tutarı üzerinden komisyon ödersin; oran kurumdan kuruma değişir ve genellikle on binde birkaç düzeyindedir, üstüne BSMV eklenir. Bazı kurumlar hesap işletim ya da saklama ücreti de alabilir. Sık al-sat yapıldığında bu küçük kesintiler birikip getiriyi belirgin biçimde azaltır. Güncel oranları aracı kurumunun ücret tarifesinden öğrenebilirsin.

Kaynak sayfası: `/rehber` · Kimlik: `komisyon`

### 116. Hisse kazancından ve temettüden vergi ödenir mi?

- Hisse satınca vergi ödenir mi?
- Temettüden vergi kesilir mi?
- Stopaj nedir?

> Borsa İstanbul'daki hisselerin alım satım kazancında vergi, aracı kurumun yaptığı kesintiyle (stopaj) ödenir; bu oran uzun süredir çoğu hisse için yüzde 0 olarak uygulanıyor. Temettüde ise ödeme sırasında stopaj kesilir ve hesabına net tutar geçer. Yıllık temettü gelirin belirli bir sınırı aşarsa ayrıca beyanname vermen gerekebilir. Vergi oranları ve sınırlar zamanla değişir; güncel durumu aracı kurumundan ya da bir mali müşavirden teyit et.

Kaynak sayfası: `/rehber` · Kimlik: `vergi`

## Risk ve güvenlik (9 konu)

### 117. Borsada para kaybedilir mi? Risk nedir?

- Borsada para kaybedilir mi?
- Borsa kumar mı?
- Şirket batarsa hisseme ne olur?

> Evet, kaybedilebilir. Hisse fiyatı aldığın fiyatın altına düşebilir ve yeniden yükselmesinin garantisi yoktur; şirket iflas ederse yatırımın tamamı gidebilir. Risk, sonucun beklediğinden farklı çıkma ihtimalidir. Bu yüzden genel kabul, yakın zamanda ihtiyaç duyacağın ya da borç aldığın parayla hisse alınmamasıdır. Riski tamamen yok etmek mümkün değildir, ama çeşitlendirme ve uzun vade ile azaltılabilir.

Kaynak sayfası: `/rehber` · Kimlik: `risk`

### 118. Çeşitlendirme ve portföy nedir?

- Portföy nedir?
- Çeşitlendirme ne demek?
- Portföyde kaç hisse olmalı?

> Portföy, sahip olduğun yatırımların tamamıdır. Çeşitlendirme, parayı tek bir hisseye değil farklı şirketlere, sektörlere ve varlık türlerine bölmektir: 'bütün yumurtaları aynı sepete koymamak'. Böylece birinde yaşanan kötü gelişme bütün birikimini etkilemez. Aynı sektörden beş hisse almak gerçek bir çeşitlendirme sayılmaz, çünkü hepsi aynı olaydan etkilenir.

Kaynak sayfası: `/rehber` · Kimlik: `cesitlendirme`

### 119. Uzun vadeli yatırım ile al-sat (trade) farkı nedir?

- Uzun vadeli yatırım nedir?
- Al-sat ile yatırım farkı nedir?

> Uzun vadeli yatırımcı, şirketin yıllar içinde büyümesine ortak olmak için hisseyi uzun süre tutar; günlük iniş çıkışlarla ilgilenmez. Al-sat yapan kişi ise kısa süreli fiyat hareketlerinden kazanmaya çalışır; bu daha çok zaman, deneyim ve komisyon gerektirir. İkisi farklı işlerdir: hangisini yaptığını bilmek, düşüşte panikle karar vermeyi önler.

Kaynak sayfası: `/rehber` · Kimlik: `uzun-vade`

### 120. Düzenli alım (maliyet ortalaması) nedir?

- Maliyet ortalaması nedir?
- Her ay düzenli alım yapmak ne demek?

> Düzenli alım, fiyat ne olursa olsun belirli aralıklarla (örneğin her ay) aynı tutarda alım yapmaktır. Fiyat düşükken daha çok, yüksekken daha az hisse almış olursun ve ortalama maliyetin dengelenir. 'En doğru anı' tutturma derdini ortadan kaldırır, ama zararı önleme garantisi vermez. Maliyet, aldığın hisselerin ortalama alış fiyatıdır.

Kaynak sayfası: `/rehber` · Kimlik: `duzenli-alim`

### 121. Tüyo, manipülasyon ve dolandırıcılıktan nasıl korunulur?

- Telegram gruplarındaki tüyolara güvenilir mi?
- Manipülasyon nedir?
- Dolandırıcılardan nasıl korunurum?

> Sosyal medya ya da mesaj gruplarında 'bu hisse uçacak', 'garantili kazanç' diyenler çoğu zaman elindeki hisseyi sana satmaya çalışır; fiyatı şişirip satmak manipülasyondur ve suçtur. Kimse kazancı garanti edemez. Paranı yalnızca SPK'dan yetkili kurumlardaki kendi adına açılmış hesaba yatır; kişilere para gönderme. Kurumun yetkili olup olmadığını SPK'nın sitesinden, haberin doğruluğunu KAP'tan kontrol edebilirsin.

Kaynak sayfası: `/rehber?konu=kap` · Kimlik: `manipulasyon`

### 122. Aracı kurum batarsa hisselerime ne olur? (SPK, MKK, Takasbank)

- Aracı kurum batarsa hisselerime ne olur?
- SPK nedir?
- MKK nedir?

> Hisselerin aracı kurumun değil, senin adına Merkezi Kayıt Kuruluşu'nda (MKK) kayıtlıdır; kurum batsa bile hisseler sana aittir ve başka kuruma taşınabilir. SPK piyasayı denetleyen devlet kurumudur, Takasbank ise alım satımların para ve hisse aktarımını yapar. Ayrıca Yatırımcı Tazmin Merkezi belirli bir tutara kadar güvence sağlar. Hisselerini MKK'nın e-Yatırımcı uygulamasından kendin de görebilirsin.

Kaynak sayfası: `/rehber` · Kimlik: `guvence`

### 123. FOMO ve panik satış nedir? Yatırımcı psikolojisi

- FOMO nedir?
- Panik satış ne demek?
- Yatırımcı psikolojisi neden önemli?

> FOMO, 'fırsatı kaçırıyorum' korkusuyla, fiyat hızla yükselirken incelemeden alım yapmaktır. Panik satış ise düşüşte korkuya kapılıp plansızca satmaktır. İkisi de kararı verilerle değil duyguyla vermek anlamına gelir ve çoğu zaman pahalıya alıp ucuza satmayla sonuçlanır. Almadan önce neden aldığını ve hangi durumda satacağını yazmak, bu tuzaklara karşı yaygın bir yöntemdir.

Kaynak sayfası: `/rehber` · Kimlik: `psikoloji`

### 124. Hissem zararda, 'maliyetlenmek' ve 'zarar satmamak' ne demek?

- Maliyetlenmek ne demek?
- Kâğıt üzerinde zarar ne demek?
- Ortalama düşürmek riskli mi?

> Zarar, hisseyi satana kadar kâğıt üzerindedir; ama bu, fiyatın alış fiyatına geri döneceği anlamına gelmez. Maliyetlenmek (ortalama düşürmek), düşen hisseden daha fazla alıp ortalama maliyeti aşağı çekmektir; hisse toparlanırsa işe yarar, düşüş sürerse zararı büyütür. Burada önemli soru alış fiyatın değil, şirketin bugünkü durumudur: düşüşün nedeni geçici mi, kalıcı mı? Hangi hissenin satılacağına dair öneri veremem.

Kaynak sayfası: `/rehber` · Kimlik: `zarardaki-hisse`

### 125. Kâr ve zarar nasıl hesaplanır? Yüzde getiri nedir?

- Kâr zarar nasıl hesaplanır?
- Yüzde getiri nedir?
- Yüzde 50 düşen hisse kaç yükselirse eski fiyatına döner?

> Getiri, satış fiyatı ile alış fiyatı arasındaki farkın alış fiyatına oranıdır. 50 TL'ye alıp 60 TL'ye sattığın hissede getiri yüzde 20'dir. Gerçek kazancı bulmak için komisyonları düşer, aldığın temettüleri eklersin. Dikkat edilmesi gereken bir ayrıntı: yüzde 50 düşen bir hissenin eski fiyatına dönmesi için yüzde 100 yükselmesi gerekir.

Kaynak sayfası: `/rehber` · Kimlik: `getiri-hesabi`

## Hisse Analizi'ni kullanmak (13 konu)

### 126. Hisse Analizi'ndeki fiyatlar canlı mı?

- Fiyatlar canlı mı?
- Fiyat neden aracı kurumumdakinden farklı?

> Hayır. Hisse Analizi'ndeki fiyatlar yaklaşık 15 dakika gecikmelidir; anlık fiyat için aracı kurumunun ekranına bakman gerekir. Veri sağlayıcıya geçici olarak ulaşılamazsa son geçerli veri, tarihi ve gecikme uyarısıyla birlikte gösterilir.

Kaynak sayfası: `/rehber?konu=seans` · Kimlik: `veri-gecikmesi`

### 127. Takip listesi ve alarm ne işe yarar?

- Takip listesi ne işe yarar?
- Alarm ne işe yarar?

> Takip listesi, ilgilendiğin hisseleri tek yerde toplayıp fiyatlarını ve haberlerini kolayca izlemeni sağlar; bir hisseyi listeye eklemek onu satın almak demek değildir. Alarm ise belirlediğin koşul gerçekleştiğinde (örneğin fiyat bir seviyeyi geçtiğinde) sana haber verir, böylece sürekli ekrana bakman gerekmez.

Kaynak sayfası: `/alarmlar` · Kimlik: `takip-listesi`

### 128. Hisse taraması (screener) nedir?

- Hisse taraması nedir?
- Belirli ölçütlere uyan hisseleri nasıl bulurum?

> Tarama, yüzlerce hisseyi senin belirlediğin ölçütlere göre süzmektir: örneğin 'F/K'sı 10'un altında, temettü verimi yüzde 5'in üstünde olan BIST 100 hisseleri'. Tek tek bakmak yerine koşullara uyanları listeler. Çıkan liste bir başlangıç noktasıdır, öneri değildir; her şirketi ayrıca incelemek gerekir.

Kaynak sayfası: `/tarama` · Kimlik: `tarama`

### 129. Şirket analiz karnesi ne anlatır?

- Analiz karnesi nedir?
- Karne puanı ne anlatır?

> Analiz karnesi, bir şirketin kârlılık, büyüme, finansal sağlık ve değerleme göstergelerini sabit bir ölçekle 1-5 arası puanlar. Her göstergenin yanında geçen yılki değeri, sektör medyanı ve düz cümleyle anlamı yazar. Büyüme, enflasyon düşüldükten sonra puanlanır. Aynı sayılar her zaman aynı puanı verir; teknik al/sat sinyali karneye girmez. Karne al ya da sat önerisi değildir; şirketin hangi alanda güçlü ya da zayıf göründüğünü hızlıca görmeni sağlar.

Kaynak sayfası: `/rehber` · Kimlik: `karne`

### 130. Teknik özetteki 'güçlü al / sat' ne demek?

- Teknik özette 'güçlü al' ne demek?
- Al sinyali öneri mi?

> Teknik özet, hareketli ortalamalar ve RSI gibi göstergelerin kaç tanesinin yukarı, kaç tanesinin aşağı yönü gösterdiğini sayıp tek bir etikete çevirir. 'Al' ya da 'sat' yazması bir öneri değildir; yalnızca göstergelerin çoğunluğunun o an hangi yönü gösterdiğini anlatır ve geçmiş fiyata dayanır.

Kaynak sayfası: `/rehber` · Kimlik: `teknik-ozet`

### 131. Hisse Analizi neden al-sat önerisi vermez?

- Neden öneri vermiyorsun?
- Yatırım tavsiyesi neden verilmiyor?

> Yatırım tavsiyesi vermek, kişinin gelirini, birikimini ve risk tercihini bilerek yapılması gereken ve SPK'dan yetki gerektiren bir iştir. Hisse Analizi ve asistanı yalnızca verileri gösterir ve nasıl hesaplandığını açıklar; hangi hissenin alınacağına ya da satılacağına dair görüş bildirmez. Karar ve sorumluluk yatırımcıya aittir.

Kaynak sayfası: `/rehber` · Kimlik: `yatirim-tavsiyesi`

### 132. Asistan neler yapabilir?

- Neler yapabilirsin?
- Sana ne sorabilirim?

> Borsa ve piyasa kavramlarını sade bir dille açıklarım, bir hissenin fiyatını, finansal oranlarını, bilanço kalemlerini, KAP bildirimlerini ve haberlerini getiririm, bir oranın bu uygulamada nasıl hesaplandığını gösteririm ve faiz, enflasyon, kur gibi makro verileri özetlerim. Her bilginin yanında kaynağını numarayla veririm. Al, sat ya da tut önerisi ve fiyat tahmini vermem.

Kaynak sayfası: `/rehber` · Kimlik: `asistan-neler-yapar`

### 133. Hisse Analizi verileri nereden geliyor?

- Veriler nereden geliyor?
- Bu veriler güvenilir mi?

> Şirket bildirimleri ve finansal tablolar Kamuyu Aydınlatma Platformu'ndan (KAP), enflasyon ve faiz verileri TÜİK ve Merkez Bankası'ndan (TCMB) gelir. Fiyatlar yaklaşık 15 dakika gecikmelidir. Oranların çoğu KAP'taki tablolardan uygulamanın kendisi tarafından hesaplanır; her sayfada verinin kaynağı ve tarihi gösterilir. Bir sayının nasıl hesaplandığını sorarsan formülünü gösterebilirim.

Kaynak sayfası: `/rehber` · Kimlik: `veri-kaynaklari`

### 134. Hisse sayfasında neler var?

- Hisse sayfasında neler var?
- Hisseye not ekleyebilir miyim?

> Her hissenin sayfasında fiyat grafiği ve fiyat özeti, şirket profili, analiz karnesi, finansal oranlar ve tablolar, temettü geçmişi, KAP bildirimleri, haberler, teknik göstergeler, ortaklık yapısı ile sektör karşılaştırması ve benzer şirketler bulunur. Temel analiz ve teknik analiz için ayrı sekmeler vardır. Hisseye kendi notunu da ekleyebilirsin.

Kaynak sayfası: `/rehber` · Kimlik: `hisse-sayfasi`

### 135. Grafikte dönem ve para birimi nasıl değiştirilir?

- Grafiği dolar bazında nasıl görürüm?
- Grafikte dönemi nasıl değiştiririm?

> Fiyat grafiğinin üstündeki düğmelerle dönemi (örneğin 1 ay, 1 yıl, 5 yıl) seçebilirsin. Grafiği TL yerine dolar bazında da görebilirsin; bu, hissenin kur etkisinden arındırılmış gidişini gösterir. TL bazında çok yükselmiş görünen bir hisse, kur da yükseldiyse dolar bazında yatay kalmış olabilir.

Kaynak sayfası: `/rehber` · Kimlik: `grafik-kullanimi`

### 136. Alarm bildirimleri nasıl gelir?

- Alarm bildirimi neden gelmiyor?
- KAP bildirimi için alarm kurabilir miyim?

> Alarmlar sayfasında bir hisse için fiyat ya da KAP bildirimi koşulu tanımlarsın. Koşul gerçekleştiğinde, tarayıcında bildirim izni verdiysen ekranına bildirim gelir. Bildirim gelmiyorsa tarayıcının ve işletim sisteminin bildirim izinlerini kontrol et. Fiyatlar gecikmeli olduğu için fiyat alarmları da birkaç dakika gecikmeyle tetiklenebilir.

Kaynak sayfası: `/alarmlar` · Kimlik: `bildirimler`

### 137. Sayfa düzenini nasıl özelleştiririm? (Sayfalarım)

- Sayfa düzenini nasıl özelleştiririm?
- Arama kısayolu nedir?

> Geniş ekranda 'Özelleştir' düğmesiyle kartları sürükleyip yerini ve boyutunu değiştirebilirsin. Sayfalarım bölümünde, istediğin kartlardan kendi sayfanı oluşturabilirsin. Arama kutusunu her yerden Ctrl+K (Mac'te ⌘K) ya da / tuşuyla açıp hisse, tarama, makro bölümü ve kavram arayabilirsin. Düzenin ve takip listen tarayıcında saklanır.

Kaynak sayfası: `/rehber?konu=kisayollar` · Kimlik: `sayfalarim`

### 138. Makro Ekonomi sayfasında neler var?

- Makro sayfasında neler var?
- Enflasyon ve faiz verilerini nerede görürüm?

> Makro Ekonomi sayfasında Merkez Bankası politika faizi ve karar tarihleri, yıllık ve aylık enflasyon, dolar/TL kuru, gram ve ons altın, Brent petrol, tahvil faizleri ve yaklaşan veri açıklamalarını gösteren ekonomik takvim bulunur. Bu veriler tek tek hisselerden bağımsız olarak piyasanın genel yönünü anlamaya yardımcı olur.

Kaynak sayfası: `/makro` · Kimlik: `makro-sayfasi`
