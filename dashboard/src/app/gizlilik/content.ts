import type { Locale } from "../../lib/i18n";

/**
 * Text of the privacy page. It states what the code does, so change it together with:
 * - browser: lib/local-store, lib/notes, lib/pwa/service-worker.ts, the `locale` and
 *   `hisse.customLayouts` cookies
 * - server: src/api/routers_me.py, src/core/mutations.py (48 h receipts), PUSH_RETENTION_DAYS
 * - assistant: src/services/assistant/engine.py (build_messages, log lines), LLM_BASE_URL
 * - counter: lib/usage-beacon.ts, src/api/routers_stats.py
 * - logs: src/api/middleware.py, docker-compose.prod.yml (log rotation), src/api/limiter.py
 *   (addresses in memory, REDIS_URL), src/api/routers_client_errors.py (CLIENT_ERROR_RETENTION_DAYS)
 * - others: the Content-Security-Policy in next.config.ts, src/adapters
 * - backups: scripts/backup.sh (14 days, BACKUP_REMOTE_RETENTION_DAYS)
 * - iOS app: mobile/lib/storage.ts, device.ts, notesStore.ts, cache.ts, app/asistan.tsx; the same
 *   answers are in mobile/app.json (privacyManifests) and docs/ios-yayin.md
 */

/** Day the text was last checked against the code. */
export const PRIVACY_UPDATED = "2026-12-26";

export type PrivacySection = {
  id: "summary" | "browser" | "server" | "assistant" | "counter" | "logs" | "others" | "backups" | "ios" | "delete";
  title: string;
  lead?: string;
  items: readonly string[];
};

export type PrivacyContent = {
  title: string;
  description: string;
  updated: string;
  sections: readonly PrivacySection[];
};

