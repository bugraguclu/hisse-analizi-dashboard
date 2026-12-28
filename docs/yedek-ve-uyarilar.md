# Yedek ve uyarılar

Sunucuda iki cron işi çalışır; ikisini de [`deploy/setup-oracle.sh`](../deploy/setup-oracle.sh) kurar.

| İş | Ne zaman | Günlük dosyası |
|---|---|---|
| `scripts/backup.sh` — veritabanı yedeği | Her gece 04:30 | `~/backups/backup.log` |
| `scripts/watchdog.py` — bekçi: siteyi, arka plan işlerini, yedeği ve diski denetler | 5 dakikada bir | `~/backups/watchdog.log` |

Kurulumdan sonra yalnızca sunucudaki yedek alınır. Sunucu dışı kopya, geri yükleme denemesi ve uyarı mesajları `.env` doldurulana kadar **kapalıdır**. Daha önce kurulmuş bir sunucuda `.env` kendiliğinden değişmez: aşağıdaki satırları elle ekleyin. İçinde `$`, `#` veya boşluk olan değerleri tek tırnak içine yazın.

İki iş de Docker'ı `sudo` olmadan çağırır; cron kullanıcısı `docker` grubunda olmalıdır. Betik her çalıştığında bu iki cron satırını standart haline getirir, diğer satırlara dokunmaz.

## Yedek

Her çalışmada veritabanı kopyalanır, sıkıştırılır ve dosyanın eksiksiz olduğu denetlenir. Sonuç `~/backups/status.json` dosyasına yazılır; bekçi bu dosyayı okur.

14 günden eski yedekler çalışmanın sonunda silinir. İki istisna var:

- **Yeni yedek şüpheliyse hiçbir şey silinmez:** kopya alınamadıysa, geri yüklenemediyse ya da boyutu eldeki en büyük yedeğin yarısından küçükse. Son durum genellikle veri kaybı demektir. Veritabanı gerçekten küçüldüyse eski yedekleri başka bir klasöre taşıyın; sonraki çalışma normale döner.
- **Başka bir adım hata verdiyse** (örneğin sunucu dışına gönderme) eski yedekler yine silinir, ama en yeni 7 yedek her durumda kalır.

Gece çalışması 6 saatte bitmezse durdurulur. Yarıda kesilen bir çalışmanın bıraktığı geçici dosyaları ve geçici veritabanını sonraki gece temizler.

`BACKUP_VERIFY=weekly` (haftada bir) ya da `always` (her gece) seçilirse yedek geçici bir veritabanına geri yüklenir, temel tablolar denetlenir ve geçici veritabanı silinir. Diskte veritabanının iki katı boş yer gerekir.

### Sunucu dışına kopya

Sunucu kaybolursa oradaki yedekler de kaybolur. Bu yüzden şifreli bir kopyanın başka bir yerde durması önerilir.