export const PRIVACY: Record<Locale, PrivacyContent> = {
  tr: {
    title: "Gizlilik",
    description: "Bu web sitesini ve iOS uygulamasını kullanırken hangi bilgilerin nerede tutulduğu, kime gittiği ve nasıl silineceği.",
    updated: "Son güncelleme",
    sections: [
      {
        id: "summary",
        title: "Kısaca",
        items: [
          "Üyelik yok. Adınızı, e-postanızı veya telefonunuzu sormuyoruz.",
          "Sitede reklam ve başka şirketlerin izleme kodu yok.",
          "Takip listeleriniz, sayfa düzenleriniz ve çizimleriniz tarayıcınızda durur. Notlarınız ve alarmlarınız sunucuya da kaydedilir.",
          "Asistana yazdıklarınız yanıt üretmek için NVIDIA'ya gönderilir.",
          "Sunucu, gelen isteklerin IP adresini kayda yazar.",
        ],
      },
      {
        id: "browser",
        title: "Tarayıcınızda duranlar",
        lead: "Bunlar kullandığınız tarayıcıya kaydedilir ve siz silene kadar orada kalabilir.",
        items: [
          "Takip listeleri, son baktığınız hisseler, sayfa düzenleri, grafik ayarları, çizimler ve girdiğiniz ortalama maliyetler.",
          "Fiyatları ve KAP sayfasındaki filtre sayılarını göstermek için takip listenizdeki hisse kodları sunucumuza gönderilir, ama orada kaydedilmez.",
          "Dil ve tema gibi tercihler.",
          "Notlarınızın ve alarmlarınızın bir kopyası ile bağlantı yokken yapıp henüz gönderilmemiş değişiklikler.",
          "Çevrimdışı kullanım için son piyasa özeti ve açtığınız sayfaların kopyaları (en çok 40 sayfa).",
          "Çalışma alanının yerel yedekleri ve geri dönüş kopyaları.",
          "Not, alarm veya bildirim kullanırsanız rastgele üretilen bir cihaz anahtarı. Üyelik olmadığı için sunucu kayıtlarınızı bu anahtarla bulur.",
          "İki çerez: biri dil seçiminizi, diğeri düzenini değiştirdiğiniz sayfaları hatırlar. Süreleri bir yıldır.",
        ],
      },
      {
        id: "server",
        title: "Sunucuya kaydedilenler",
        lead: "Not, alarm veya bildirim özelliğini kullanmazsanız bu kayıtlar oluşmaz.",
        items: [
          "Cihaz: Anahtarın kendisi saklanmaz, yalnızca ondan hesaplanan bir özet saklanır. Yanında bildirim dili, ilk kayıt ve son kullanım zamanı durur.",
          "Notlar: Metin şifrelenmeden saklanır; sunucuyu yöneten kişi teknik olarak okuyabilir. Notlara şifre veya hesap bilgisi yazmayın.",
          "Alarmlar: Seçtiğiniz hisse, koşul ve son çalma zamanı saklanır. Tamamlanan bildirim kayıtları 30 gün sonra silinir.",
          "Bildirim izni: Tarayıcınızın bildirim için verdiği adres ve şifreleme anahtarları saklanır.",
        ],
      },
      {
        id: "assistant",
        title: "Asistana sorduğunuz sorular",
        lead: "Yanıtları NVIDIA'nın sunduğu bir yapay zekâ modeli yazar. Sorunuz önce bizim sunucumuza, oradan NVIDIA'ya gider.",
        items: [
          "Gönderilenler: sorunuz, aynı sohbetteki son mesajlar, açık olan sayfa ve hisse, dil ve takip listelerinizdeki hisse kodları (en çok 40).",
          "Takip listesi, soru onunla ilgili olmasa da gönderilir.",
          "IP adresinizi, cihaz anahtarınızı ve notlarınızı NVIDIA'ya göndermeyiz.",
          "Sorunun ve yanıtın metnini sunucumuza kaydetmeyiz. Sorunun uzunluğu, dili, kullanılan veri araçları ve yanıt süresi gibi bilgiler kayda geçer.",
          "Sohbet, sayfayı yenilediğinizde ekrandan silinir.",
          "NVIDIA'nın aldığı metni nasıl işlediğini kendi kuralları belirler. Asistana kişisel bilgi yazmayın.",
        ],
      },
      {
        id: "counter",
        title: "Ziyaret sayacı",
        lead: "Siteyi günde kaç tarayıcının açtığını çerez kullanmadan sayarız.",
        items: [
          "Tarayıcınız her gün yeni bir rastgele numara üretir ve gün boyunca saklar. Sayaç kayıtlarından farklı günler birbirine bağlanamaz.",
          "Numarayla birlikte o günkü sayfa açma sayısı, sitenin ekranda kaldığı süre, ilk ve son ziyaret saati ve daha önce gelip gelmediğiniz saklanır.",
          "Hangi bölümün kaç kez açıldığı ayrıca sayılır. Hangi hisseye baktığınız sayaca yazılmaz.",
          "Sayaç kaydında IP adresi, tarayıcı bilgisi veya cihaz anahtarı yoktur.",
          "Tarayıcınızda “Do Not Track” veya “Global Privacy Control” açıksa sayaç çalışmaz.",
          "Bu kayıtlar için henüz bir silme süresi yok.",
        ],
      },
      {
        id: "logs",
        title: "Sunucu kayıtları ve IP adresi",
        items: [
          "Site veri istediğinde IP adresiniz, zaman, istenen verinin adresi (örneğin hangi hisse) ve yanıt süresi sunucu kaydına yazılır.",
          "IP adresini kısa sürede çok fazla istek gelmesini sınırlamak için de kullanırız. Bu iş için adres sunucunun belleğinde en çok bir gün tutulur.",
          "Sunucu kayıtlarının gün olarak belirlenmiş bir süresi yok. Kayıt alanı dolduğunda en eskiler silinir.",
          "Arama kutusuna yazdıklarınız ve özel tarama filtreleriniz, aynı sonucu yeniden kullanmak için bir iki gün saklanır. Bu kayda kimin aradığı yazılmaz.",
          "Sayfada bir hata oluşursa hata mesajı, hatanın koddaki yeri, sitenin bölümü, tarayıcının adı ve site sürümü kaydedilir. Hata kaydına IP adresi veya cihaz anahtarı eklenmez; mesajdaki adres, e-posta ve uzun sayılar çıkarılır. 30 gün boyunca yeniden görülmeyen hata silinir. İlk kez görülen hatanın mesajı, IP adreslerinin de bulunduğu sunucu kaydına ayrıca yazılır.",
        ],
      },
      {
        id: "others",
        title: "Başka şirketler",
        items: [
          "Sayfa, yazı tipleri ve veriler tarayıcınıza bu siteden gelir. Sayfayı açmak tarayıcınızı reklam veya ölçüm şirketlerine bağlamaz.",
          "Fiyat, haber ve ekonomi verilerini sunucumuz TradingView, İş Yatırım, KAP, TCMB ve Google Haberler gibi kaynaklardan alır. Hisse ararken yazdığınız metin TradingView'e gidebilir; IP adresiniz gitmez.",
          "Bildirimleri açarsanız iletiler tarayıcınızın bildirim servisi (Google, Apple, Mozilla veya Microsoft) üzerinden gelir. İçerik bu servise şifreli gider.",
          "Bir haber, şirket veya kaynak bağlantısına tıkladığınızda o siteye geçersiniz. Orada o sitenin kuralları geçerlidir.",
        ],
      },
      {
        id: "backups",
        title: "Yedekler",
        items: [
          "Veritabanının sunucudaki yedekleri yaklaşık 14 gün saklanır. Yedeklemede bir sorun çıkarsa eski yedekler sorun giderilene kadar daha uzun kalabilir.",
          "Yedeğin sunucu dışına da bir kopyası gönderilirse bu kopya şifrelenir ve yaklaşık 35 gün saklanır.",
          "Sildiğiniz bir not veya alarm bu süreler boyunca eski yedeklerde kalabilir.",
          "Kendi indirdiğiniz çalışma alanı yedeği cihaz anahtarınızı da içerir. Dosyayı geri yükleyen herkes notlarınıza ve alarmlarınıza ulaşır; dosyayı paylaşmayın.",
        ],
      },
      {
        id: "ios",
        title: "iOS uygulaması",
        lead: "Uygulama aynı sunucuyu kullanır. Yukarıda asistan, sunucu kayıtları, başka şirketler ve yedekler için yazılanlar uygulama için de geçerlidir. Farkları şunlar:",
        items: [
          "Telefonda duranlar: takip listeleri, tema ve ana sayfa düzeni, notlarınız, son açtığınız verilerin kopyaları ve rastgele üretilen bir anahtar.",
          "Sunucuya kaydedilenler: notlarınız ve alarmlarınız. Sunucu bunları anahtarın özetiyle saklar; web sitesindeki not ve alarmlarınızdan ayrıdır. Takip listeniz yalnızca asistana soru sorduğunuzda gönderilir.",
          "Uygulamada ziyaret sayacı, hata bildirimi, reklam ve izleme kodu yoktur. Konum, rehber, kamera veya bildirim izni istemez.",
          "Silmek için önce notlarınızı ve alarmlarınızı uygulamanın içinden silin, sonra uygulamayı kaldırın. Uygulamayı önce kaldırırsanız anahtar kaybolur; sunucudaki kayıtlar kalır ve onlara ulaşamazsınız.",
        ],
      },
      {
        id: "delete",
        title: "Nasıl silersiniz?",
        lead: "Web sitesi için bu sırayı izleyin. Tarayıcı verilerini önce silerseniz cihaz anahtarı kaybolur; sunucudaki not ve alarmlara siz de ulaşamazsınız ve kayıtlar orada kalır.",
        items: [
          "Notlar: Hisse sayfasında notun yanındaki “Düzenle”ye, sonra “Notu sil”e basın. Notun bir kopyası, aynı isteğin iki kez işlenmesini önleyen kayıtta birkaç gün daha kalabilir.",
          "Alarmlar: Alarmlar sayfasında “Sil”e basın. Aynı sayfadaki “Bu cihazda kapat” bildirim adresinizi de siler.",
          "Yerel yedekler: “Çalışma alanı ve yedek” penceresindeki listeden silin.",
          "Geri kalanlar: Tarayıcınızın ayarlarından bu sitenin verilerini ve çerezlerini silin.",
          "Cihaz anahtarının özeti sunucuda kalır. İçinde adınız veya iletişim bilginiz yoktur.",
        ],
      },
    ],
  },
  en: {
    title: "Privacy",
    description: "What is stored when you use this website and the iOS app, where it is kept, who receives it and how to delete it.",
    updated: "Last updated",
    sections: [
      {
        id: "summary",
        title: "In short",
        items: [
          "There are no accounts. We do not ask for your name, e-mail or phone number.",
          "The site has no ads and no tracking code from other companies.",
          "Your watchlists, page layouts and drawings stay in your browser. Your notes and alerts are also saved on the server.",
          "What you type to the assistant is sent to NVIDIA to produce the answer.",
          "The server logs the IP address of the requests it receives.",
        ],
      },
      {
        id: "browser",
        title: "What stays in your browser",
        lead: "These are saved in the browser you use and can stay there until you delete them.",
        items: [
          "Watchlists, recently viewed stocks, page layouts, chart settings, drawings and the average costs you enter.",
          "To show prices and the filter counts on the KAP page, the tickers in your watchlist are sent to our server but are not saved there.",
          "Preferences such as language and theme.",
          "A copy of your notes and alerts, and changes made offline that have not been sent yet.",
          "The latest market summary and copies of pages you opened (up to 40), for offline use.",
          "Local backups and rollback copies of your workspace.",
          "A randomly generated device key, if you use notes, alerts or notifications. As there are no accounts, the server finds your records with this key.",
          "Two cookies: one remembers your language, the other the pages whose layout you changed. They last one year.",
        ],
      },
      {
        id: "server",
        title: "What is saved on the server",
        lead: "If you do not use notes, alerts or notifications, these records are never created.",
        items: [
          "Device: the key itself is not stored, only a hash calculated from it. Next to it are the notification language, the time it was first saved and the time it was last used.",
          "Notes: the text is stored unencrypted, so whoever runs the server can technically read it. Do not write passwords or account details in notes.",
          "Alerts: the stock and condition you chose and the last time the alert fired. Records of finished notifications are deleted after 30 days.",
          "Notification permission: the address and encryption keys your browser provides for notifications.",
        ],
      },
      {
        id: "assistant",
        title: "Questions you ask the assistant",
        lead: "Answers are written by an AI model provided by NVIDIA. Your question goes to our server first and from there to NVIDIA.",
        items: [
          "What is sent: your question, the latest messages of the same chat, the open page and stock, the language and the tickers in your watchlists (up to 40).",
          "The watchlist is sent even when the question is not about it.",
          "We do not send NVIDIA your IP address, device key or notes.",
          "We do not save the text of the question or the answer on our server. Details such as the length and language of the question, the data tools used and the response time are logged.",
          "The chat disappears from the screen when you reload the page.",
          "How NVIDIA handles the text it receives is set by its own rules. Do not type personal information to the assistant.",
        ],
      },
      {
        id: "counter",
        title: "Visit counter",
        lead: "We count how many browsers open the site each day, without cookies.",
        items: [
          "Your browser makes a new random number every day and keeps it for that day. Different days cannot be linked to each other from the counter's records.",
          "Stored with the number: how many pages were opened that day, how long the site was on screen, the times of the first and last visit, and whether you had visited before.",
          "How often each section is opened is counted separately. Which stock you looked at is not written to the counter.",
          "The counter's records contain no IP address, browser details or device key.",
          "The counter does not run if “Do Not Track” or “Global Privacy Control” is on in your browser.",
          "There is no deletion period for these records yet.",
        ],
      },
      {
        id: "logs",
        title: "Server logs and your IP address",
        items: [
          "When the site requests data, your IP address, the time, the address of the data (for example which stock) and the response time are written to the server log.",
          "We also use the IP address to limit too many requests in a short time. For this it is kept in the server's memory for up to a day.",
          "These logs have no set number of days. When the log space is full, the oldest entries are deleted.",
          "What you type in the search box and your custom screener filters are kept for a day or two so the same result can be reused. That record does not say who searched.",
          "If an error occurs on a page, the error message, its place in the code, the section of the site, the browser's name and the site version are saved. The error record has no IP address or device key; web addresses, e-mails and long numbers are removed from the message. An error not seen again for 30 days is deleted. The message of an error seen for the first time is also written to the server log, which contains IP addresses.",
        ],
      },
      {
        id: "others",
        title: "Other companies",
        items: [
          "The page, its fonts and its data reach your browser from this site. Opening a page does not connect your browser to advertising or analytics companies.",
          "Our server gets prices, news and economic data from sources such as TradingView, İş Yatırım, KAP, the Turkish central bank (CBRT) and Google News. What you type when searching for a stock may be sent to TradingView; your IP address is not.",
          "If you turn on notifications, they arrive through your browser's notification service (Google, Apple, Mozilla or Microsoft). The content is sent to that service encrypted.",
          "When you click a news, company or source link you go to that site, where its own rules apply.",
        ],
      },
      {
        id: "backups",
        title: "Backups",
        items: [
          "Backups of the database on the server are kept for about 14 days. If a backup runs into a problem, older ones can stay longer until it is fixed.",
          "If a copy of the backup is also sent outside the server, that copy is encrypted and kept for about 35 days.",
          "A note or alert you delete can remain in older backups for these periods.",
          "A workspace backup you download also contains your device key. Anyone who restores the file can reach your notes and alerts, so do not share it.",
        ],
      },
      {
        id: "ios",
        title: "iOS app",
        lead: "The app uses the same server. What is written above about the assistant, server logs, other companies and backups also applies to the app. The differences:",
        items: [
          "What stays on the phone: watchlists, theme and home screen layout, your notes, copies of the data you last opened and a randomly generated key.",
          "What is saved on the server: your notes and alerts. The server stores them with a hash of the key; they are separate from your notes and alerts on the website. Your watchlist is sent only when you ask the assistant a question.",
          "The app has no visit counter, error reporting, ads or tracking code. It does not ask for permission to use your location, contacts, camera or notifications.",
          "To delete your data, first delete your notes and alerts inside the app, then remove the app. If you remove the app first, the key is lost: the records stay on the server and you can no longer reach them.",
        ],
      },
      {
        id: "delete",
        title: "How to delete your data",
        lead: "On the website, follow this order. If you clear the browser data first, the device key is lost: you can no longer reach your notes and alerts on the server, and they stay there.",
        items: [
          "Notes: on the stock page press “Edit” next to the note, then “Delete note”. A copy of the note can remain for a few more days in the record that keeps the same request from being processed twice.",
          "Alerts: press “Delete” on the Alerts page. “Turn off on this device” on the same page also deletes your notification address.",
          "Local backups: delete them from the list in the “Workspace & backup” window.",
          "Everything else: delete this site's data and cookies in your browser's settings.",
          "The hash of the device key stays on the server. It does not contain your name or contact details.",
        ],
      },
    ],
  },
  fr: {
    title: "Confidentialité",
    description: "Ce qui est enregistré quand vous utilisez ce site web et l'application iOS, où, qui le reçoit et comment le supprimer.",
    updated: "Dernière mise à jour\u00a0",
    sections: [
      {
        id: "summary",
        title: "En bref",
        items: [
          "Il n'y a pas de compte. Nous ne demandons ni votre nom, ni votre e-mail, ni votre téléphone.",
          "Le site ne contient ni publicité ni code de suivi d'autres entreprises.",
          "Vos listes de suivi, mises en page et dessins restent dans votre navigateur. Vos notes et vos alertes sont aussi enregistrées sur le serveur.",
          "Ce que vous écrivez à l'assistant est envoyé à NVIDIA pour produire la réponse.",
          "Le serveur note l'adresse IP des requêtes qu'il reçoit.",
        ],
      },
      {
        id: "browser",
        title: "Ce qui reste dans votre navigateur",
        lead: "Ces éléments sont enregistrés dans le navigateur utilisé et peuvent y rester jusqu'à ce que vous les supprimiez.",
        items: [
          "Listes de suivi, dernières actions consultées, mises en page, réglages des graphiques, dessins et coûts moyens saisis.",
          "Pour afficher les cours et les compteurs de filtres de la page KAP, les codes de votre liste de suivi sont envoyés à notre serveur, mais n'y sont pas enregistrés.",
          "Préférences comme la langue et le thème.",
          "Une copie de vos notes et alertes, et les modifications faites hors ligne qui n'ont pas encore été envoyées.",
          "Le dernier résumé du marché et des copies des pages ouvertes (40 au maximum), pour l'utilisation hors ligne.",
          "Les sauvegardes locales et copies de retour de votre espace de travail.",
          "Une clé d'appareil générée au hasard, si vous utilisez les notes, les alertes ou les notifications. Comme il n'y a pas de compte, le serveur retrouve vos données avec cette clé.",
          "Deux cookies : l'un retient votre langue, l'autre les pages dont vous avez modifié la disposition. Ils durent un an.",
        ],
      },
      {
        id: "server",
        title: "Ce qui est enregistré sur le serveur",
        lead: "Si vous n'utilisez ni les notes, ni les alertes, ni les notifications, ces données ne sont jamais créées.",
        items: [
          "Appareil : la clé elle-même n'est pas conservée, seulement une empreinte calculée à partir d'elle. S'y ajoutent la langue des notifications, la date du premier enregistrement et celle de la dernière utilisation.",
          "Notes : le texte est conservé sans chiffrement ; la personne qui gère le serveur peut techniquement le lire. N'y écrivez ni mot de passe ni numéro de compte.",
          "Alertes : l'action et la condition choisies, et la date du dernier déclenchement. Les traces des notifications terminées sont supprimées après 30 jours.",
          "Autorisation des notifications : l'adresse et les clés de chiffrement fournies par votre navigateur pour les notifications.",
        ],
      },
      {
        id: "assistant",
        title: "Les questions posées à l'assistant",
        lead: "Les réponses sont rédigées par un modèle d'IA fourni par NVIDIA. Votre question passe d'abord par notre serveur, puis va chez NVIDIA.",
        items: [
          "Ce qui est envoyé : votre question, les derniers messages de la même discussion, la page et l'action ouvertes, la langue et les codes des actions de vos listes de suivi (40 au maximum).",
          "La liste de suivi est envoyée même si la question ne la concerne pas.",
          "Nous n'envoyons à NVIDIA ni votre adresse IP, ni votre clé d'appareil, ni vos notes.",
          "Nous n'enregistrons pas le texte de la question ni de la réponse sur notre serveur. La longueur et la langue de la question, les outils de données utilisés et le temps de réponse, entre autres, sont notés.",
          "La discussion disparaît de l'écran quand vous rechargez la page.",
          "Le traitement du texte reçu par NVIDIA dépend de ses propres règles. N'écrivez pas d'informations personnelles à l'assistant.",
        ],
      },
      {
        id: "counter",
        title: "Compteur de visites",
        lead: "Nous comptons combien de navigateurs ouvrent le site chaque jour, sans cookie.",
        items: [
          "Votre navigateur crée chaque jour un nouveau numéro au hasard et le garde pour la journée. Les données du compteur ne permettent pas de relier un jour à un autre.",
          "Avec ce numéro sont conservés : le nombre de pages ouvertes ce jour-là, le temps d'affichage du site, l'heure de la première et de la dernière visite, et si vous étiez déjà venu.",
          "Le nombre d'ouvertures de chaque rubrique est compté à part. L'action consultée n'est pas inscrite dans le compteur.",
          "Les données du compteur ne contiennent ni adresse IP, ni informations sur le navigateur, ni clé d'appareil.",
          "Le compteur ne fonctionne pas si «\u00a0Do Not Track\u00a0» ou «\u00a0Global Privacy Control\u00a0» est activé dans votre navigateur.",
          "Aucune durée de suppression n'est encore fixée pour ces données.",
        ],
      },
      {
        id: "logs",
        title: "Journaux du serveur et adresse IP",
        items: [
          "Quand le site demande des données, votre adresse IP, l'heure, l'adresse des données (par exemple quelle action) et le temps de réponse sont inscrits dans le journal du serveur.",
          "L'adresse IP sert aussi à limiter un trop grand nombre de requêtes en peu de temps. Pour cela, elle reste dans la mémoire du serveur pendant un jour au maximum.",
          "Ces journaux n'ont pas de durée fixée en jours. Quand l'espace prévu est plein, les entrées les plus anciennes sont supprimées.",
          "Le texte saisi dans la recherche et vos filtres personnalisés sont conservés un jour ou deux pour réutiliser le même résultat. Cette trace n'indique pas qui a cherché.",
          "Si une erreur se produit sur une page, le message d'erreur, son emplacement dans le code, la rubrique du site, le nom du navigateur et la version du site sont enregistrés. Cette trace ne contient ni adresse IP ni clé d'appareil ; les adresses web, e-mails et longs nombres sont retirés du message. Une erreur qui ne réapparaît pas pendant 30 jours est supprimée. Le message d'une erreur vue pour la première fois est aussi inscrit dans le journal du serveur, qui contient des adresses IP.",
        ],
      },
      {
        id: "others",
        title: "Autres entreprises",
        items: [
          "La page, ses polices et ses données arrivent dans votre navigateur depuis ce site. Ouvrir une page ne connecte pas votre navigateur à des entreprises de publicité ou de mesure d'audience.",
          "Notre serveur obtient les cours, les actualités et les données économiques auprès de sources comme TradingView, İş Yatırım, KAP, la banque centrale turque (BCRT) et Google Actualités. Le texte saisi pour chercher une action peut être envoyé à TradingView ; votre adresse IP ne l'est pas.",
          "Si vous activez les notifications, elles passent par le service de notification de votre navigateur (Google, Apple, Mozilla ou Microsoft). Le contenu est envoyé chiffré à ce service.",
          "En cliquant sur le lien d'une actualité, d'une société ou d'une source, vous passez sur cet autre site, où ses propres règles s'appliquent.",
        ],
      },
      {
        id: "backups",
        title: "Sauvegardes",
        items: [
          "Les sauvegardes de la base de données présentes sur le serveur sont conservées environ 14 jours. En cas de problème de sauvegarde, les anciennes peuvent rester plus longtemps, jusqu'à ce qu'il soit réglé.",
          "Si une copie de la sauvegarde est aussi envoyée hors du serveur, cette copie est chiffrée et conservée environ 35 jours.",
          "Une note ou une alerte supprimée peut rester dans les anciennes sauvegardes pendant ces durées.",
          "La sauvegarde de l'espace de travail que vous téléchargez contient aussi votre clé d'appareil. Quiconque restaure ce fichier accède à vos notes et alertes : ne le partagez pas.",
        ],
      },
      {
        id: "ios",
        title: "Application iOS",
        lead: "L'application utilise le même serveur. Ce qui est écrit plus haut sur l'assistant, les journaux du serveur, les autres entreprises et les sauvegardes vaut aussi pour elle. Les différences :",
        items: [
          "Ce qui reste sur le téléphone : listes de suivi, thème et disposition de l'accueil, vos notes, des copies des dernières données ouvertes et une clé générée au hasard.",
          "Ce qui est enregistré sur le serveur : vos notes et vos alertes. Le serveur les conserve avec une empreinte de la clé ; elles sont distinctes de vos notes et alertes du site web. Votre liste de suivi n'est envoyée que lorsque vous posez une question à l'assistant.",
          "L'application n'a ni compteur de visites, ni rapport d'erreurs, ni publicité, ni code de suivi. Elle ne demande pas l'accès à votre position, à vos contacts, à l'appareil photo ou aux notifications.",
          "Pour supprimer vos données, supprimez d'abord vos notes et vos alertes dans l'application, puis désinstallez-la. Si vous la désinstallez d'abord, la clé est perdue : les données restent sur le serveur et vous n'y avez plus accès.",
        ],
      },
      {
        id: "delete",
        title: "Comment supprimer vos données",
        lead: "Sur le site web, suivez cet ordre. Si vous effacez d'abord les données du navigateur, la clé d'appareil est perdue : vous n'avez plus accès à vos notes et alertes sur le serveur, et elles y restent.",
        items: [
          "Notes : sur la page de l'action, appuyez sur «\u00a0Modifier\u00a0» à côté de la note, puis sur «\u00a0Supprimer la note\u00a0». Une copie peut rester quelques jours de plus dans la trace qui évite de traiter deux fois la même demande.",
          "Alertes : appuyez sur «\u00a0Supprimer\u00a0» dans la page Alertes. «\u00a0Désactiver sur cet appareil\u00a0», sur la même page, supprime aussi votre adresse de notification.",
          "Sauvegardes locales : supprimez-les dans la liste de la fenêtre «\u00a0Espace et sauvegarde\u00a0».",
          "Le reste : supprimez les données et les cookies de ce site dans les réglages de votre navigateur.",
          "L'empreinte de la clé d'appareil reste sur le serveur. Elle ne contient ni votre nom ni vos coordonnées.",
        ],
      },
    ],
  },
};