1. **Anahtarı kendi bilgisayarınızda üretin**, sunucuda değil. [age](https://github.com/FiloSottile/age) gerekir:

   ```bash
   age-keygen -o yedek-anahtari.txt
   ```

   Komut `age1…` ile başlayan açık anahtarı ekrana yazar. `yedek-anahtari.txt` gizli anahtardır: parola yöneticisinde ve ikinci bir yerde saklayın, sunucuya hiç koymayın. **Bu dosya kaybolursa sunucu dışındaki yedekler açılamaz.**
2. **Sunucuya araçları kurun:** `sudo apt-get install age rclone`
3. **Hedefi tanımlayın:** `rclone config` ile bir hedef ekleyin (nesne deposu, SFTP, bulut disk…). Bunu cron'u çalıştıran kullanıcıyla yapın. `rclone lsd <ad>:` hata vermemelidir.
4. **`.env` dosyasına yazın:**

   ```bash
   BACKUP_RCLONE_REMOTE=<ad>:<klasör>
   BACKUP_AGE_RECIPIENT=<age1… ile başlayan açık anahtar>
   BACKUP_VERIFY=weekly
   ```

5. **Bir kez elle çalıştırın:** `scripts/backup.sh ~/backups 14`. Çıktıda iki `Uploaded` satırı görünmelidir.

Veritabanıyla birlikte `.env` de şifrelenip gönderilir, çünkü yönetici anahtarı ve bildirim anahtarları veritabanında değildir. Açık anahtar yoksa hiçbir şey gönderilmez. Hedefte 35 günden eski kopyalar silinir (`BACKUP_REMOTE_RETENTION_DAYS`), en yeni 7 kopya her durumda kalır.

## Uyarı kanalları

En az birini `.env` içinde doldurun. Birden fazlası da olabilir; mesaj hepsine gönderilir.

| Kanal | Ayar |
|---|---|
| ntfy (telefon bildirimi) | `ALERT_NTFY_URL`; korumalı konu için ayrıca `ALERT_NTFY_TOKEN` |
| Telegram | `ALERT_TELEGRAM_BOT_TOKEN` ve `ALERT_TELEGRAM_CHAT_ID` |
| E-posta | `ALERT_EMAIL_TO`; `SMTP_*` ayarlarıyla gönderilir, `ENABLE_REAL_EMAIL` gerekmez |
| Webhook (Slack, Discord) | `ALERT_WEBHOOK_URL` |

ntfy'nin herkese açık sunucusunda konu adını bilen herkes mesajları okuyabilir; tahmin edilemeyecek bir ad seçin.

```bash
python3 scripts/watchdog.py --test-message   # kanallara deneme mesajı gönderir
python3 scripts/watchdog.py --dry-run        # bütün denetimleri gösterir, mesaj göndermez
```

- Bir sorun bir kez bildirilir ve sürdükçe 24 saatte bir hatırlatılır. Üst üste üç tur sorunsuz geçince "Düzeldi" mesajı gelir. Mesaj hiçbir kanala ulaşmazsa sonraki turda yeniden denenir. Kanal yoksa sorunlar yalnızca günlük dosyasına, 24 saatte bir yazılır.
- Yarım kalmış bir kanal (örneğin `ALERT_TELEGRAM_CHAT_ID` boş) mesaj göndermez. Çalışan başka kanal yoksa ve bildirilecek bir sorun varsa yaşam sinyali de gönderilmez, böylece dışarıdaki izleme hizmeti sizi uyarır. Kurulumdan sonra `--test-message` ile deneyin.
- Sunucunun kendisi kapanırsa bekçi de susar. Bunu fark etmek için dışarıdaki bir izleme hizmetinin adresini `ALERT_HEARTBEAT_URL` alanına yazın: bekçi her turda bu adrese istek gönderir, istek gelmezse hizmet sizi uyarır.
- Bir denetimi kapatmak için adını `ALERT_IGNORE` alanına yazın (örnek: `job.macro.*`). Adlar `--dry-run` çıktısındadır.

## Uyarılar ne anlama gelir?

Docker, veritabanı, uygulama ya da arka plan işleri durduğunda yalnızca asıl neden bildirilir; ona bağlı denetimler bekletilir. Kesinti bittikten sonra, sunucu kapalı kaldıysa da açıldıktan sonra, işlere arayı kapatmaları için 30 dakika tanınır. İş kayıtları okunabiliyorsa bekletme en çok 2 saat sürer.

| Mesajdaki ad | Denetim adı | Anlamı | İlk bakılacak yer |
|---|---|---|---|
| Docker | `docker` | Docker çalışmıyor ya da cron kullanıcısının izni yok | `docker ps` |
| Veritabanı | `db.ready` | PostgreSQL yanıt vermiyor | `docker compose logs db`, disk doluluğu |
| Uygulama sunucusu | `api.ready` | API veritabanına bağlanamıyor ya da kapalı | `docker compose logs app` |
| Site | `site.public` | Uygulama çalışıyor ama site dışarıdan açılmıyor (alan adı, sertifika, Caddy ya da arayüz) | Caddy ve arayüz günlükleri |
| Arka plan işleri | `worker.heartbeat` | Verileri toplayan servis durdu ya da bir işi çöktü | `docker compose logs worker` |
| Arka plan servisi | `worker.restarts` | Servis son bir saatte en az 3 kez çöküp yeniden başladı | `docker compose logs worker`, sunucunun boş belleği |
| Veritabanındaki iş kayıtları | `db.query` | Veritabanı açık ama iş kayıtları okunamıyor | `docker compose logs migrate db` |
| KAP bildirimleri, Veri kaynağı | `poll.*` | Kaynak üst üste alınamadı ya da KAP bir saattir güncellenmedi | Kaynağın sitesi, worker günlüğü |
| Fiyat güncellemesi, Döviz kurları, Haber toplama… | `job.*` | Zamanlanmış iş vaktinde tamamlanmadı, takıldı ya da üst üste başarısız oldu. Hafta sonları ve borsa tatilleri hesaba katılır | Worker günlüğünde işin adı |
| Borsa duyurusu sitede eksik | `calendar.site_notices` | Borsa İstanbul'un bir duyurusu yayımlandı ama canlı sitede yok | Mesajdaki KAP bağlantısı, worker günlüğü, [borsa takvimi](borsa-takvimi.md) |
| Resmî tatiller sitede farklı | `calendar.site_days` | Resmî tablodaki bir gün sitede farklı ve 80 dakikadır düzelmedi | [Borsa takvimi](borsa-takvimi.md) |
| Takvim ile gerçek işlemler | `calendar.trading` | Site açık derken işlem geçmiyor ya da kapalı derken geçiyor | Borsa İstanbul duyuruları; gerekirse elle düzeltme |
| Doğrulanmayan takvim değişikliği | `calendar.confirmation` | Resmî kaynakta bir gün değişti, ama Nemotron farklı okudu ya da 10 dakikadır yanıt vermiyor; site eski kaydı gösteriyor | Mesajdaki belgeyi okuyun, `--approve` ya da `--reject` ile karar verin ([borsa takvimi](borsa-takvimi.md)) |
| Okunamayan borsa duyurusu | `calendar.unread_notice` | Duyuru tüm piyasayı ilgilendiriyor ama kesin okunamadı | Duyuruyu okuyun, `--day` ve `--ack` ile işleyin |
| Resmî tatil tablosu, Borsa İstanbul duyuruları, Gelecek yılın tatil tablosu, Borsa takvimi | `calendar.*` | Resmî kaynak okunamıyor, yeni yılın tablosu yok ya da takvim güncellenmiyor | Kaynağın sitesi, worker günlüğü |
| Fiyatların güncelliği ve tutarlılığı… | `quality.*` | Günlük veri kontrolünün son çalışması sorun buldu | Sitedeki veri durumu, `/data/quality` |
| Bildirim gönderimi | `notifications` | Son 24 saatte bazı bildirimler bütün denemelere rağmen gönderilemedi | SMTP ayarları, worker günlüğü |
| Sunucu diski | `disk` | Disk yüzde 85'ten fazla dolu; yüzde 93'te yeniden uyarır | `df -h`, `docker system df` |
| Veritabanı yedeği | `backup.local` | 26 saattir başarılı yedek yok | `~/backups/backup.log` |
| Son yedekleme | `backup.run` | Son yedekleme bir adımda hata verdi; adım mesajda yazar | `~/backups/backup.log` |
| Yedeğin sunucu dışına kopyalanması | `backup.offsite` | 26 saattir dışarıya kopya gitmedi | `rclone lsd <ad>:`, `backup.log` |
| Yedeğin geri yükleme denemesi | `backup.verify` | Deneme zamanında başarılı olmadı (haftalıkta 8 gün, her gecede 26 saat) | `backup.log`, boş disk alanı |
| Disk ve yedek kontrolü, Uygulama kontrolü | `watchdog.*` | Bekçinin kendi denetimi hata verdi | `~/backups/watchdog.log` |

## Geri yükleme provası

Açılamayan yedek, yedek değildir. Ayda bir, kendi bilgisayarınızda deneyin; gizli anahtar sunucuya gitmez ve canlı site etkilenmez. Depo, Docker, `age` ve `rclone` gerekir; rclone hedefi bu bilgisayarda da tanımlı olmalıdır. Depoda `.env` yoksa önce `cp .env.example .env` çalıştırın.

```bash
docker compose up -d db
rclone lsf <ad>:<klasör>                                   # dosya adlarını listeler
rclone copy <ad>:<klasör>/hisse_analizi-<zaman>.sql.gz.age .
scripts/restore.sh --identity <yol>/yedek-anahtari.txt \
  --target-db hisse_prova hisse_analizi-<zaman>.sql.gz.age
```

`Restore check passed.` satırı görünmelidir. Ayar dosyasının da açıldığını deneyin, sonra her şeyi silin:

```bash
rclone copy <ad>:<klasör>/env-hisse_analizi-<zaman>.age .
age -d -i <yol>/yedek-anahtari.txt env-hisse_analizi-<zaman>.age > /dev/null && echo tamam
docker compose exec db dropdb -U hisse hisse_prova
rm hisse_analizi-<zaman>.sql.gz.age env-hisse_analizi-<zaman>.age
```

## Gerçek geri yükleme

`scripts/restore.sh` dolu bir veritabanının üzerine yazmaz. Yedek yeni bir veritabanına yüklenir, sonra uygulama ona geçirilir:

1. `scripts/restore.sh --target-db hisse_yeni ~/backups/hisse_analizi-<zaman>.sql.gz` — eski veritabanı silinmiş ya da bozulmuş olsa da çalışır. Diskte yedeğin açılmış halinin iki katı boş yer gerekir.
2. `.env` içinde `POSTGRES_DB=hisse_yeni` yazın.
3. Servisleri yeniden oluşturun: `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d`
4. Siteyi denetleyin. Eski veritabanı yerinde durur; emin olunca silebilirsiniz.

Yedekten sonra toplanan veriler geri yüklenen veritabanında yoktur; alarm ve notlardaki son değişiklikler de buna dahildir. Yedek adları veritabanı adıyla başladığı için eski adlı yedekler artık kendiliğinden silinmez.

Sunucu tümden kaybolduysa önce yeni sunucuyu kurun. Şifreli yedeği kendi bilgisayarınızda `age -d` ile açın ve açılmış `.sql.gz` dosyasını sunucuya kopyalayın; gizli anahtarı kopyalamayın. Eski `.env` içindeki `ADMIN_API_KEY` ve `VAPID_*` değerlerini de yeni `.env` dosyasına taşıyın: bildirim anahtarları değişirse kullanıcıların alarm izinleri geçersiz olur.
