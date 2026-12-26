/**
 * Investment Concept Atlas — single canonical content registry.
 *
 * Modeled on Belif's atlas pattern: one typed record per concept drives
 * the hub page (/atlas), detail pages (/atlas/[slug]), FAQ / DefinedTerm
 * structured data, and site-wide search results, with direct links to the
 * live screens, charts and preset filters in Hisse Analizi.
 */
import type { Locale } from "./i18n";
import { foldTr } from "../components/shared/search/fold.ts";

export type LocalizedText = Readonly<Record<Locale, string>>;
export type LocalizedList = Readonly<Record<Locale, readonly string[]>>;

export type AtlasCategory = "valuation" | "profitability" | "technical" | "macro" | "sector";

export type AtlasActionKind = "screener" | "chart" | "macro" | "sector" | "index";

export interface AtlasAction {
  kind: AtlasActionKind;
  href: string;
  label: LocalizedText;
  description: LocalizedText;
}

export interface AtlasConcept {
  /** Stable canonical URL slug (also the cross-platform concept ID). */
  slug: string;
  category: AtlasCategory;
  /** Short badge/code shown in compact cards and search results (e.g. "F/K", "TTM", "RSI"). */
  badge: string;
  title: LocalizedText;
  cardDesc: LocalizedText;
  /** Natural question form used for FAQ schema and detail metadata. */
  question: LocalizedText;
  intro: LocalizedText;
  formula?: LocalizedText;
  /** Worked example with illustrative round figures (never live data). */
  example?: LocalizedText;
  /** Question for the AI assistant about one stock; `{t}` is replaced with the ticker. */
  askTicker: LocalizedText;
  /** Key nuances ("Neye dikkat etmeli?"). */
  points: LocalizedList;
  /** How Hisse Analizi computes or sources this metric. */
  methodology: LocalizedText;
  source: LocalizedText;
  /** Extra search terms across Turkish/English/French. */
  keywords: readonly string[];
  /** Live links into charts, screener presets, macro or discovery pages. */
  actions: readonly AtlasAction[];
  relatedSlugs: readonly string[];
}

export const ATLAS_CATEGORIES: readonly AtlasCategory[] = [
  "valuation",
  "profitability",
  "technical",
  "macro",
  "sector",
];

export const ATLAS_CATEGORY_LABELS: Readonly<Record<AtlasCategory, LocalizedText>> = {
  valuation: { tr: "Değerleme", en: "Valuation", fr: "Valorisation" },
  profitability: { tr: "Kârlılık ve Finansal Sağlık", en: "Profitability & Health", fr: "Rentabilité et santé" },
  technical: { tr: "Teknik Analiz", en: "Technical Analysis", fr: "Analyse technique" },
  macro: { tr: "Makro ve Getiri", en: "Macro & Returns", fr: "Macro et rendements" },
  sector: { tr: "Sektör ve Emsal Analizi", en: "Sector & Peers", fr: "Secteurs et pairs" },
};

export const ATLAS_CONCEPTS: readonly AtlasConcept[] = [
  {
    slug: "fk-orani",
    category: "valuation",
    badge: "F/K",
    title: {
      tr: "F/K Oranı (Fiyat / Kazanç)",
      en: "P/E Ratio (Price to Earnings)",
      fr: "Ratio PER (Cours / Bénéfice)",
    },
    cardDesc: {
      tr: "Hisse fiyatının son 12 aylık hisse başına net kâra oranı; değerleme başlangıç noktası.",
      en: "Share price divided by trailing 12-month earnings per share; a core valuation yardstick.",
      fr: "Cours de l'action rapporté au bénéfice net par action sur 12 mois glissants.",
    },
    question: {
      tr: "F/K oranı nedir ve BIST hisselerinde nasıl yorumlanır?",
      en: "What is the P/E ratio and how is it read on BIST stocks?",
      fr: "Qu'est-ce que le PER et comment l'interpréter sur Borsa Istanbul ?",
    },
    intro: {
      tr: "F/K (Fiyat / Kazanç) oranı, piyasanın bir şirketin son 12 ayda ürettiği 1 TL'lik net kâr için kaç TL ödemeye razı olduğunu gösterir. Tek başına ucuzluk veya pahalılık kanıtı değildir; şirketin kendi KAP sektör medyanı, büyüme hızı ve kârın sürekliliğiyle birlikte okunmalıdır.",
      en: "The P/E (Price-to-Earnings) ratio shows how much the market pays for 1 TRY of a company's trailing 12-month net income. A low or high multiple alone proves nothing — compare it against the company's KAP sector median, earnings growth and earnings quality.",
      fr: "Le PER (Cours / Bénéfice) indique combien le marché paie pour 1 TRY de bénéfice net réalisé sur les 12 derniers mois. Il ne s'interprète jamais isolément : comparez-le à la médiane du secteur KAP et à la pérennité des résultats.",
    },
    formula: {
      tr: "F/K = Hisse Fiyatı / Hisse Başına Kâr (TTM)  =  Piyasa Değeri / Net Kâr (TTM)",
      en: "P/E = Share Price / EPS (TTM)  =  Market Cap / Net Income (TTM)",
      fr: "PER = Cours / BPA (12M glissants)  =  Capitalisation / Résultat net (12M)",
    },
    example: {
      tr: "Hisse fiyatı 120 TL, son 12 ayın hisse başına kârı 15 TL ise F/K = 120 / 15 = 8. Aynı sektörün medyanı 11 ise hisse emsallerinden düşük çarpanla işlem görüyordur; nedenini ayrıca incelemek gerekir.",
      en: "With a share price of 120 TRY and trailing 12-month EPS of 15 TRY, P/E = 120 / 15 = 8. If the sector median is 11, the stock trades on a lower multiple than its peers — the reason still needs checking.",
      fr: "Avec un cours de 120 TRY et un BPA sur 12 mois de 15 TRY, PER = 120 / 15 = 8. Si la médiane du secteur est de 11, l'action se traite sous ses pairs ; il reste à comprendre pourquoi.",
    },
    askTicker: {
      tr: "{t} için F/K kaç ve sektör medyanına göre nerede?",
      en: "What is {t}'s P/E and how does it compare with its sector median?",
      fr: "Quel est le PER de {t} et où se situe-t-il face à la médiane de son secteur ?",
    },
    points: {
      tr: [
        "Son 12 ayı net zararla kapatan şirketlerde F/K tanımlı değildir; taramada 'Zararda' olarak ayrılır ve düşük F/K filtrelerine girmez.",
        "Tek seferlik varlık satışı, vergi geliri veya yüksek enflasyon muhasebesi (TMS 29) parasal kazançları F/K'yı geçici olarak düşük gösterebilir.",
        "Döngüsel sanayi şirketlerinde (demir-çelik, havacılık) zirve kâr döneminde F/K düşük, dip kâr döneminde yüksek görünebilir.",
        "Yüksek büyüme beklenen şirketlerde piyasa gelecek kârları fiyatladığı için F/K sektör medyanının üzerinde kalabilir.",
      ],
      en: [
        "Loss-making companies over the trailing 12 months have no meaningful P/E and are excluded from low-P/E screens.",
        "One-off asset sales, tax credits or IAS 29 inflation-accounting monetary gains can make P/E appear artificially low.",
        "In cyclical industries (metals, airlines), P/E often looks lowest near peak earnings and highest near trough earnings.",
        "High-growth businesses can sustain above-median P/E multiples when investors price in future earnings expansion.",
      ],
      fr: [
        "Les sociétés déficitaires sur 12 mois n'ont pas de PER défini et sont exclues des filtres de PER faible.",
        "Les produits exceptionnels ou gains monétaires IAS 29 peuvent réduire artificiellement le PER.",
        "Dans les secteurs cycliques, le PER paraît souvent bas au sommet du cycle bénéficiaire.",
        "Une entreprise en forte croissance peut se traiter au-dessus de la médiane sectorielle.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi tarama ve sektör medyanlarında son 12 ay (TTM) pozitif net kâr üreten şirketlerin F/K değerleri sayılır. En az 3 pozitif değerli şirket olmadan sektör medyanı gösterilmez.",
      en: "Hisse Analizi computes P/E on trailing 12-month (TTM) earnings and counts only positive values toward KAP sector medians (minimum 3 companies).",
      fr: "Hisse Analizi calcule le PER sur 12 mois glissants (TTM) et ne retient que les valeurs positives dans les médianes sectorielles (minimum 3 sociétés).",
    },
    source: {
      tr: "KAP finansal tabloları (son 12 ay net kâr) ve piyasa fiyatı",
      en: "KAP financial statements (last 12 months of earnings) and the market price",
      fr: "États financiers KAP (bénéfice des 12 derniers mois) et cours de marché",
    },
    keywords: ["f/k", "fk", "p/e", "pe", "per", "fiyat kazanc", "fiyat/kazanc", "carpan", "ucuz hisse", "degerleme"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=low_pe&view=fundamentals&sort=pe&dir=asc",
        label: { tr: "Düşük F/K taramasını aç (F/K ≤ 10)", en: "Open Low P/E screen (P/E ≤ 10)", fr: "Ouvrir le filtre PER faible (PER ≤ 10)" },
        description: { tr: "BIST genelinde F/K oranı 10 ve altındaki kârlı şirketler.", en: "Profitable BIST stocks trading at P/E ≤ 10.", fr: "Actions rentables du BIST avec PER ≤ 10." },
      },
      {
        kind: "screener",
        href: "/tarama?screen=pe_below_sector&view=fundamentals&sort=pe&dir=asc",
        label: { tr: "F/K sektör medyanının altındakiler", en: "P/E below KAP sector median", fr: "PER sous la médiane du secteur KAP" },
        description: { tr: "Her hisseyi kendi KAP sektörünün medyan F/K'sıyla kıyaslar.", en: "Compares each stock to its own KAP sector median P/E.", fr: "Compare chaque action à la médiane PER de son secteur." },
      },
      {
        kind: "chart",
        href: "/temel/THYAO",
        label: { tr: "Örnek temel analiz: THYAO", en: "Sample fundamental view: THYAO", fr: "Exemple d'analyse fondamentale : THYAO" },
        description: { tr: "Şirket profili kartında hissenin F/K'sını ve sektör medyanını inceleyin.", en: "See P/E alongside the sector median in the company profile card.", fr: "Consultez le PER face à la médiane sectorielle dans le profil de la société." },
      },
    ],
    relatedSlugs: ["ttm-son-12-ay", "pddd-orani", "fd-favok", "sektor-medyani"],
  },
  {
    slug: "ttm-son-12-ay",
    category: "profitability",
    badge: "TTM",
    title: {
      tr: "TTM (Son 12 Ay Kaydırılmış Veri)",
      en: "TTM (Trailing Twelve Months)",
      fr: "TTM (12 mois glissants)",
    },
    cardDesc: {
      tr: "Son dört çeyreğin toplamıyla yıllıklandırılmış gelir, FAVÖK ve net kâr hesabı.",
      en: "Rolling sum of the latest four quarters for revenue, EBITDA and net income.",
      fr: "Somme glissante des quatre derniers trimestres pour le chiffre d'affaires, l'EBITDA et le résultat net.",
    },
    question: {
      tr: "TTM (Trailing Twelve Months) nedir ve neden çeyreklik veriden farklıdır?",
      en: "What is TTM (Trailing Twelve Months) and why is it used in ratios?",
      fr: "Qu'est-ce que le TTM (12 mois glissants) et pourquoi l'utiliser ?",
    },
    intro: {
      tr: "TTM (Trailing Twelve Months — Son 12 Ay), yıl sonu bilançosunu beklemeden şirketin en güncel 12 aylık performansını görmek için son dört çeyreğin akım kalemlerini (satış, FAVÖK, net kâr, nakit akışı) toplar. Mevsimselliği dengeler ve güncel piyasa değerini güncel kazanç gücüyle eşleştirir.",
      en: "TTM (Trailing Twelve Months) sums the last four reported quarters of flow metrics (revenue, EBITDA, net income, cash flow). It smooths out seasonality and aligns today's market capitalization with the company's most recent full-year earning power.",
      fr: "Le TTM (12 mois glissants) additionne les quatre derniers trimestres publiés pour lisser la saisonnalité et rapprocher la capitalisation actuelle de la capacité bénéficiaire la plus récente.",
    },
    formula: {
      tr: "TTM = (Güncel Yıl Kümülatif) + (Önceki Yıl 12A) − (Önceki Yıl Aynı Ara Dönem)",
      en: "TTM = (Current YTD) + (Prior Full Year) − (Prior Same YTD Period)",
      fr: "TTM = (Cumul en cours) + (Exercice précédent) − (Même cumul N-1)",
    },
    example: {
      tr: "Bu yılın ilk 6 ayında net kâr 40 milyon TL, geçen yılın tamamında 70 milyon TL, geçen yılın ilk 6 ayında 30 milyon TL ise TTM net kâr = 40 + 70 − 30 = 80 milyon TL.",
      en: "If net income is 40m TRY for the first half of this year, 70m TRY for all of last year and 30m TRY for the first half of last year, TTM net income = 40 + 70 − 30 = 80m TRY.",
      fr: "Si le résultat net est de 40 M TRY au premier semestre de cette année, 70 M TRY sur tout l'exercice précédent et 30 M TRY au premier semestre précédent, le résultat TTM = 40 + 70 − 30 = 80 M TRY.",
    },
    askTicker: {
      tr: "{t} için son 12 ayın (TTM) hasılatı ve net kârı ne kadar?",
      en: "What are {t}'s trailing 12-month (TTM) revenue and net income?",
      fr: "Quels sont le chiffre d'affaires et le résultat net de {t} sur 12 mois glissants (TTM) ?",
    },
    points: {
      tr: [
        "Yalnızca gelir tablosu ve nakit akışı gibi akım (dönemlik) kalemleri TTM olarak toplanır; bilanço (özkaynak, net borç) her zaman son bilanço tarihindeki stok değerdir.",
        "KAP'ta ara dönem tabloları kümülatif (3A, 6A, 9A, 12A) yayımlanır; bu nedenle 2. çeyrek sonrası TTM hesabı için bir önceki yılın 6 aylık verisi çıkarılır.",
        "Yüksek enflasyon dönemlerinde TMS 29 düzeltmesi uygulanan ve uygulanmayan çeyreklerin aynı TTM toplamına karışmamasına dikkat edilmelidir.",
        "F/K, FD/FAVÖK, ROE ve temettü verimi oranları karşılaştırılabilirlik için TTM bazında hesaplanır.",
      ],
      en: [
        "Only flow items (income statement, cash flow) are summed over 12 months; balance-sheet items (equity, net debt) use the latest snapshot.",
        "Because KAP interim reports are cumulative (3M, 6M, 9M, 12M), TTM subtracts the prior year's matching interim period.",
        "During IAS 29 inflation accounting transitions, verify that restated and unadjusted quarters are not mixed.",
        "P/E, EV/EBITDA, ROE and dividend yield rely on TTM figures so stocks with different fiscal rhythms stay comparable.",
      ],
      fr: [
        "Seuls les flux (résultat, trésorerie) sont cumulés sur 12 mois ; le bilan reste un instantané de fin de période.",
        "Les états intermédiaires KAP étant cumulatifs (3M, 6M, 9M, 12M), on retranche la même période de l'exercice précédent.",
        "Veillez à la cohérence IAS 29 lors des transitions comptables en période d'inflation.",
        "PER, VE/EBITDA, ROE et rendement du dividende s'appuient sur le TTM pour rester comparables.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi temel analiz tablolarında dönem bazlı KAP kümülatif verileri korunurken, tarama ve değerleme çarpanlarında son 12 aylık kaydırılmış (TTM) seriler kullanılır.",
      en: "Fundamental statement tables preserve reported KAP periods, while screener multiples and ROE use trailing 12-month (TTM) series.",
      fr: "Les états financiers conservent les périodes KAP publiées ; le filtre et les multiples utilisent les séries TTM.",
    },
    source: {
      tr: "KAP finansal raporları",
      en: "KAP financial reports",
      fr: "Rapports financiers KAP",
    },
    keywords: ["ttm", "son 12 ay", "kaydirilmis", "yilliklandirilmis", "ceyrek", "bilanco", "trailing twelve months"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=profitable&view=fundamentals",
        label: { tr: "Son 12 ayda kârlı şirketler", en: "TTM profitable stocks", fr: "Sociétés bénéficiaires (TTM)" },
        description: { tr: "TTM net kârı pozitif olan tüm BIST hisseleri.", en: "All BIST listings with positive trailing 12-month net income.", fr: "Toutes les actions BIST à résultat net TTM positif." },
      },
      {
        kind: "chart",
        href: "/temel/THYAO",
        label: { tr: "Finansal tabloları incele: THYAO", en: "Inspect financial statements: THYAO", fr: "Consulter les états financiers : THYAO" },
        description: { tr: "Yıllık ve çeyreklik gelir tablosu, bilanço ve nakit akışı.", en: "Annual and quarterly income statement, balance sheet and cash flow.", fr: "Compte de résultat, bilan et flux de trésorerie." },
      },
    ],
    relatedSlugs: ["fk-orani", "roe-ozkaynak-karliligi", "fd-favok"],
  },
  {
    slug: "reel-getiri",
    category: "macro",
    badge: "REEL",
    title: {
      tr: "Reel Getiri (Enflasyondan Arındırılmış Getiri)",
      en: "Real Return (Inflation-Adjusted Return)",
      fr: "Rendement réel (corrigé de l'inflation)",
    },
    cardDesc: {
      tr: "Nominal TL getirisinin TÜFE enflasyonu veya döviz/altın karşısındaki alım gücü değişimi.",
      en: "Purchasing-power return after adjusting nominal TRY performance for CPI inflation or FX/gold.",
      fr: "Performance en pouvoir d'achat après correction du rendement nominal par l'IPC, les devises ou l'or.",
    },
    question: {
      tr: "Reel getiri nasıl hesaplanır ve BIST grafiklerinde nasıl görülür?",
      en: "How is real return calculated and viewed on BIST charts?",
      fr: "Comment calculer le rendement réel et l'afficher sur les graphiques BIST ?",
    },
    intro: {
      tr: "Yüksek enflasyon ortamında bir hissenin veya endeksin TL bazında yükselmesi tek başına alım gücü artışı anlamına gelmez. Reel getiri, nominal fiyat hareketini TÜFE enflasyon endeksine göre bugünün lirasına çevirerek gerçek değer artışını ölçer; USD, EUR ve gram altın bazlı birimler de alternatif kıyaslama sağlar.",
      en: "In a high-inflation economy, a rising nominal TRY price does not guarantee higher purchasing power. Real return deflates historical prices by CPI into today's lira, while USD, EUR and gram-gold units offer currency and commodity benchmarks.",
      fr: "En contexte inflationniste, une hausse nominale en TRY ne garantit pas un gain de pouvoir d'achat. Le rendement réel ajuste les cours par l'IPC en lires d'aujourd'hui ; l'USD, l'EUR et l'or offrent des repères complémentaires.",
    },
    formula: {
      tr: "Reel Getiri = ((1 + Nominal Getiri) / (1 + Enflasyon)) − 1",
      en: "Real Return = ((1 + Nominal Return) / (1 + Inflation)) − 1",
      fr: "Rendement réel = ((1 + Rendement nominal) / (1 + Inflation)) − 1",
    },
    example: {
      tr: "Bir hisse bir yılda %60 yükselmiş, aynı dönemde enflasyon %40 olmuşsa reel getiri = (1,60 / 1,40) − 1 ≈ %14,3'tür; basit çıkarmanın verdiği %20 değil.",
      en: "If a stock rises 60% in a year while inflation is 40%, the real return = (1.60 / 1.40) − 1 ≈ 14.3% — not the 20% simple subtraction suggests.",
      fr: "Si une action gagne 60 % en un an avec une inflation de 40 %, le rendement réel = (1,60 / 1,40) − 1 ≈ 14,3 %, et non les 20 % d'une simple soustraction.",
    },
    askTicker: {
      tr: "{t} son 1 yılda yüzde kaç getirdi, aynı dönemde enflasyon neydi?",
      en: "What did {t} return over the last year, and what was inflation over the same period?",
      fr: "Quelle a été la performance de {t} sur un an, et quelle était l'inflation sur la même période ?",
    },
    points: {
      tr: [
        "Basit çıkarma (Nominal − Enflasyon) yüksek enflasyonda hata üretir; doğru sonuç bileşik Fisher formülüyle bulunur.",
        "Hisse Analizi fiyat grafiklerindeki birim menüsünden (TRY / USD / EUR / Gram Altın / Reel TL) tek tıkla enflasyondan arındırılmış seri açılabilir.",
        "Reel TL serisi her çubuğun ayındaki TÜFE düzeyini en son açıklanan TÜFE'ye oranlayarak fiyatları bugünün alım gücüne taşır.",
        "Temettü ödeyen hisselerde gerçek alım gücü karşılaştırması için temettülerin yeniden yatırıldığı toplam getiri (Total Return) çizgisi de birlikte değerlendirilmelidir.",
      ],
      en: [
        "Simple subtraction (Nominal − Inflation) drifts significantly at high inflation; use the compounded Fisher formula.",
        "Every price chart in Hisse Analizi includes a unit switcher (TRY / USD / EUR / Gold / Real TRY) to inspect purchasing-power series.",
        "The Real TRY series scales each bar by latest CPI / bar-month CPI, expressing past prices in today's lira.",
        "For dividend payers, combine real-unit charts with total-return (reinvested dividend) performance.",
      ],
      fr: [
        "La simple soustraction (Nominal − Inflation) est inexacte lorsque l'inflation est élevée ; utilisez la formule de Fisher.",
        "Les graphiques de Hisse Analizi proposent un sélecteur d'unité (TRY / USD / EUR / Or / TRY réel).",
        "La série TRY réel revalorise chaque barre par le rapport IPC récent / IPC du mois de la barre.",
        "Pour les valeurs à dividende, croisez le rendement réel avec le rendement total (dividendes réinvestis).",
      ],
    },
    methodology: {
      tr: "Grafik motorundaki Reel TL dönüşümü aylık TÜİK/TCMB TÜFE değişimlerini zincirleyerek her günlük/haftalık çubuğu en güncel ayın alım gücüne ölçekler.",
      en: "Chart Real TRY conversion chains monthly CPI changes from CBRT/TurkStat and scales daily/weekly bars (up to 5Y) into the latest month's purchasing power.",
      fr: "La conversion en TRY réel chaîne les variations mensuelles de l'IPC (BCRT/TurkStat) et met les cours en pouvoir d'achat du dernier mois publié.",
    },
    source: {
      tr: "TCMB EVDS / TÜİK TÜFE enflasyon serisi ve BIST kapanış verileri",
      en: "CBRT / TurkStat CPI inflation series & BIST historical prices",
      fr: "Séries IPC BCRT / TurkStat et historiques de cours BIST",
    },
    keywords: ["reel getiri", "enflasyon", "tufe", "cpi", "real return", "dolar bazli", "usd", "altin bazli", "alim gucu"],
    actions: [
      {
        kind: "macro",
        href: "/makro",
        label: { tr: "Enflasyon ve politika faizi (/makro)", en: "Inflation & policy rate (/makro)", fr: "Inflation et taux directeur (/makro)" },
        description: { tr: "Güncel yıllık/aylık TÜFE, TCMB faizi, döviz ve tahvil getirileri.", en: "Latest annual/monthly CPI, CBRT policy rate, FX and bond yields.", fr: "IPC annuel/mensuel, taux BCRT, devises et obligations." },
      },
      {
        kind: "index",
        href: "/endeks/bist-100",
        label: { tr: "BIST 100 endeks sayfası ve grafik", en: "BIST 100 index page & chart", fr: "Page et graphique BIST 100" },
        description: { tr: "Endeks grafiğinde birim menüsünden USD veya Reel TL görünümüne geçin.", en: "Switch units to USD or Real TRY directly on the index chart.", fr: "Basculez le graphique en USD ou TRY réel." },
      },
      {
        kind: "chart",
        href: "/hisse/THYAO",
        label: { tr: "Örnek hisse grafiği (birim seçici)", en: "Sample stock chart (unit switcher)", fr: "Graphique d'action (sélecteur d'unité)" },
        description: { tr: "Grafik araç çubuğundan Reel TL, USD, EUR veya Gram Altın seçin.", en: "Pick Real TRY, USD, EUR or Gold from the chart toolbar.", fr: "Choisissez TRY réel, USD, EUR ou Or dans la barre d'outils." },
      },
    ],
    relatedSlugs: ["temettu-verimi", "ttm-son-12-ay"],
  },
  {
    slug: "rsi",
    category: "technical",
    badge: "RSI",
    title: {
      tr: "RSI (Göreli Güç Endeksi — 14)",
      en: "RSI (Relative Strength Index — 14)",
      fr: "RSI (Indice de force relative — 14)",
    },
    cardDesc: {
      tr: "0–100 aralığında momentum osilatörü; aşırı satım (≤ 30) ve aşırı alım (≥ 70) bölgeleri.",
      en: "0–100 momentum oscillator highlighting oversold (≤ 30) and overbought (≥ 70) zones.",
      fr: "Oscillateur de momentum (0–100) identifiant les zones de survente (≤ 30) et de surachat (≥ 70).",
    },
    question: {
      tr: "RSI göstergesi nedir, 30 ve 70 seviyeleri ne anlama gelir?",
      en: "What is RSI and what do the 30 and 70 thresholds mean?",
      fr: "Qu'est-ce que le RSI et que signifient les seuils 30 et 70 ?",
    },
    intro: {
      tr: "RSI (Relative Strength Index), belirli bir dönemdeki (standart 14 bar) yükseliş kapanışlarının ortalama büyüklüğünü düşüş kapanışlarının ortalama büyüklüğüyle karşılaştırarak 0 ile 100 arasında bir momentum puanı üretir. Kısa vadeli aşırı gerilmeleri ve fiyat-momentum uyumsuzluklarını görmeye yardımcı olur.",
      en: "RSI (Relative Strength Index) compares average upward closes to average downward closes over a lookback window (standard 14 bars), producing a 0–100 momentum score to spot stretched moves and divergences.",
      fr: "Le RSI compare la moyenne des hausses à la moyenne des baisses sur 14 périodes pour produire un indicateur de momentum borné entre 0 et 100.",
    },
    formula: {
      tr: "RSI = 100 − [ 100 / (1 + Ortalama Kazanç / Ortalama Kayıp) ]",
      en: "RSI = 100 − [ 100 / (1 + Average Gain / Average Loss) ]",
      fr: "RSI = 100 − [ 100 / (1 + Gain moyen / Perte moyenne) ]",
    },
    example: {
      tr: "14 günlük ortalama kazanç 1,5 TL, ortalama kayıp 0,5 TL ise oran 3'tür ve RSI = 100 − 100 / (1 + 3) = 75 olur; yani aşırı alım bölgesi.",
      en: "With a 14-day average gain of 1.5 TRY and an average loss of 0.5 TRY, the ratio is 3 and RSI = 100 − 100 / (1 + 3) = 75 — the overbought zone.",
      fr: "Avec un gain moyen de 1,5 TRY et une perte moyenne de 0,5 TRY sur 14 jours, le rapport vaut 3 et RSI = 100 − 100 / (1 + 3) = 75 : zone de surachat.",
    },
    askTicker: {
      tr: "{t} için güncel RSI kaç ve hangi bölgede?",
      en: "What is {t}'s current RSI and which zone is it in?",
      fr: "Quel est le RSI actuel de {t} et dans quelle zone se trouve-t-il ?",
    },
    points: {
      tr: [
        "RSI ≤ 30 genellikle 'aşırı satım', RSI ≥ 70 'aşırı alım' bölgesi olarak izlenir; ancak güçlü trendlerde RSI uzun süre bu bölgelerde kalabilir.",
        "Tek başına al/sat tetikleyicisi değildir; trend yönü (SMA 50/200), işlem hacmi ve temel gelişmelerle (KAP bildirimleri) teyit edilmelidir.",
        "Fiyat yeni dip yaparken RSI daha yüksek dip yapıyorsa pozitif uyumsuzluk, fiyat yeni zirve yaparken RSI düşüyorsa negatif uyumsuzluk oluşur.",
        "Farklı zaman dilimlerinde (günlük, haftalık) RSI farklı sinyaller verebilir.",
      ],
      en: [
        "RSI ≤ 30 is commonly watched as oversold and RSI ≥ 70 as overbought, but strong trends can remain stretched for weeks.",
        "Never treat RSI as a standalone buy/sell trigger; confirm with trend (SMA 50/200), volume and KAP news.",
        "Divergences occur when price makes a new high or low that RSI fails to confirm.",
        "Daily and weekly timeframes can tell very different momentum stories.",
      ],
      fr: [
        "Un RSI ≤ 30 signale une zone de survente et ≥ 70 une zone de surachat, mais une tendance forte peut y rester durablement.",
        "Ne l'utilisez pas seul : croisez-le avec la tendance (MM 50/200), les volumes et l'actualité KAP.",
        "Une divergence apparaît lorsque le cours inscrit un nouveau sommet ou creux non confirmé par le RSI.",
        "Les unités de temps journalière et hebdomadaire peuvent donner des lectures différentes.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi teknik ekranlarında ve taramada Wilder düzleştirilmiş 14 periyot günlük RSI (RSI 14) kullanılır; aşırı satım eşiği 30, aşırı alım eşiği 70'tir.",
      en: "Hisse Analizi technical pages and the screener use Wilder-smoothed 14-period daily RSI with oversold ≤ 30 and overbought ≥ 70 thresholds.",
      fr: "Les pages techniques et le filtre utilisent le RSI journalier à 14 périodes (lissage Wilder), avec seuils 30 et 70.",
    },
    source: {
      tr: "BIST günlük OHLCV serileri ve TradingView teknik göstergeleri",
      en: "BIST daily OHLCV series & TradingView technical indicators",
      fr: "Séries OHLCV journalières BIST et indicateurs techniques TradingView",
    },
    keywords: ["rsi", "goreli guc", "momentum", "asiri satim", "asiri alim", "oversold", "overbought", "teknik"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=rsi_oversold&view=technical&sort=rsi&dir=asc",
        label: { tr: "RSI aşırı satım taraması (RSI ≤ 30)", en: "RSI oversold screen (RSI ≤ 30)", fr: "Filtre RSI survendu (RSI ≤ 30)" },
        description: { tr: "Günlük RSI(14) değeri 30 ve altındaki BIST hisseleri.", en: "BIST stocks with daily RSI(14) at or below 30.", fr: "Actions BIST avec RSI(14) ≤ 30." },
      },
      {
        kind: "screener",
        href: "/tarama?screen=rsi_overbought&view=technical&sort=rsi&dir=desc",
        label: { tr: "RSI aşırı alım taraması (RSI ≥ 70)", en: "RSI overbought screen (RSI ≥ 70)", fr: "Filtre RSI suracheté (RSI ≥ 70)" },
        description: { tr: "Günlük RSI(14) değeri 70 ve üzerindeki BIST hisseleri.", en: "BIST stocks with daily RSI(14) at or above 70.", fr: "Actions BIST avec RSI(14) ≥ 70." },
      },
      {
        kind: "chart",
        href: "/teknik/THYAO",
        label: { tr: "Teknik analiz ekranı: THYAO", en: "Technical analysis view: THYAO", fr: "Analyse technique : THYAO" },
        description: { tr: "RSI, MACD, Bollinger ve tüm zaman dilimi sinyallerini inceleyin.", en: "Review RSI, MACD, Bollinger Bands and multi-timeframe signals.", fr: "Consultez RSI, MACD, Bollinger et signaux multi-horizons." },
      },
    ],
    relatedSlugs: ["sma-kesisimleri", "reel-getiri"],
  },
  {
    slug: "pddd-orani",
    category: "valuation",
    badge: "PD/DD",
    title: {
      tr: "PD/DD Oranı (Piyasa Değeri / Defter Değeri)",
      en: "P/B Ratio (Price to Book Value)",
      fr: "Ratio C/VC (Cours / Valeur comptable)",
    },
    cardDesc: {
      tr: "Piyasa değerinin şirketin özkaynaklarına oranı; banka, GYO ve holdinglerde temel çarpan.",
      en: "Market cap relative to shareholders' equity; central for banks, REITs and holdings.",
      fr: "Capitalisation rapportée aux capitaux propres ; référence pour banques, foncières et holdings.",
    },
    question: {
      tr: "PD/DD oranı nedir ve neden özellikle bankalar ile GYO'larda kullanılır?",
      en: "What is the P/B ratio and why is it central for banks and REITs?",
      fr: "Qu'est-ce que le ratio C/VC et pourquoi domine-t-il pour les banques ?",
    },
    intro: {
      tr: "PD/DD (Piyasa Değeri / Defter Değeri), şirketin borsa değerini bilançosundaki ana ortaklığa ait özkaynaklara böler. Varlıklarının büyük bölümü finansal alacaklardan veya gayrimenkul portföyünden oluşan bankalar, sigorta şirketleri, GYO'lar ve holdingler için temel değerleme ölçütüdür.",
      en: "P/B (Price-to-Book) divides market capitalization by shareholders' equity. It is the primary valuation lens for asset-heavy financial businesses — banks, insurers, REITs and holding companies — and must be read alongside ROE.",
      fr: "Le ratio Cours / Valeur comptable (C/VC) compare la capitalisation aux capitaux propres. Il est central pour les banques, assureurs, foncières et holdings, et se lit toujours avec le ROE.",
    },
    formula: {
      tr: "PD/DD = Piyasa Değeri / Özkaynaklar (Defter Değeri)",
      en: "P/B = Market Capitalization / Book Equity",
      fr: "C/VC = Capitalisation boursière / Capitaux propres",
    },
    example: {
      tr: "Piyasa değeri 50 milyar TL, ana ortaklığa ait özkaynaklar 40 milyar TL ise PD/DD = 50 / 40 = 1,25; piyasa şirketin defter değerinin %25 üzerinde fiyat biçiyor.",
      en: "With a market cap of 50bn TRY and shareholders' equity of 40bn TRY, P/B = 50 / 40 = 1.25: the market prices the company 25% above book value.",
      fr: "Avec une capitalisation de 50 Md TRY et des capitaux propres de 40 Md TRY, C/VC = 50 / 40 = 1,25 : le marché valorise la société 25 % au-dessus de sa valeur comptable.",
    },
    askTicker: {
      tr: "{t} için PD/DD kaç ve sektör medyanına göre nerede?",
      en: "What is {t}'s P/B and how does it compare with its sector median?",
      fr: "Quel est le C/VC de {t} et où se situe-t-il face à la médiane de son secteur ?",
    },
    points: {
      tr: [
        "PD/DD < 1 olması hissenin muhasebe özkaynağının altında fiyatlandığını gösterir; ancak düşük özkaynak kârlılığı (ROE) varsa bu iskonto kalıcı olabilir.",
        "Yüksek ROE üreten bir şirket haklı olarak daha yüksek PD/DD çarpanıyla işlem görür (PD/DD ≈ ROE × F/K).",
        "Özkaynakları negatif olan şirketlerde PD/DD anlamlı değildir ve sektör medyanına dahil edilmez.",
        "Yazılım ve marka odaklı şirketlerde maddi olmayan varlıklar bilançoda tam yansımadığı için PD/DD yüksek kalabilir.",
      ],
      en: [
        "P/B < 1 means trading below accounting equity, which can be a value opportunity or a reflection of persistently weak ROE.",
        "Higher sustainable ROE justifies a higher P/B multiple (P/B ≈ ROE × P/E).",
        "Negative-equity firms have no meaningful P/B and are excluded from sector medians.",
        "Asset-light software or brand businesses naturally trade at higher P/B ratios.",
      ],
      fr: [
        "Un C/VC < 1 indique une décote sur les fonds propres, parfois justifiée si le ROE reste faible.",
        "Un ROE durablement élevé justifie un C/VC supérieur (C/VC ≈ ROE × PER).",
        "Les capitaux propres négatifs sont exclus des médianes sectorielles.",
        "Les sociétés peu capitalistiques (logiciels, services) affichent naturellement un C/VC plus élevé.",
      ],
    },
    methodology: {
      tr: "Sektör medyanı hesabında yalnızca pozitif PD/DD değerleri dikkate alınır (en az 3 şirket).",
      en: "Sector medians count only positive P/B observations (minimum 3 companies).",
      fr: "Les médianes sectorielles ne retiennent que les valeurs C/VC positives (minimum 3 sociétés).",
    },
    source: {
      tr: "KAP son dönem bilançosu ve TradingView değerleme verisi",
      en: "Latest KAP balance sheet & TradingView valuation feed",
      fr: "Dernier bilan KAP et flux de valorisation TradingView",
    },
    keywords: ["pd/dd", "pddd", "p/b", "pb", "defter degeri", "ozkaynak", "book value", "banka carpani"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=low_pb&view=fundamentals&sort=pb&dir=asc",
        label: { tr: "Düşük PD/DD taraması (PD/DD ≤ 1)", en: "Low P/B screen (P/B ≤ 1)", fr: "Filtre C/VC faible (C/VC ≤ 1)" },
        description: { tr: "Defter değerinin altında veya eşit işlem gören hisseler.", en: "Stocks trading at or below book value.", fr: "Actions cotées à ou sous leur valeur comptable." },
      },
      {
        kind: "sector",
        href: "/sektor/bankalar",
        label: { tr: "Bankalar sektör sayfası", en: "Banks sector page", fr: "Page secteur Banques" },
        description: { tr: "Bankaların PD/DD, F/K ve ROE medyanlarını yan yana görün.", en: "Compare bank P/B, P/E and ROE medians side by side.", fr: "Comparez C/VC, PER et ROE des banques." },
      },
    ],
    relatedSlugs: ["banka-ve-sanayi-oranlari", "roe-ozkaynak-karliligi", "fk-orani"],
  },
  {
    slug: "fd-favok",
    category: "valuation",
    badge: "FD/FAVÖK",
    title: {
      tr: "FD/FAVÖK (Firma Değeri / FAVÖK)",
      en: "EV/EBITDA (Enterprise Value to EBITDA)",
      fr: "VE/EBITDA (Valeur d'entreprise / EBITDA)",
    },
    cardDesc: {
      tr: "Borç yapısını da içeren firma değerinin operasyonel nakit üretim gücüne (FAVÖK) oranı.",
      en: "Debt-inclusive enterprise value divided by operating earnings before depreciation & amortization.",
      fr: "Valeur d'entreprise (dette incluse) rapportée à l'excédent brut d'exploitation (EBITDA).",
    },
    question: {
      tr: "FD/FAVÖK neden F/K'yı tamamlar ve hangi sektörlerde anlamlıdır?",
      en: "Why does EV/EBITDA complement P/E and where does it apply?",
      fr: "Pourquoi le ratio VE/EBITDA complète-t-il le PER ?",
    },
    intro: {
      tr: "FD/FAVÖK, piyasa değerine net borcu ekleyerek şirketin tamamını satın alma maliyetini (Firma Değeri) ölçer ve bunu vergi, faiz ve amortisman öncesi operasyonel kâra (FAVÖK) böler. Farklı borçluluk yapısına sahip sanayi, enerji, perakende ve ulaştırma şirketlerini kıyaslamak için F/K'dan daha temiz bir zemin sunar.",
      en: "EV/EBITDA adds net debt to market cap to measure the total acquisition cost of a business (Enterprise Value) and compares it to operating cash earnings (EBITDA). It enables cleaner comparisons across industrial, energy, retail and airline peers with different leverage.",
      fr: "VE/EBITDA intègre la dette nette dans la valeur de l'entreprise pour la rapporter à l'EBITDA opérationnel, facilitant la comparaison entre entreprises industrielles différemment endettées.",
    },
    formula: {
      tr: "FD/FAVÖK = (Piyasa Değeri + Net Borç) / FAVÖK (TTM)",
      en: "EV/EBITDA = (Market Cap + Net Debt) / EBITDA (TTM)",
      fr: "VE/EBITDA = (Capitalisation + Dette nette) / EBITDA (TTM)",
    },
    example: {
      tr: "Piyasa değeri 80 milyar TL, net borç 20 milyar TL, son 12 ay FAVÖK 25 milyar TL ise FD/FAVÖK = (80 + 20) / 25 = 4.",
      en: "With a market cap of 80bn TRY, net debt of 20bn TRY and TTM EBITDA of 25bn TRY, EV/EBITDA = (80 + 20) / 25 = 4.",
      fr: "Avec une capitalisation de 80 Md TRY, une dette nette de 20 Md TRY et un EBITDA TTM de 25 Md TRY, VE/EBITDA = (80 + 20) / 25 = 4.",
    },
    askTicker: {
      tr: "{t} için FD/FAVÖK kaç ve nasıl hesaplandı?",
      en: "What is {t}'s EV/EBITDA and how was it calculated?",
      fr: "Quel est le VE/EBITDA de {t} et comment est-il calculé ?",
    },
    points: {
      tr: [
        "Yüksek borçlu şirketlerde F/K düşük görünse bile net borç eklendiğinde FD/FAVÖK yüksek çıkabilir.",
        "Bankalar, sigorta şirketleri ve finansal kurumlarda borç iş modelinin hammaddesidir; bu yüzden FD/FAVÖK finans sektöründe kullanılmaz.",
        "FAVÖK yatırım harcamalarını (CAPEX) düşmez; çok yüksek bakım yatırımı gerektiren sektörlerde nakit akışı ayrıca kontrol edilmelidir.",
        "FAVÖK negatif olduğunda oran tanımlı değildir.",
      ],
      en: [
        "Heavily leveraged firms can look cheap on P/E while looking expensive on EV/EBITDA once net debt is included.",
        "Banks and insurers treat deposits and debt as operating inventory, so EV/EBITDA is not applicable to financials.",
        "EBITDA excludes capital expenditure (CAPEX); always check free cash flow in capital-intensive industries.",
        "The ratio is undefined when trailing EBITDA is negative.",
      ],
      fr: [
        "Une forte dette peut rendre le PER bas tout en laissant le VE/EBITDA élevé.",
        "Le ratio ne s'applique pas aux banques ni aux assureurs, où la dette fait partie du métier.",
        "L'EBITDA exclut les investissements (CAPEX) ; vérifiez le flux de trésorerie libre.",
        "Le multiple n'est pas défini lorsque l'EBITDA est négatif.",
      ],
    },
    methodology: {
      tr: "Son 12 ay (TTM) pozitif FAVÖK üreten sanayi ve hizmet şirketleri için hesaplanır; banka ve sigorta karşılaştırmalarında otomatik gizlenir.",
      en: "Computed for non-financial stocks with positive trailing 12-month EBITDA; hidden automatically in bank/insurer peer comparisons.",
      fr: "Calculé pour les sociétés non financières à EBITDA TTM positif ; masqué automatiquement pour les banques et assureurs.",
    },
    source: {
      tr: "KAP finansal tabloları ve TradingView TTM çarpanları",
      en: "KAP financial statements & TradingView TTM multiples",
      fr: "États financiers KAP et multiples TTM TradingView",
    },
    keywords: ["fd/favok", "fdfavok", "ev/ebitda", "evebitda", "favok", "ebitda", "firma degeri", "sanayi"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=low_ev_ebitda&view=fundamentals&sort=ev_ebitda&dir=asc",
        label: { tr: "Düşük FD/FAVÖK taraması (≤ 6)", en: "Low EV/EBITDA screen (≤ 6)", fr: "Filtre VE/EBITDA faible (≤ 6)" },
        description: { tr: "FD/FAVÖK oranı 6 ve altındaki BIST şirketleri.", en: "BIST stocks trading at EV/EBITDA ≤ 6.", fr: "Actions BIST avec VE/EBITDA ≤ 6." },
      },
      {
        kind: "index",
        href: "/endeks/bist-sinai",
        label: { tr: "BIST Sınai endeks sayfası", en: "BIST Industrials index page", fr: "Page indice BIST Industrie" },
        description: { tr: "Sanayi şirketlerinin medyan FD/FAVÖK ve kârlılık verileri.", en: "Industrial constituent EV/EBITDA and profitability medians.", fr: "Médianes VE/EBITDA et rentabilité de l'industrie." },
      },
    ],
    relatedSlugs: ["banka-ve-sanayi-oranlari", "fk-orani", "net-borc-favok"],
  },
  {
    slug: "roe-ozkaynak-karliligi",
    category: "profitability",
    badge: "ROE",
    title: {
      tr: "ROE (Özkaynak Kârlılığı)",
      en: "ROE (Return on Equity)",
      fr: "ROE (Rentabilité des capitaux propres)",
    },
    cardDesc: {
      tr: "Şirketin ortakların sermayesiyle ne kadar net kâr ürettiğini ölçen ana verimlilik oranı.",
      en: "Net income generated per unit of shareholders' equity — the headline capital efficiency metric.",
      fr: "Bénéfice net généré rapporté aux capitaux propres — mesure clé d'efficacité du capital.",
    },
    question: {
      tr: "ROE (Özkaynak Kârlılığı) nedir ve enflasyon ortamında nasıl okunmalıdır?",
      en: "What is ROE and how should it be evaluated under inflation?",
      fr: "Qu'est-ce que le ROE et comment l'évaluer face à l'inflation ?",
    },
    intro: {
      tr: "ROE (Return on Equity), şirketin son 12 aylık net kârını özkaynaklarına bölerek sermaye verimliliğini gösterir. Türkiye gibi yüksek faiz ve enflasyon dönemlerinde bir şirketin ROE'sinin yalnızca pozitif olması değil, enflasyon ve risksiz faiz oranıyla karşılaştırılması da önem taşır.",
      en: "ROE (Return on Equity) divides trailing 12-month net income by shareholders' equity. In a high-rate, high-inflation environment, evaluate ROE not just against zero, but relative to inflation, the risk-free yield and sector peers.",
      fr: "Le ROE rapporte le résultat net sur 12 mois aux capitaux propres. En période d'inflation et de taux élevés, comparez le ROE au taux sans risque, à l'inflation et aux pairs du secteur.",
    },
    formula: {
      tr: "ROE (%) = (Net Kâr (TTM) / Özkaynaklar) × 100",
      en: "ROE (%) = (Net Income (TTM) / Shareholders' Equity) × 100",
      fr: "ROE (%) = (Résultat net (TTM) / Capitaux propres) × 100",
    },
    example: {
      tr: "Son 12 ay net kârı 12 milyar TL, özkaynakları 40 milyar TL olan şirkette ROE = 12 / 40 = %30'dur.",
      en: "A company with 12bn TRY of trailing 12-month net income and 40bn TRY of equity has ROE = 12 / 40 = 30%.",
      fr: "Une société affichant 12 Md TRY de résultat net sur 12 mois et 40 Md TRY de capitaux propres a un ROE = 12 / 40 = 30 %.",
    },
    askTicker: {
      tr: "{t} için ROE (özkaynak kârlılığı) kaç ve nasıl hesaplandı?",
      en: "What is {t}'s ROE and how was it calculated?",
      fr: "Quel est le ROE de {t} et comment est-il calculé ?",
    },
    points: {
      tr: [
        "Yüksek borçluluk özkaynağı küçülttüğü için ROE'yi yapay olarak yükseltebilir; bu yüzden ROE her zaman Net Borç / FAVÖK ve ROA ile birlikte okunmalıdır.",
        "DuPont ayrışması: ROE = Net Kâr Marjı × Aktif Devir Hızı × Finansal Kaldıraç.",
        "Bankalarda PD/DD ile ROE arasında güçlü bir ilişki vardır; sektör medyanının üstünde sürdürülebilir ROE daha yüksek PD/DD'yi destekler.",
      ],
      en: [
        "High financial leverage shrinks equity and can inflate ROE; always check Net Debt / EBITDA and ROA alongside ROE.",
        "DuPont identity: ROE = Net Margin × Asset Turnover × Financial Leverage.",
        "For banks, sustainable ROE above sector median directly supports higher P/B multiples.",
      ],
      fr: [
        "Un levier élevé peut gonfler artificiellement le ROE ; croisez-le toujours avec le ROA et l'endettement.",
        "Décomposition DuPont : ROE = Marge nette × Rotation de l'actif × Levier financier.",
        "Chez les banques, un ROE durablement supérieur à la médiane soutient un C/VC plus élevé.",
      ],
    },
    methodology: {
      tr: "Sektör medyanları tüm sonlu ROE gözlemleri (negatif değerler dahil) üzerinden hesaplanır; böylece kârlılık dağılımı olduğundan iyimser görünmez.",
      en: "Sector medians include all finite ROE values (including negative ones) so sector profitability is not biased upward.",
      fr: "Les médianes sectorielles incluent toutes les valeurs finies de ROE (y compris négatives) pour éviter tout biais optimiste.",
    },
    source: {
      tr: "KAP finansal tabloları ve TradingView kârlılık göstergeleri",
      en: "KAP financial statements & TradingView profitability feed",
      fr: "États financiers KAP et indicateurs de rentabilité TradingView",
    },
    keywords: ["roe", "ozkaynak karliligi", "return on equity", "karlilik", "verimlilik", "dupont"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=high_roe&view=fundamentals&sort=roe&dir=desc",
        label: { tr: "Yüksek ROE taraması (ROE ≥ %25)", en: "High ROE screen (ROE ≥ 25%)", fr: "Filtre ROE élevé (ROE ≥ 25 %)" },
        description: { tr: "Özkaynak kârlılığı %25 ve üzerindeki BIST hisseleri.", en: "BIST companies with ROE of 25% or higher.", fr: "Sociétés du BIST avec un ROE ≥ 25 %." },
      },
      {
        kind: "screener",
        href: "/tarama?screen=roe_above_sector&view=fundamentals&sort=roe&dir=desc",
        label: { tr: "ROE sektör medyanının üstündekiler", en: "ROE above KAP sector median", fr: "ROE au-dessus de la médiane sectorielle" },
        description: { tr: "Kendi KAP sektörünün medyanından daha kârlı şirketler.", en: "Companies earning higher ROE than their KAP sector median.", fr: "Sociétés plus rentables que la médiane de leur secteur." },
      },
    ],
    relatedSlugs: ["pddd-orani", "ttm-son-12-ay", "sektor-medyani"],
  },
  {
    slug: "temettu-verimi",
    category: "valuation",
    badge: "TEMETTÜ",
    title: {
      tr: "Temettü Verimi ve Toplam Getiri",
      en: "Dividend Yield & Total Return",
      fr: "Rendement du dividende et rendement total",
    },
    cardDesc: {
      tr: "Son 12 ayda hisse başına ödenen nakit temettünün güncel fiyata oranı ve yeniden yatırım etkisi.",
      en: "Trailing 12-month cash dividends per share divided by price, plus reinvestment impact.",
      fr: "Dividendes en numéraire versés sur 12 mois rapportés au cours, et effet de réinvestissement.",
    },
    question: {
      tr: "Temettü verimi nasıl hesaplanır ve temettü ödenince hisse fiyatı neden düşer?",
      en: "How is dividend yield calculated and why does the share price adjust on ex-date?",
      fr: "Comment calcule-t-on le rendement du dividende et pourquoi le cours s'ajuste-t-il au détachement ?",
    },
    intro: {
      tr: "Temettü verimi, şirketin son 12 ayda dağıttığı hisse başına brüt nakit temettünün güncel hisse fiyatına oranıdır. Hak kullanım (ex-dividend) tarihinde hisse teorik olarak temettü tutarı kadar aşağıdan açılır; bu yüzden uzun vadeli getiriyi ölçerken yalnızca fiyat grafiğine değil, temettülerin yeniden yatırıldığı toplam getiriye bakmak gerekir.",
      en: "Dividend yield measures trailing 12-month gross cash dividends per share as a percentage of the current share price. Because the share price adjusts downward by the dividend on ex-date, long-term performance should be measured with Total Return (dividends reinvested).",
      fr: "Le rendement du dividende rapporte les dividendes bruts versés sur 12 mois au cours actuel. Le cours s'ajustant à la baisse au détachement, le rendement total (dividendes réinvestis) reflète mieux la performance de long terme.",
    },
    formula: {
      tr: "Temettü Verimi (%) = (Son 12 Ay Hisse Başına Nakit Temettü / Hisse Fiyatı) × 100",
      en: "Dividend Yield (%) = (Trailing 12M Cash Dividends per Share / Share Price) × 100",
      fr: "Rendement (%) = (Dividendes en numéraire 12M / Cours) × 100",
    },
    example: {
      tr: "Son 12 ayda hisse başına 6 TL brüt nakit temettü ödenmiş ve hisse fiyatı 150 TL ise temettü verimi = 6 / 150 = %4'tür.",
      en: "If 6 TRY of gross cash dividends per share were paid over the last 12 months and the share price is 150 TRY, dividend yield = 6 / 150 = 4%.",
      fr: "Si 6 TRY de dividendes bruts par action ont été versés sur 12 mois et que le cours est de 150 TRY, le rendement = 6 / 150 = 4 %.",
    },
    askTicker: {
      tr: "{t} için temettü verimi kaç, son yıllarda ne kadar temettü dağıttı?",
      en: "What is {t}'s dividend yield and how much has it paid in recent years?",
      fr: "Quel est le rendement du dividende de {t} et combien a-t-il versé ces dernières années ?",
    },
    points: {
      tr: [
        "Çok yüksek görünen temettü verimi bazen temettü artışı değil, hisse fiyatının sert düşmesi sonucu oluşur ('temettü tuzağı').",
        "Süreklilik için dağıtma oranı, serbest nakit akışı ve son 5 yıllık temettü geçmişi (Temel Analiz → Temettü Geçmişi) kontrol edilmelidir.",
        "Hisse Analizi fiyat grafiklerinde 'Toplam Getiri' seçeneği temettülerin hak kullanım gününde hisseye yeniden yatırıldığı eğriyi çizer.",
        "Sektör temettü verimi medyanı yalnızca temettü ödeyen şirketler üzerinden hesaplanır.",
      ],
      en: [
        "An unusually high yield can result from a sharp share-price drop rather than sustainable payouts (a dividend trap).",
        "Check payout sustainability, free cash flow and multi-year history in the Dividend History card.",
        "Price charts offer a Total Return overlay that reinvests each cash dividend on its ex-date.",
        "Sector dividend yield medians are computed across dividend payers only.",
      ],
      fr: [
        "Un rendement très élevé peut provenir d'une chute du cours plutôt que d'une hausse pérenne du dividende.",
        "Vérifiez l'historique pluriannuel et la génération de trésorerie dans la fiche dividende.",
        "Les graphiques proposent la courbe de rendement total (dividendes réinvestis au détachement).",
        "La médiane sectorielle de rendement ne compte que les sociétés distributrices.",
      ],
    },
    methodology: {
      tr: "Temettü verimi medyanında yalnızca pozitif verime sahip (temettü dağıtan) şirketler sayılır; grafiklerdeki toplam getiri serisi her hak kullanım gününde `1 + D / önceki kapanış` çarpanıyla güncellenir.",
      en: "Dividend yield medians count payers only (positive yield); chart total-return curves step up by `1 + D / prior close` on each ex-date.",
      fr: "Les médianes ne comptent que les payeurs ; la courbe de rendement total applique `1 + D / clôture précédente` à chaque date de détachement.",
    },
    source: {
      tr: "KAP temettü dağıtım bildirimleri ve TradingView temettü verisi",
      en: "KAP dividend disclosures & TradingView dividend dataset",
      fr: "Déclarations de dividendes KAP et données TradingView",
    },
    keywords: ["temettu", "temettu verimi", "dividend", "dividend yield", "toplam getiri", "total return", "nakit kar payi"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=high_dividend&view=fundamentals&sort=dividend_yield&dir=desc",
        label: { tr: "Yüksek temettü taraması (≥ %4)", en: "High dividend screen (≥ 4%)", fr: "Filtre dividende élevé (≥ 4 %)" },
        description: { tr: "Son 12 ay temettü verimi %4 ve üzerindeki BIST hisseleri.", en: "BIST stocks yielding 4% or more over the trailing 12 months.", fr: "Actions BIST offrant un rendement ≥ 4 %." },
      },
      {
        kind: "index",
        href: "/endeks/bist-temettu",
        label: { tr: "BIST Temettü endeks sayfası", en: "BIST Dividend index page", fr: "Page indice BIST Dividendes" },
        description: { tr: "BIST Temettü (XTMTU) endeksindeki şirketler ve medyan oranlar.", en: "Constituents and medians of the BIST Dividend index (XTMTU).", fr: "Composants et médianes de l'indice BIST Dividendes." },
      },
    ],
    relatedSlugs: ["reel-getiri", "fk-orani", "roe-ozkaynak-karliligi"],
  },
  {
    slug: "banka-ve-sanayi-oranlari",
    category: "sector",
    badge: "BANKA / SINAİ",
    title: {
      tr: "Banka ve Sanayi Şirketlerinde Oran Farkları",
      en: "Bank vs. Industrial Financial Ratios",
      fr: "Ratios : banques vs sociétés industrielles",
    },
    cardDesc: {
      tr: "Neden bankalarda FD/FAVÖK ve cari oran kullanılmaz, hangi oranlara odaklanılır?",
      en: "Why EV/EBITDA and current ratio do not apply to banks, and which metrics replace them.",
      fr: "Pourquoi VE/EBITDA et ratio de liquidité ne s'appliquent pas aux banques.",
    },
    question: {
      tr: "Banka bilançoları sanayi şirketlerinden nasıl ayrılır ve hangi oranlarla karşılaştırılır?",
      en: "How do bank balance sheets differ from industrials and which ratios matter?",
      fr: "En quoi les bilans bancaires diffèrent-ils de l'industrie ?",
    },
    intro: {
      tr: "Sanayi şirketlerinde borç, fabrikaları ve stokları finanse eden bir kaynaktır; bankalarda ise mevduat ve krediler işin kendisidir. Bu yapısal fark nedeniyle tüm BIST hisselerini tek bir şablonla puanlamak yanıltıcı olur: bankalar PD/DD, ROE, net faiz marjı ve sermaye yeterliliğiyle; sanayi şirketleri ise FD/FAVÖK, FAVÖK marjı, Net Borç/FAVÖK ve cari oranla değerlendirilir.",
      en: "For an industrial firm, debt funds factories and inventory; for a bank, deposits and loans are the product itself. Scoring both with identical weights misleads: analyze banks with P/B, ROE and capital adequacy, and industrials with EV/EBITDA, operating margins, Net Debt/EBITDA and current ratio.",
      fr: "Dans l'industrie, la dette finance l'outil de production ; dans une banque, dépôts et crédits sont le métier même. Analysez les banques via C/VC et ROE, et l'industrie via VE/EBITDA, marges et dette nette/EBITDA.",
    },
    askTicker: {
      tr: "{t} için hangi oranlar hesaplanıyor, hangileri hesaplanmıyor?",
      en: "Which ratios are calculated for {t}, and which are not?",
      fr: "Quels ratios sont calculés pour {t}, et lesquels ne le sont pas ?",
    },
    points: {
      tr: [
        "Bankalarda brüt kâr marjı, FAVÖK, FD/FAVÖK ve cari oran muhasebe yapısı gereği anlamlı değildir.",
        "Banka analizinde birincil değerleme ikilisi PD/DD ve ROE (Özkaynak Kârlılığı) dengesidir.",
        "Sanayi, enerji, ulaştırma ve perakendede borçluluk farklarını görmek için F/K'nın yanında mutlaka FD/FAVÖK ve Net Borç/FAVÖK incelenir.",
        "Holdingler ve GYO'larda ise net aktif değer (NAD) iskontosu ve PD/DD ön plana çıkar.",
      ],
      en: [
        "Gross margin, EBITDA, EV/EBITDA and current ratio are structurally meaningless for banks.",
        "The core bank valuation pair is P/B relative to sustainable ROE.",
        "For industrials, energy, transport and retail, pair P/E with EV/EBITDA and Net Debt / EBITDA.",
        "Holdings and REITs are commonly evaluated via P/B and discount to net asset value (NAV).",
      ],
      fr: [
        "Marge brute, EBITDA, VE/EBITDA et ratio courant n'ont pas de sens pour une banque.",
        "L'évaluation bancaire repose d'abord sur le couple C/VC et ROE.",
        "Dans l'industrie et les services, associez PER, VE/EBITDA et Dette nette / EBITDA.",
        "Holdings et foncières s'analysent avant tout par le C/VC et la décote sur actif net.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi emsal tabloları her şirketi yalnızca kendi KAP sektörüyle kıyaslar; bir sektörde anlamlı olmayan sütunları (ör. bankalarda FD/FAVÖK) otomatik olarak gizler.",
      en: "Hisse Analizi peer tables compare each stock exclusively within its KAP sector and automatically omit columns that do not apply (such as EV/EBITDA for banks).",
      fr: "Les tableaux de pairs comparent chaque action uniquement à son secteur KAP et masquent automatiquement les colonnes non pertinentes.",
    },
    source: {
      tr: "KAP sektör sınıflandırması (48 KAP sektörü) ve BDDK/TFRS finansal tabloları",
      en: "KAP sector classification (48 sectors) & TFRS/BRSA statements",
      fr: "Classification sectorielle KAP (48 secteurs) et états financiers",
    },
    keywords: ["banka", "sanayi", "banka oranlari", "finans", "holding", "gyo", "bddk", "sektor farki", "emsal"],
    actions: [
      {
        kind: "sector",
        href: "/sektor/bankalar",
        label: { tr: "Bankalar sektör sayfası", en: "Banks sector page", fr: "Page secteur Banques" },
        description: { tr: "Tüm BIST bankaları, PD/DD, F/K ve ROE medyanları.", en: "All BIST banks with P/B, P/E and ROE medians.", fr: "Toutes les banques BIST et leurs médianes." },
      },
      {
        kind: "index",
        href: "/endeks/bist-banka",
        label: { tr: "BIST Banka (XBANK) endeksi", en: "BIST Banks (XBANK) index", fr: "Indice BIST Banques (XBANK)" },
        description: { tr: "XBANK grafiği ve bileşen hisseleri.", en: "XBANK index chart and constituents.", fr: "Graphique et composants de XBANK." },
      },
      {
        kind: "index",
        href: "/endeks/bist-sinai",
        label: { tr: "BIST Sınai (XUSIN) endeksi", en: "BIST Industrials (XUSIN) index", fr: "Indice BIST Industrie (XUSIN)" },
        description: { tr: "Sanayi endeksi bileşenleri, medyan FD/FAVÖK ve kârlılık.", en: "Industrial index constituents and EV/EBITDA medians.", fr: "Composants et médianes de BIST Industrie." },
      },
    ],
    relatedSlugs: ["pddd-orani", "fd-favok", "sektor-medyani"],
  },
  {
    slug: "sma-kesisimleri",
    category: "technical",
    badge: "SMA 50/200",
    title: {
      tr: "SMA 50 / 200 ve Altın / Ölüm Kesişimi",
      en: "SMA 50 / 200 & Golden / Death Cross",
      fr: "MM 50 / 200 et croisements doré / mortel",
    },
    cardDesc: {
      tr: "Orta ve uzun vadeli trend filtresi; 50 günlük ortalamanın 200 günlük ortalamayı kesmesi.",
      en: "Medium- and long-term trend filter tracking how the 50-day average crosses the 200-day.",
      fr: "Filtre de tendance moyen/long terme suivant le croisement des moyennes mobiles 50 et 200 jours.",
    },
    question: {
      tr: "Altın kesişim (Golden Cross) ve ölüm kesişimi (Death Cross) nedir?",
      en: "What are Golden Cross and Death Cross signals?",
      fr: "Que signifient un croisement doré (Golden Cross) et un croisement mortel ?",
    },
    intro: {
      tr: "Basit hareketli ortalamalar (SMA 50 ve SMA 200), günlük fiyat gürültüsünü yumuşatarak ana trend yönünü gösterir. Fiyatın her iki ortalamanın üzerinde olması yükseliş eğilimine işaret eder; SMA 50'nin SMA 200'ü yukarı kesmesi Altın Kesişim (Golden Cross), aşağı kesmesi Ölüm Kesişimi (Death Cross) olarak adlandırılır.",
      en: "Simple Moving Averages (SMA 50 and SMA 200) smooth daily noise to expose the primary trend. Price above both signals an uptrend; SMA 50 crossing above SMA 200 is a Golden Cross, while crossing below is a Death Cross.",
      fr: "Les moyennes mobiles simples (MM 50 et MM 200) lissent le bruit quotidien pour dégager la tendance de fond. Le passage de la MM 50 au-dessus de la MM 200 forme un Golden Cross ; au-dessous, un Death Cross.",
    },
    formula: {
      tr: "SMA(n) = Son n günlük kapanış fiyatlarının aritmetik ortalaması",
      en: "SMA(n) = Arithmetic mean of the last n daily closing prices",
      fr: "MM(n) = Moyenne arithmétique des n derniers cours de clôture journaliers",
    },
    example: {
      tr: "Son beş kapanış 10, 11, 12, 13 ve 14 TL ise SMA(5) = 60 / 5 = 12 TL'dir. SMA 50 ve SMA 200 aynı hesabı 50 ve 200 günlük kapanışlarla yapar.",
      en: "If the last five closes are 10, 11, 12, 13 and 14 TRY, SMA(5) = 60 / 5 = 12 TRY. SMA 50 and SMA 200 apply the same calculation to 50 and 200 daily closes.",
      fr: "Si les cinq dernières clôtures sont 10, 11, 12, 13 et 14 TRY, MM(5) = 60 / 5 = 12 TRY. Les MM 50 et MM 200 appliquent le même calcul à 50 et 200 clôtures.",
    },
    askTicker: {
      tr: "{t} fiyatı SMA 50 ve SMA 200'e göre nerede?",
      en: "Where is {t}'s price relative to its SMA 50 and SMA 200?",
      fr: "Où se situe le cours de {t} par rapport à ses MM 50 et MM 200 ?",
    },
    points: {
      tr: [
        "Hareketli ortalamalar gecikmeli (lagging) göstergelerdir; dip veya tepeyi yakalamaktan çok trend teyidi için kullanılır.",
        "Yatay (bant içi) piyasalarda kesişimler sık sık yanlış sinyal (whipsaw) üretebilir.",
        "Hisse Analizi'nde fiyatın SMA 50 ve SMA 200'e yüzde uzaklığı hem teknik taramada hem hisse sayfasında gösterilir.",
      ],
      en: [
        "Moving averages are lagging indicators designed to confirm trends rather than call exact tops or bottoms.",
        "Sideways, range-bound markets frequently produce false whipsaw crosses.",
        "Hisse Analizi tracks percentage distance to both SMA 50 and SMA 200 in the screener and technical cards.",
      ],
      fr: [
        "Les moyennes mobiles sont des indicateurs retardés utiles pour confirmer une tendance plutôt que saisir un retournement exact.",
        "En marché sans tendance, les croisements génèrent souvent de faux signaux.",
        "L'écart en pourcentage aux MM 50 et MM 200 est disponible dans le filtre et l'analyse technique.",
      ],
    },
    methodology: {
      tr: "Tarama ekranındaki 'Altın Kesişim' ve 'Ölüm Kesişimi' filtreleri son günlük barda SMA 50 ve SMA 200'ün yön değiştirdiği hisseleri yakalar; 'Yükseliş trendi' ise fiyatın her iki ortalamanın üzerinde olmasını arar.",
      en: "Screener cross filters detect SMA 50 / SMA 200 crossovers on the latest daily bar, while the Uptrend screen requires price above both averages.",
      fr: "Les filtres de croisement détectent le passage MM 50 / MM 200 sur la dernière séance ; le filtre Tendance haussière exige un cours au-dessus des deux moyennes.",
    },
    source: {
      tr: "BIST günlük kapanış serileri ve TradingView SMA hesaplaması",
      en: "BIST daily closes & TradingView SMA calculation",
      fr: "Clôtures journalières BIST et calcul MM TradingView",
    },
    keywords: ["sma", "ema", "hareketli ortalama", "altin kesisim", "golden cross", "death cross", "trend", "teknik"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=uptrend&view=technical&sort=sma200_dist&dir=desc",
        label: { tr: "Yükseliş trendi taraması (Fiyat > SMA 50 & 200)", en: "Uptrend screen (Price > SMA 50 & 200)", fr: "Filtre tendance haussière (Cours > MM 50 & 200)" },
        description: { tr: "Hem 50 hem 200 günlük ortalamasının üzerindeki hisseler.", en: "Stocks trading above both 50-day and 200-day moving averages.", fr: "Actions au-dessus de leurs MM 50 et MM 200." },
      },
      {
        kind: "screener",
        href: "/tarama?screen=golden_cross&view=technical",
        label: { tr: "Altın kesişim (Golden Cross) taraması", en: "Golden Cross screen", fr: "Filtre Golden Cross" },
        description: { tr: "Son günlük barda SMA 50'nin SMA 200'ü yukarı kestiği hisseler.", en: "Stocks printing a fresh SMA 50 / SMA 200 golden cross.", fr: "Actions affichant un Golden Cross sur la dernière séance." },
      },
    ],
    relatedSlugs: ["rsi", "reel-getiri"],
  },
  {
    slug: "sektor-medyani",
    category: "sector",
    badge: "MEDYAN",
    title: {
      tr: "Sektör Medyanı ve Emsal Karşılaştırması",
      en: "Sector Median & Peer Comparison",
      fr: "Médiane sectorielle et comparaison aux pairs",
    },
    cardDesc: {
      tr: "Aritmetik ortalama yerine neden medyan kullanılır ve KAP sektör eşiği (en az 3 şirket) nasıl işler?",
      en: "Why medians outperform arithmetic averages for multiples and how the 3-company KAP rule works.",
      fr: "Pourquoi la médiane surpasse la moyenne arithmétique pour les multiples financiers.",
    },
    question: {
      tr: "Sektör karşılaştırmasında aritmetik ortalama yerine neden medyan kullanılır?",
      en: "Why use sector medians instead of simple averages when comparing stocks?",
      fr: "Pourquoi privilégier la médiane à la moyenne dans les comparaisons sectorielles ?",
    },
    intro: {
      tr: "Finansal çarpanlarda tek bir şirketin çok düşük kâr nedeniyle 250x F/K'ya çıkması, sektörün aritmetik ortalamasını tamamen bozar. Medyan (ortanca değer), şirketleri küçükten büyüğe sıralayıp ortadaki değeri aldığı için uç değerlere karşı dayanıklıdır ve tipik emsal şirketin seviyesini yansıtır.",
      en: "A single company with tiny earnings and a 250x P/E distorts an arithmetic sector average beyond usefulness. The median — the middle value of the sorted peers — is robust to outliers and represents the typical peer in the sector.",
      fr: "Une seule entreprise affichant un PER de 250x fausse complètement la moyenne arithmétique d'un secteur. La médiane résiste aux valeurs extrêmes et reflète le niveau typique des pairs.",
    },
    example: {
      tr: "F/K değerleri 6, 8, 9, 12 ve 250 olan beş şirketlik bir sektörde aritmetik ortalama 57, medyan ise 9'dur; tipik şirketi medyan anlatır.",
      en: "In a five-company sector with P/E values of 6, 8, 9, 12 and 250, the arithmetic mean is 57 but the median is 9 — the median describes the typical company.",
      fr: "Dans un secteur de cinq sociétés aux PER de 6, 8, 9, 12 et 250, la moyenne arithmétique est de 57 mais la médiane de 9 : c'est elle qui décrit la société typique.",
    },
    askTicker: {
      tr: "{t} hangi KAP sektöründe, oranları sektör medyanına göre nasıl?",
      en: "Which KAP sector is {t} in, and how do its ratios compare with the sector median?",
      fr: "Dans quel secteur KAP se trouve {t}, et comment ses ratios se comparent-ils à la médiane ?",
    },
    points: {
      tr: [
        "Hisse Analizi'nde bir KAP sektöründe en az 3 geçerli şirket yoksa medyan üretilmez (küçük örneklem gürültüsünü önlemek için).",
        "F/K, PD/DD ve FD/FAVÖK medyanlarına yalnızca pozitif değerli şirketler girer; temettü verimi medyanı ise yalnızca temettü ödeyenleri sayar.",
        "ROE, net kâr marjı ve fiyat performans medyanlarına negatif değerler de dahil edilir.",
        "Tarama ekranındaki 'sektör medyanının altında/üstünde' filtreleri her zaman tüm BIST evrenindeki sektör medyanını referans alır; başka filtre ekleseniz de kıstas kaymaz.",
      ],
      en: [
        "Hisse Analizi requires at least 3 valid companies in a KAP sector before reporting a median.",
        "P/E, P/B and EV/EBITDA medians count positive multiples only; dividend yield medians count payers only.",
        "ROE, net margin and return medians include negative values so sector health is not overstated.",
        "Relative screener presets always benchmark against the full-universe KAP sector median, even when combined with other filters.",
      ],
      fr: [
        "Hisse Analizi exige au moins 3 sociétés valides dans un secteur KAP avant d'afficher une médiane.",
        "Les médianes de PER, C/VC et VE/EBITDA ne comptent que les valeurs positives ; le rendement ne compte que les payeurs.",
        "Les médianes de ROE, marge nette et performance incluent les valeurs négatives.",
        "Les filtres relatifs comparent toujours à la médiane complète du secteur KAP.",
      ],
    },
    methodology: {
      tr: "Tüm sektör sayfaları, hisse sayfaları ve taramadaki göreli filtreler aynı KAP sektör anahtarlarını ve aynı medyan kurallarını (en az 3 şirket) paylaşır.",
      en: "Sector discovery pages, stock peer cards and screener relative filters all share the exact same KAP sector keys and median rules (at least 3 companies).",
      fr: "Les pages secteurs, fiches valeurs et filtres relatifs partagent les mêmes clés KAP et la même règle de médiane (au moins 3 sociétés).",
    },
    source: {
      tr: "KAP resmi sektör sınıflandırması ve BIST tarama evreni",
      en: "Official KAP sector registry & BIST screener universe",
      fr: "Référentiel sectoriel officiel KAP et univers BIST",
    },
    keywords: ["medyan", "sektor medyani", "emsal", "karsilastirma", "kap sektor", "peer", "median", "uc deger"],
    actions: [
      {
        kind: "sector",
        href: "/sektor",
        label: { tr: "Tüm KAP sektörlerini keşfet", en: "Browse all KAP sectors", fr: "Explorer tous les secteurs KAP" },
        description: { tr: "48 KAP sektörünün şirket sayısı ve canlı medyan çarpanları.", en: "Company counts and live median multiples across all KAP sectors.", fr: "Nombre de sociétés et médianes de tous les secteurs KAP." },
      },
      {
        kind: "screener",
        href: "/tarama?screen=pe_below_sector&view=fundamentals&sort=pe&dir=asc",
        label: { tr: "Sektör medyanının altında F/K taraması", en: "Screen P/E below sector median", fr: "Filtrer PER sous la médiane sectorielle" },
        description: { tr: "Kendi sektörünün ortanca F/K'sından ucuz işlem gören hisseler.", en: "Stocks trading below their own sector's median P/E.", fr: "Actions sous le PER médian de leur secteur." },
      },
    ],
    relatedSlugs: ["banka-ve-sanayi-oranlari", "fk-orani", "pddd-orani"],
  },
  {
    slug: "net-borc-favok",
    category: "profitability",
    badge: "BORÇ / FAVÖK",
    title: {
      tr: "Net Borç / FAVÖK ve Cari Oran",
      en: "Net Debt / EBITDA & Current Ratio",
      fr: "Dette nette / EBITDA et ratio de liquidité",
    },
    cardDesc: {
      tr: "Şirketin borcunu operasyonel kârıyla kaç yılda ödeyebileceği ve kısa vadeli ödeme gücü.",
      en: "How many years of operating cash earnings it takes to repay net debt, plus short-term liquidity.",
      fr: "Nombre d'années d'EBITDA nécessaires pour rembourser la dette nette, et liquidité à court terme.",
    },
    question: {
      tr: "Net Borç / FAVÖK ve Cari Oran bir şirketin finansal sağlığını nasıl gösterir?",
      en: "How do Net Debt / EBITDA and Current Ratio measure balance-sheet health?",
      fr: "Comment la Dette nette / EBITDA et le ratio courant mesurent-ils la solidité financière ?",
    },
    intro: {
      tr: "Yüksek faiz ortamında bilanço dayanıklılığı en az büyüme kadar kritiktir. Net Borç / FAVÖK, finansal borçlardan nakit ve benzerlerini çıkardıktan sonra kalan net borcun son 12 aylık FAVÖK'e oranını verir; Cari Oran ise dönen varlıkların kısa vadeli yükümlülükleri karşılama gücünü ölçer.",
      en: "In a high-interest-rate environment, balance-sheet resilience matters as much as growth. Net Debt / EBITDA shows how many years of EBITDA equal net financial debt, while Current Ratio measures short-term assets covering short-term liabilities.",
      fr: "En période de taux élevés, la solidité du bilan est décisive. La Dette nette / EBITDA mesure le levier opérationnel, tandis que le ratio courant mesure la couverture des dettes à court terme.",
    },
    formula: {
      tr: "Net Borç / FAVÖK = (Finansal Borçlar − Nakit) / FAVÖK (TTM)   ·   Cari Oran = Dönen Varlıklar / Kısa Vadeli Yükümlülükler",
      en: "Net Debt / EBITDA = (Total Debt − Cash) / EBITDA (TTM)   ·   Current Ratio = Current Assets / Current Liabilities",
      fr: "Dette nette / EBITDA = (Dettes financières − Trésorerie) / EBITDA (TTM)   ·   Ratio courant = Actif circulant / Passif circulant",
    },
    example: {
      tr: "Finansal borç 30 milyar TL, nakit 10 milyar TL, son 12 ay FAVÖK 8 milyar TL ise Net Borç / FAVÖK = (30 − 10) / 8 = 2,5. Dönen varlıklar 18, kısa vadeli yükümlülükler 12 milyar TL ise cari oran = 18 / 12 = 1,5.",
      en: "With 30bn TRY of financial debt, 10bn TRY of cash and 8bn TRY of TTM EBITDA, Net Debt / EBITDA = (30 − 10) / 8 = 2.5. With 18bn TRY of current assets and 12bn TRY of current liabilities, current ratio = 18 / 12 = 1.5.",
      fr: "Avec 30 Md TRY de dettes financières, 10 Md TRY de trésorerie et 8 Md TRY d'EBITDA TTM, Dette nette / EBITDA = (30 − 10) / 8 = 2,5. Avec 18 Md TRY d'actif circulant et 12 Md TRY de passif circulant, ratio courant = 18 / 12 = 1,5.",
    },
    askTicker: {
      tr: "{t} için Net Borç / FAVÖK ve cari oran kaç?",
      en: "What are {t}'s Net Debt / EBITDA and current ratio?",
      fr: "Quels sont la Dette nette / EBITDA et le ratio courant de {t} ?",
    },
    points: {
      tr: [
        "Net Borç / FAVÖK'ün negatif olması şirketin borcundan fazla nakdi (net nakit pozisyonu) olduğunu gösterir.",
        "Sanayi şirketlerinde genellikle 3x üzeri kaldıraç yakından izlenir; ancak uzun vadeli döviz/enerji proje finansmanı olan şirketlerde sektör medyanına bakılmalıdır.",
        "Perakende gibi negatif işletme sermayesiyle (nakit satış + vadeli tedarikçi ödemesi) çalışan sektörlerde Cari Oran 1'in altında olsa bile nakit döngüsü sağlıklı olabilir.",
        "Bankalar ve finans kurumları için bu iki oran kullanılmaz.",
      ],
      en: [
        "A negative Net Debt / EBITDA indicates a net-cash balance sheet (cash exceeds financial debt).",
        "Above 3x warrants closer inspection in industrials, though project-financed utilities often carry higher structural leverage.",
        "Cash-generative retailers with negative working capital can operate comfortably with a Current Ratio below 1.",
        "Neither metric applies to banks or insurance companies.",
      ],
      fr: [
        "Un ratio Dette nette / EBITDA négatif indique une position de trésorerie nette excédentaire.",
        "Au-delà de 3x, le levier mérite attention dans l'industrie, à nuancer selon la médiane sectorielle.",
        "Dans la grande distribution, un ratio courant inférieur à 1 peut rester sain grâce au BFR négatif.",
        "Ces deux ratios ne s'appliquent pas aux banques ni aux assureurs.",
      ],
    },
    methodology: {
      tr: "Temel analiz sayfasındaki Finansal Sağlık kartı ve sektör karşılaştırması, KAP bilanço ve gelir tablosu kalemlerinden hesaplanan son dönem oranlarını gösterir.",
      en: "The Financial Health scorecard and peer comparison on stock pages report latest-period leverage and liquidity metrics derived from KAP statements.",
      fr: "La fiche de santé financière et la comparaison sectorielle présentent ces ratios calculés sur les derniers états KAP.",
    },
    source: {
      tr: "KAP bilanço ve gelir tablosu verileri",
      en: "KAP balance sheet & income statement filings",
      fr: "Bilans et comptes de résultat publiés sur KAP",
    },
    keywords: ["net borc", "net borc favok", "cari oran", "kaldirac", "borcluluk", "likidite", "net debt", "current ratio", "finansal saglik"],
    actions: [
      {
        kind: "chart",
        href: "/temel/THYAO",
        label: { tr: "Finansal sağlık kartı: THYAO", en: "Financial health scorecard: THYAO", fr: "Santé financière : THYAO" },
        description: { tr: "Net Borç/FAVÖK, cari oran ve yükümlülük/özkaynak özetini inceleyin.", en: "Inspect Net Debt/EBITDA, current ratio and liabilities-to-equity.", fr: "Consultez dette nette/EBITDA et ratio courant." },
      },
      {
        kind: "screener",
        href: "/tarama?view=fundamentals",
        label: { tr: "Temel analiz tarama görünümü", en: "Fundamental screener view", fr: "Vue fondamentale du filtre" },
        description: { tr: "Tüm BIST hisselerini değerleme ve kârlılık sütunlarıyla sıralayın.", en: "Sort all BIST listings across valuation and profitability metrics.", fr: "Triez les actions BIST selon valorisation et rentabilité." },
      },
    ],
    relatedSlugs: ["fd-favok", "banka-ve-sanayi-oranlari", "ttm-son-12-ay"],
  },
  {
    slug: "fs-orani",
    category: "valuation",
    badge: "F/S",
    title: {
      tr: "F/S Oranı (Fiyat / Satış)",
      en: "P/S Ratio (Price to Sales)",
      fr: "Ratio C/CA (Cours / Chiffre d'affaires)",
    },
    cardDesc: {
      tr: "Piyasa değerinin son 12 aylık hasılata oranı; kâr etmeyen şirketlerde de hesaplanabilen çarpan.",
      en: "Market cap divided by trailing 12-month revenue; a multiple that still works for loss-making companies.",
      fr: "Capitalisation rapportée au chiffre d'affaires sur 12 mois ; un multiple utilisable même pour une société déficitaire.",
    },
    question: {
      tr: "F/S oranı nedir ve F/K'nın kullanılamadığı durumlarda nasıl okunur?",
      en: "What is the P/S ratio and how is it read when P/E cannot be used?",
      fr: "Qu'est-ce que le ratio C/CA et comment le lire lorsque le PER est inutilisable ?",
    },
    intro: {
      tr: "F/S (Fiyat / Satış) oranı, piyasanın şirketin son 12 ayda yaptığı 1 TL'lik satış için kaç TL ödediğini gösterir. Net kâr sıfır veya negatif olduğunda F/K hesaplanamaz; hasılat ise neredeyse her zaman pozitiftir, bu yüzden F/S zarar eden veya kârı çok oynak şirketleri karşılaştırmak için kullanılır. Kârlılığı göstermediği için tek başına yeterli değildir.",
      en: "The P/S (Price-to-Sales) ratio shows how much the market pays for 1 TRY of a company's trailing 12-month revenue. P/E cannot be computed when net income is zero or negative, whereas revenue is almost always positive, so P/S is used to compare loss-making companies or those with very volatile earnings. It says nothing about profitability, so it is never enough on its own.",
      fr: "Le ratio C/CA (Cours / Chiffre d'affaires) indique combien le marché paie pour 1 TRY de chiffre d'affaires réalisé sur 12 mois. Le PER ne se calcule pas quand le résultat net est nul ou négatif, alors que le chiffre d'affaires est presque toujours positif : le C/CA sert donc à comparer des sociétés déficitaires ou aux bénéfices très volatils. Il ne dit rien de la rentabilité et ne suffit jamais seul.",
    },
    formula: {
      tr: "F/S = Piyasa Değeri / Hasılat (TTM)",
      en: "P/S = Market Cap / Revenue (TTM)",
      fr: "C/CA = Capitalisation / Chiffre d'affaires (TTM)",
    },
    example: {
      tr: "Piyasa değeri 60 milyar TL, son 12 ayın hasılatı 40 milyar TL ise F/S = 60 / 40 = 1,5.",
      en: "With a market cap of 60bn TRY and trailing 12-month revenue of 40bn TRY, P/S = 60 / 40 = 1.5.",
      fr: "Avec une capitalisation de 60 Md TRY et un chiffre d'affaires sur 12 mois de 40 Md TRY, C/CA = 60 / 40 = 1,5.",
    },
    askTicker: {
      tr: "{t} için F/S oranı kaç ve nasıl hesaplandı?",
      en: "What is {t}'s P/S ratio and how was it calculated?",
      fr: "Quel est le ratio C/CA de {t} et comment est-il calculé ?",
    },
    points: {
      tr: [
        "F/S kârlılığı ölçmez: düşük marjlı perakende şirketleri doğal olarak düşük, yüksek marjlı yazılım şirketleri yüksek F/S ile işlem görür. Bu yüzden kâr marjlarıyla birlikte okunmalıdır.",
        "Borcu hesaba katmaz; yüksek borçlu bir şirket F/S'ye göre ucuz görünebilir. Borç yapısı için FD/FAVÖK ve Net Borç / FAVÖK'e bakılır.",
        "En anlamlı kıyas aynı sektördeki şirketler arasındadır; farklı sektörlerin F/S'leri karşılaştırılamaz.",
        "Banka ve sigorta şirketlerinde hasılat tanımı farklı olduğu için F/S hesaplanmaz.",
      ],
      en: [
        "P/S does not measure profitability: low-margin retailers naturally trade on low P/S and high-margin software companies on high P/S, so read it together with profit margins.",
        "It ignores debt; a heavily indebted company can look cheap on P/S. Use EV/EBITDA and Net Debt / EBITDA for the debt picture.",
        "The comparison is most meaningful between companies in the same sector; P/S values of different sectors are not comparable.",
        "P/S is not calculated for banks and insurers, whose revenue is defined differently.",
      ],
      fr: [
        "Le C/CA ne mesure pas la rentabilité : la distribution à faible marge se traite à un C/CA bas, le logiciel à forte marge à un C/CA élevé. Lisez-le avec les marges.",
        "Il ignore la dette ; une société très endettée peut paraître bon marché. Pour la dette, voyez VE/EBITDA et Dette nette / EBITDA.",
        "La comparaison n'a de sens qu'entre sociétés d'un même secteur.",
        "Le C/CA n'est pas calculé pour les banques et les assureurs, dont le chiffre d'affaires se définit autrement.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi F/S'yi piyasa değerini son 12 ay (TTM) hasılata bölerek hesaplar ve temel analiz sayfasındaki şirket profili kartında gösterir. Banka ve sigorta şirketlerinde hesaplanmaz.",
      en: "Hisse Analizi computes P/S as market cap divided by trailing 12-month (TTM) revenue and shows it in the company profile card on the fundamentals page. It is not calculated for banks and insurers.",
      fr: "Hisse Analizi calcule le C/CA en divisant la capitalisation par le chiffre d'affaires sur 12 mois (TTM) et l'affiche dans le profil de la société. Il n'est pas calculé pour les banques et les assureurs.",
    },
    source: {
      tr: "KAP finansal tabloları ve gecikmeli BIST fiyat verisi",
      en: "KAP financial statements & delayed BIST prices",
      fr: "États financiers KAP et cours BIST différés",
    },
    keywords: ["f/s", "fs", "p/s", "ps", "fiyat satis", "fiyat/satis", "price to sales", "hasilat carpani", "satis carpani"],
    actions: [
      {
        kind: "chart",
        href: "/temel/THYAO",
        label: { tr: "Şirket profili: THYAO", en: "Company profile: THYAO", fr: "Profil de la société : THYAO" },
        description: { tr: "Değerleme oranları arasında F/S'yi F/K ve FD/FAVÖK ile yan yana görün.", en: "See P/S next to P/E and EV/EBITDA among the valuation ratios.", fr: "Consultez le C/CA à côté du PER et du VE/EBITDA." },
      },
      {
        kind: "screener",
        href: "/tarama?view=fundamentals",
        label: { tr: "Temel analiz tarama görünümü", en: "Fundamental screener view", fr: "Vue fondamentale du filtre" },
        description: { tr: "BIST hisselerini değerleme ve kârlılık sütunlarıyla sıralayın.", en: "Sort BIST stocks by valuation and profitability columns.", fr: "Triez les actions BIST par valorisation et rentabilité." },
      },
    ],
    relatedSlugs: ["fk-orani", "fd-favok", "kar-marjlari"],
  },
  {
    slug: "kar-marjlari",
    category: "profitability",
    badge: "MARJ",
    title: {
      tr: "Kâr Marjları (Brüt, Faaliyet, FAVÖK, Net)",
      en: "Profit Margins (Gross, Operating, EBITDA, Net)",
      fr: "Marges (brute, opérationnelle, EBITDA, nette)",
    },
    cardDesc: {
      tr: "Her 100 TL'lik satıştan geriye ne kadar kâr kaldığını dört ayrı basamakta gösteren oranlar.",
      en: "Four ratios showing how much profit is left from every 100 TRY of sales, step by step.",
      fr: "Quatre ratios indiquant ce qu'il reste de bénéfice sur 100 TRY de ventes, étape par étape.",
    },
    question: {
      tr: "Brüt, faaliyet, FAVÖK ve net kâr marjı nedir, aralarındaki fark ne anlatır?",
      en: "What are gross, operating, EBITDA and net margins, and what does the gap between them tell you?",
      fr: "Que sont les marges brute, opérationnelle, EBITDA et nette, et que révèle l'écart entre elles ?",
    },
    intro: {
      tr: "Kâr marjı, bir kâr kaleminin hasılata oranıdır. Brüt marj üretim ve satış maliyetinden sonra, faaliyet marjı pazarlama ve yönetim giderlerinden sonra, net marj ise finansman giderleri ve vergiden sonra kalan payı gösterir. FAVÖK marjı amortisman öncesi operasyonel kârlılığı ölçer. Basamaklar arasındaki fark, kârın nerede eridiğini ortaya koyar.",
      en: "A profit margin is a profit line divided by revenue. Gross margin is what remains after the cost of goods sold, operating margin after selling and administrative expenses, and net margin after financing costs and tax. EBITDA margin measures operating profitability before depreciation. The gaps between the steps show where profit is lost.",
      fr: "Une marge est un niveau de résultat rapporté au chiffre d'affaires. La marge brute reste après le coût des ventes, la marge opérationnelle après les frais commerciaux et administratifs, la marge nette après les charges financières et l'impôt. La marge d'EBITDA mesure la rentabilité opérationnelle avant amortissements. L'écart entre les niveaux montre où le bénéfice se perd.",
    },
    formula: {
      tr: "Marj (%) = Kâr Kalemi (TTM) / Hasılat (TTM) × 100",
      en: "Margin (%) = Profit Line (TTM) / Revenue (TTM) × 100",
      fr: "Marge (%) = Niveau de résultat (TTM) / Chiffre d'affaires (TTM) × 100",
    },
    example: {
      tr: "Son 12 ayda hasılat 200, brüt kâr 60, esas faaliyet kârı 30, net kâr 20 milyar TL ise brüt marj %30, faaliyet marjı %15, net marj %10'dur.",
      en: "With trailing 12-month revenue of 200bn TRY, gross profit of 60bn, operating profit of 30bn and net income of 20bn, gross margin is 30%, operating margin 15% and net margin 10%.",
      fr: "Avec un chiffre d'affaires sur 12 mois de 200 Md TRY, un bénéfice brut de 60, un résultat opérationnel de 30 et un résultat net de 20, la marge brute est de 30 %, la marge opérationnelle de 15 % et la marge nette de 10 %.",
    },
    askTicker: {
      tr: "{t} için brüt, faaliyet ve net kâr marjı kaç?",
      en: "What are {t}'s gross, operating and net margins?",
      fr: "Quelles sont les marges brute, opérationnelle et nette de {t} ?",
    },
    points: {
      tr: [
        "Marjlar sektöre göre çok değişir: perakendede net marj birkaç puanken yazılım veya holdinglerde çok daha yüksek olabilir. Kıyas aynı sektör içinde yapılmalıdır.",
        "Net marj faaliyet marjından yüksekse aradaki fark çoğunlukla faaliyet dışı gelirlerden (kur farkı, yatırım geliri, TMS 29 parasal kazancı) gelir; sürekliliği ayrıca sorgulanmalıdır.",
        "FAVÖK marjı amortismanı dışarıda bıraktığı için yatırım yükü ağır sektörlerde faaliyet marjından belirgin biçimde yüksektir.",
        "Banka ve sigorta şirketlerinde hasılat tanımı farklı olduğu için marjlar hesaplanmaz.",
      ],
      en: [
        "Margins differ widely by sector: net margin is a few points in retail and far higher in software or holding companies. Compare within the same sector.",
        "When net margin is above operating margin, the difference mostly comes from non-operating income (FX gains, investment income, IAS 29 monetary gains); question how lasting it is.",
        "EBITDA margin excludes depreciation, so it sits well above operating margin in capital-intensive sectors.",
        "Margins are not calculated for banks and insurers, whose revenue is defined differently.",
      ],
      fr: [
        "Les marges varient fortement selon le secteur : quelques points dans la distribution, bien plus dans le logiciel ou les holdings. Comparez au sein d'un même secteur.",
        "Si la marge nette dépasse la marge opérationnelle, l'écart vient surtout de produits hors exploitation (change, placements, gains monétaires IAS 29) ; vérifiez leur pérennité.",
        "La marge d'EBITDA exclut les amortissements : elle dépasse nettement la marge opérationnelle dans les secteurs capitalistiques.",
        "Les marges ne sont pas calculées pour les banques et les assureurs.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi brüt kârı, esas faaliyet kârını, FAVÖK'ü ve net dönem kârını son 12 ay (TTM) hasılatına böler. Taramadaki 'Yüksek net marj' filtresi net kâr marjı %20 ve üzerindeki hisseleri listeler; sektör medyanına negatif net marjlar da dahil edilir.",
      en: "Hisse Analizi divides gross profit, operating profit, EBITDA and net income by trailing 12-month (TTM) revenue. The 'High net margin' screen lists stocks with a net margin of 20% or more; sector medians include negative net margins.",
      fr: "Hisse Analizi divise le bénéfice brut, le résultat opérationnel, l'EBITDA et le résultat net par le chiffre d'affaires sur 12 mois (TTM). Le filtre « Marge nette élevée » retient les marges nettes d'au moins 20 % ; les médianes sectorielles incluent les marges négatives.",
    },
    source: {
      tr: "KAP gelir tablosu ve nakit akış tablosu",
      en: "KAP income statement & cash flow statement",
      fr: "Compte de résultat et tableau de flux KAP",
    },
    keywords: ["marj", "kar marji", "brut kar marji", "brut marj", "faaliyet marji", "favok marji", "net kar marji", "net marj", "margin", "gross margin", "net margin"],
    actions: [
      {
        kind: "screener",
        href: "/tarama?screen=high_net_margin&view=fundamentals&sort=net_margin&dir=desc",
        label: { tr: "Yüksek net marj taraması (≥ %20)", en: "High net margin screen (≥ 20%)", fr: "Filtre marge nette élevée (≥ 20 %)" },
        description: { tr: "Son 12 ay net kâr marjı %20 ve üzerindeki BIST hisseleri.", en: "BIST stocks with a trailing 12-month net margin of 20% or more.", fr: "Actions BIST dont la marge nette sur 12 mois atteint 20 %." },
      },
      {
        kind: "chart",
        href: "/temel/THYAO",
        label: { tr: "Kârlılık oranları: THYAO", en: "Profitability ratios: THYAO", fr: "Ratios de rentabilité : THYAO" },
        description: { tr: "Brüt, faaliyet, FAVÖK ve net marjı oran kartında yan yana görün.", en: "See gross, operating, EBITDA and net margins side by side in the ratios card.", fr: "Consultez les quatre marges côte à côte dans la fiche des ratios." },
      },
    ],
    relatedSlugs: ["roe-ozkaynak-karliligi", "ttm-son-12-ay", "banka-ve-sanayi-oranlari", "fs-orani"],
  },
  {
    slug: "borc-ozkaynak",
    category: "profitability",
    badge: "YÜKÜMLÜLÜK / ÖZKAYNAK",
    title: {
      tr: "Yükümlülük / Özkaynak Oranı",
      en: "Liabilities-to-Equity Ratio",
      fr: "Ratio Passifs / Capitaux propres",
    },
    cardDesc: {
      tr: "Şirketin toplam yükümlülüklerinin özkaynaklarına oranı; kaldıracın en yalın ölçüsü.",
      en: "Total liabilities relative to shareholders' equity — the plainest measure of leverage.",
      fr: "Total des passifs rapporté aux capitaux propres : la mesure la plus simple du levier.",
    },
    question: {
      tr: "Yükümlülük / Özkaynak oranı nedir ve Net Borç / FAVÖK'ten farkı nedir?",
      en: "What is the liabilities-to-equity ratio and how does it differ from Net Debt / EBITDA?",
      fr: "Qu'est-ce que le ratio Passifs / Capitaux propres et en quoi diffère-t-il de Dette nette / EBITDA ?",
    },
    intro: {
      tr: "Yükümlülük / Özkaynak oranı, şirketin varlıklarını ne kadar başkalarının parasıyla, ne kadar ortakların sermayesiyle finanse ettiğini gösterir. Oran 1 ise her 1 TL özkaynağa karşılık 1 TL yükümlülük vardır. Net Borç / FAVÖK borcun kârla ödenebilirliğini ölçerken, bu oran bilançonun yapısını ölçer; ikisi birlikte okunur.",
      en: "The liabilities-to-equity ratio shows how much of a company's assets are funded with other people's money and how much with shareholders' capital. A ratio of 1 means 1 TRY of liabilities for every 1 TRY of equity. Net Debt / EBITDA measures whether debt can be repaid from earnings; this ratio measures the structure of the balance sheet. Read them together.",
      fr: "Le ratio Passifs / Capitaux propres indique quelle part des actifs est financée par des tiers et quelle part par les actionnaires. Un ratio de 1 signifie 1 TRY de passifs pour 1 TRY de capitaux propres. Dette nette / EBITDA mesure la capacité de remboursement par les bénéfices ; ce ratio mesure la structure du bilan. Ils se lisent ensemble.",
    },
    formula: {
      tr: "Yükümlülük / Özkaynak = Toplam Yükümlülükler / Toplam Özkaynaklar",
      en: "Liabilities / Equity = Total Liabilities / Total Equity",
      fr: "Passifs / Capitaux propres = Total des passifs / Total des capitaux propres",
    },
    example: {
      tr: "Toplam yükümlülükleri 60 milyar TL, özkaynakları 40 milyar TL olan şirkette Yükümlülük / Özkaynak = 60 / 40 = 1,5'tir.",
      en: "A company with 60bn TRY of total liabilities and 40bn TRY of equity has Liabilities / Equity = 60 / 40 = 1.5.",
      fr: "Une société ayant 60 Md TRY de passifs et 40 Md TRY de capitaux propres a un ratio de 60 / 40 = 1,5.",
    },
    askTicker: {
      tr: "{t} için yükümlülük / özkaynak oranı kaç ve nasıl hesaplandı?",
      en: "What is {t}'s liabilities-to-equity ratio and how was it calculated?",
      fr: "Quel est le ratio Passifs / Capitaux propres de {t} et comment est-il calculé ?",
    },
    points: {
      tr: [
        "Pay yalnızca banka kredilerini değil tüm yükümlülükleri içerir: ticari borçlar, alınan avanslar ve karşılıklar da dahildir. Faizli borcu görmek için Net Borç / FAVÖK'e bakılır.",
        "Yüksek kaldıraç özkaynak kârlılığını (ROE) yükseltir ama zor dönemde riski de büyütür; yüksek ROE'nin kaynağı bu oranla kontrol edilir.",
        "Özkaynak negatifse oran hesaplanmaz.",
        "Bankalarda mevduat işin hammaddesi olduğu için bu oran gösterilmez.",
      ],
      en: [
        "The numerator covers all liabilities, not just bank loans: trade payables, advances received and provisions are included. Use Net Debt / EBITDA to see interest-bearing debt.",
        "High leverage lifts return on equity (ROE) but also raises risk in hard times; check this ratio to see where a high ROE comes from.",
        "The ratio is not calculated when equity is negative.",
        "It is not shown for banks, where deposits are the raw material of the business.",
      ],
      fr: [
        "Le numérateur comprend tous les passifs, pas seulement les emprunts : dettes fournisseurs, avances reçues et provisions incluses. Pour la dette portant intérêt, voyez Dette nette / EBITDA.",
        "Un levier élevé gonfle le ROE mais accroît le risque ; ce ratio montre d'où vient un ROE élevé.",
        "Le ratio n'est pas calculé lorsque les capitaux propres sont négatifs.",
        "Il n'est pas affiché pour les banques, dont les dépôts sont la matière première.",
      ],
    },
    methodology: {
      tr: "Son bilançodaki toplam yükümlülükler toplam özkaynaklara bölünür. Şirket analiz karnesinin finansal sağlık bölümünde oran 0,5 ve altı için 5, 1 ve altı için 4, 2 ve altı için 3, 3 ve altı için 2, üzeri için 1 puan verilir.",
      en: "Total liabilities on the latest balance sheet are divided by total equity. In the financial-health part of the stock scorecard the ratio scores 5 at 0.5 or below, 4 up to 1, 3 up to 2, 2 up to 3 and 1 above that.",
      fr: "Le total des passifs du dernier bilan est divisé par le total des capitaux propres. Dans le volet santé financière du bulletin, le ratio vaut 5 points jusqu'à 0,5, 4 jusqu'à 1, 3 jusqu'à 2, 2 jusqu'à 3 et 1 au-delà.",
    },
    source: {
      tr: "KAP son dönem bilançosu",
      en: "Latest KAP balance sheet",
      fr: "Dernier bilan KAP",
    },
    keywords: ["borc ozkaynak", "borc/ozkaynak", "yukumluluk ozkaynak", "yukumluluk/ozkaynak", "liabilities to equity", "debt to equity", "d/e", "kaldirac", "finansal kaldirac", "toplam yukumlulukler", "leverage"],
    actions: [
      {
        kind: "chart",
        href: "/temel/THYAO",
        label: { tr: "Finansal sağlık oranları: THYAO", en: "Financial health ratios: THYAO", fr: "Ratios de santé financière : THYAO" },
        description: { tr: "Yükümlülük / Özkaynak, cari oran ve Net Borç / FAVÖK'ü birlikte inceleyin.", en: "Review liabilities-to-equity, current ratio and Net Debt / EBITDA together.", fr: "Consultez ensemble Passifs / Capitaux propres, ratio courant et Dette nette / EBITDA." },
      },
      {
        kind: "chart",
        href: "/hisse/THYAO",
        label: { tr: "Şirket analiz karnesi: THYAO", en: "Stock scorecard: THYAO", fr: "Bulletin de l'action : THYAO" },
        description: { tr: "Oranın finansal sağlık puanına etkisini karnede görün.", en: "See how the ratio feeds the financial-health score.", fr: "Voyez l'effet du ratio sur la note de santé financière." },
      },
    ],
    relatedSlugs: ["net-borc-favok", "roe-ozkaynak-karliligi", "analiz-karnesi"],
  },
  {
    slug: "buyume-oranlari",
    category: "profitability",
    badge: "BÜYÜME",
    title: {
      tr: "Hasılat ve Net Kâr Büyümesi (Yıllık)",
      en: "Revenue & Net Income Growth (Year over Year)",
      fr: "Croissance du chiffre d'affaires et du résultat net (sur un an)",
    },
    cardDesc: {
      tr: "Son 12 ayın hasılat ve net kârının bir yıl önceki aynı döneme göre yüzde değişimi.",
      en: "Percentage change in trailing 12-month revenue and net income versus the same period a year earlier.",
      fr: "Variation en pourcentage du chiffre d'affaires et du résultat net sur 12 mois par rapport à l'année précédente.",
    },
    question: {
      tr: "Hasılat ve net kâr büyümesi nasıl hesaplanır ve enflasyon ortamında nasıl okunur?",
      en: "How is revenue and net income growth calculated, and how should it be read under inflation?",
      fr: "Comment calcule-t-on la croissance du chiffre d'affaires et du résultat net, et comment la lire en période d'inflation ?",
    },
    intro: {
      tr: "Büyüme oranı, şirketin son 12 aydaki hasılatını veya net kârını bir yıl önceki 12 aylık dönemle karşılaştırır. Yüksek enflasyonda fiyat artışları tek başına hasılatı büyütür; bu yüzden nominal büyüme enflasyonla kıyaslanmadan gerçek büyüme sayılmaz.",
      en: "The growth rate compares a company's trailing 12-month revenue or net income with the 12 months ending a year earlier. Under high inflation, price increases alone lift revenue, so nominal growth is not real growth until it is compared with inflation.",
      fr: "Le taux de croissance compare le chiffre d'affaires ou le résultat net sur 12 mois à celui des 12 mois clos un an plus tôt. Avec une forte inflation, la seule hausse des prix gonfle le chiffre d'affaires : une croissance nominale n'est réelle qu'une fois comparée à l'inflation.",
    },
    formula: {
      tr: "Büyüme (%) = (Bu Dönem TTM / Bir Yıl Önceki TTM − 1) × 100",
      en: "Growth (%) = (Current TTM / TTM One Year Earlier − 1) × 100",
      fr: "Croissance (%) = (TTM actuel / TTM un an plus tôt − 1) × 100",
    },
    example: {
      tr: "Son 12 ay hasılatı 150 milyar TL, bir yıl önceki 12 ayda 100 milyar TL ise büyüme %50'dir. Aynı dönemde enflasyon %40 ise reel büyüme (1,50 / 1,40) − 1 ≈ %7,1'dir.",
      en: "If trailing 12-month revenue is 150bn TRY against 100bn TRY a year earlier, growth is 50%. With 40% inflation over the same period, real growth is (1.50 / 1.40) − 1 ≈ 7.1%.",
      fr: "Si le chiffre d'affaires sur 12 mois est de 150 Md TRY contre 100 Md TRY un an plus tôt, la croissance est de 50 %. Avec 40 % d'inflation sur la période, la croissance réelle est de (1,50 / 1,40) − 1 ≈ 7,1 %.",
    },
    askTicker: {
      tr: "{t} için yıllık hasılat ve net kâr büyümesi yüzde kaç?",
      en: "What are {t}'s year-over-year revenue and net income growth rates?",
      fr: "Quelle est la croissance annuelle du chiffre d'affaires et du résultat net de {t} ?",
    },
    points: {
      tr: [
        "Oranlar nominal TL ile hesaplanır, enflasyondan arındırılmaz; gerçek büyümeyi görmek için aynı dönemin enflasyonuyla karşılaştırın.",
        "Önceki dönemin değeri sıfır veya negatifse (zarardan kâra geçiş) büyüme hesaplanmaz; yüzde anlamını yitirir.",
        "Net kâr büyümesi tek seferlik gelirlerle (varlık satışı, değerleme kazancı) sıçrayabilir; hasılat büyümesi ve marjlarla birlikte okunmalıdır.",
        "Hasılat büyürken marj daralıyorsa büyüme kâra dönüşmüyor demektir.",
      ],
      en: [
        "The rates use nominal TRY and are not inflation-adjusted; compare them with inflation over the same period to see real growth.",
        "Growth is not calculated when the prior-period value is zero or negative (a swing from loss to profit): the percentage loses its meaning.",
        "Net income growth can jump on one-off items (asset sales, revaluation gains); read it with revenue growth and margins.",
        "If revenue grows while margins shrink, growth is not turning into profit.",
      ],
      fr: [
        "Les taux sont en TRY nominales, sans correction de l'inflation ; comparez-les à l'inflation de la période.",
        "La croissance n'est pas calculée si la valeur précédente est nulle ou négative (passage d'une perte à un bénéfice).",
        "La croissance du résultat net peut bondir sur des éléments exceptionnels ; lisez-la avec celle du chiffre d'affaires et les marges.",
        "Si le chiffre d'affaires croît alors que les marges se réduisent, la croissance ne se transforme pas en bénéfice.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi büyümeyi son 12 ay (TTM) toplamını bir yıl önceki aynı TTM toplamıyla karşılaştırarak hesaplar. Şirket analiz karnesi reel büyümeyi puanlar: (1 + büyüme) / (1 + yıllık TÜFE) − 1 sonucu %20 ve üzeri 5, %10 ve üzeri 4, %0 ve üzeri 3, −%10 ve üzeri 2, daha düşüğü 1 puan alır. Döneme ait TÜFE verisi yoksa büyüme puanlanmaz.",
      en: "Hisse Analizi computes growth by comparing the trailing 12-month (TTM) total with the same TTM total a year earlier. The stock scorecard scores real growth, (1 + growth) / (1 + annual CPI) − 1: 20% or more scores 5, 10% or more 4, 0% or more 3, −10% or more 2 and anything lower 1. Without CPI for the period, growth is not scored.",
      fr: "Hisse Analizi compare le total sur 12 mois (TTM) au même total un an plus tôt. Le bulletin note la croissance réelle, (1 + croissance) / (1 + IPC annuel) − 1 : 20 % ou plus vaut 5 points, 10 % ou plus 4, 0 % ou plus 3, −10 % ou plus 2 et en dessous 1. Sans IPC pour la période, la croissance n'est pas notée.",
    },
    source: {
      tr: "KAP gelir tablosu (yıllık ve ara dönem)",
      en: "KAP income statements (annual and interim)",
      fr: "Comptes de résultat KAP (annuels et intermédiaires)",
    },
    keywords: ["buyume", "hasilat buyumesi", "satis buyumesi", "kar buyumesi", "net kar buyumesi", "growth", "yoy", "yillik buyume", "revenue growth"],
    actions: [
      {
        kind: "chart",
        href: "/temel/THYAO",
        label: { tr: "Büyüme oranları: THYAO", en: "Growth ratios: THYAO", fr: "Ratios de croissance : THYAO" },
        description: { tr: "Yıllık hasılat ve net kâr büyümesini oran kartında görün.", en: "See year-over-year revenue and net income growth in the ratios card.", fr: "Consultez la croissance annuelle dans la fiche des ratios." },
      },
      {
        kind: "macro",
        href: "/makro",
        label: { tr: "Enflasyon verisi (/makro)", en: "Inflation data (/makro)", fr: "Données d'inflation (/makro)" },
        description: { tr: "Nominal büyümeyi aynı dönemin TÜFE'siyle karşılaştırın.", en: "Compare nominal growth with CPI over the same period.", fr: "Comparez la croissance nominale à l'IPC de la période." },
      },
    ],
    relatedSlugs: ["ttm-son-12-ay", "reel-getiri", "kar-marjlari", "analiz-karnesi"],
  },
  {
    slug: "analiz-karnesi",
    category: "profitability",
    badge: "KARNE",
    title: {
      tr: "Şirket Analiz Karnesi (1–5 Puan)",
      en: "Stock Scorecard (1–5 Score)",
      fr: "Bulletin de l'action (note de 1 à 5)",
    },
    cardDesc: {
      tr: "Kârlılık, büyüme, finansal sağlık ve değerlemeyi sabit eşiklerle 1–5 arasında puanlayan özet.",
      en: "A summary that scores profitability, growth, financial health and valuation from 1 to 5 using fixed thresholds.",
      fr: "Une synthèse qui note de 1 à 5 la rentabilité, la croissance, la santé financière et la valorisation selon des seuils fixes.",
    },
    question: {
      tr: "Şirket analiz karnesi nedir ve puanlar nasıl hesaplanır?",
      en: "What is the stock scorecard and how are its scores calculated?",
      fr: "Qu'est-ce que le bulletin de l'action et comment ses notes sont-elles calculées ?",
    },
    intro: {
      tr: "Şirket analiz karnesi, hisse sayfasındaki oranları dört başlıkta toplayıp her birine 1 ile 5 arasında puan verir: kârlılık, büyüme, finansal sağlık ve değerleme. Amacı tek bakışta genel bir resim vermektir. Puanlar sabit eşiklere dayanan mekanik bir özettir; sektör farklarını yansıtmaz ve yatırım tavsiyesi değildir.",
      en: "The stock scorecard groups the ratios on the stock page under four headings and scores each from 1 to 5: profitability, growth, financial health and valuation. Its purpose is a picture at a glance. The scores are a mechanical summary based on fixed thresholds; they do not reflect sector differences and are not investment advice.",
      fr: "Le bulletin regroupe les ratios de la fiche en quatre rubriques notées de 1 à 5 : rentabilité, croissance, santé financière et valorisation. Il donne une vue d'ensemble. Les notes sont une synthèse mécanique fondée sur des seuils fixes ; elles ignorent les différences sectorielles et ne constituent pas un conseil.",
    },
    formula: {
      tr: "Kategori puanı = göstergelerin ortalaması   ·   Genel puan = puanlanabilen kategorilerin ortalaması",
      en: "Category score = average of its indicators   ·   Overall score = average of the categories that could be scored",
      fr: "Note de rubrique = moyenne de ses indicateurs   ·   Note globale = moyenne des rubriques notées",
    },
    example: {
      tr: "Kârlılık 4, büyüme 3, finansal sağlık 5 ve değerleme 2 puan almışsa genel puan (4 + 3 + 5 + 2) / 4 = 3,5'tir.",
      en: "With scores of 4 for profitability, 3 for growth, 5 for financial health and 2 for valuation, the overall score is (4 + 3 + 5 + 2) / 4 = 3.5.",
      fr: "Avec 4 en rentabilité, 3 en croissance, 5 en santé financière et 2 en valorisation, la note globale est (4 + 3 + 5 + 2) / 4 = 3,5.",
    },
    askTicker: {
      tr: "{t} analiz karnesinde hangi kategoriden kaç puan alıyor?",
      en: "What does {t} score in each category of the stock scorecard?",
      fr: "Quelle note {t} obtient-il dans chaque rubrique du bulletin ?",
    },
    points: {
      tr: [
        "Kârlılık ROE ve net kâr marjına, büyüme hasılat ve net kârın enflasyon düşülmüş büyümesine, finansal sağlık cari oran, Yükümlülük / Özkaynak ve Net Borç / FAVÖK'e, değerleme F/K ve PD/DD'ye bakar. Teknik sinyaller karneye girmez.",
        "Verisi olmayan gösterge veya kategori ortalamaya girmez; bu yüzden bazı şirketlerde karne daha az başlıkla hesaplanır. Üçten az başlık puanlanabiliyorsa genel puan verilmez.",
        "Eşikler tüm şirketler için aynıdır: F/K 8 olan bir banka ile bir teknoloji şirketi aynı değerleme puanını alır. Emsal kıyası için sektör medyanına bakın.",
        "Düşük değerleme puanı 'pahalı', yüksek puan 'ucuz' hükmü değildir; yalnızca çarpanın eşiklere göre yerini gösterir.",
      ],
      en: [
        "Profitability looks at ROE and net margin; growth at revenue and net income growth after inflation; financial health at current ratio, liabilities-to-equity and Net Debt / EBITDA; valuation at P/E and P/B. Technical signals are not part of the scorecard.",
        "An indicator or category without data is left out of the average, so some companies are scored on fewer headings. With fewer than three scored headings there is no overall score.",
        "The thresholds are the same for every company: a bank and a technology company with a P/E of 8 get the same valuation score. Use sector medians for peer comparison.",
        "A low valuation score is not a verdict of 'expensive', nor a high one of 'cheap'; it only shows where the multiple sits against the thresholds.",
      ],
      fr: [
        "La rentabilité repose sur le ROE et la marge nette ; la croissance sur celle du chiffre d'affaires et du résultat net après inflation ; la santé financière sur le ratio courant, Passifs / Capitaux propres et Dette nette / EBITDA ; la valorisation sur le PER et le C/VC. Les signaux techniques n'entrent pas dans le bulletin.",
        "Un indicateur ou une rubrique sans donnée est exclu de la moyenne ; certaines sociétés sont donc notées sur moins de rubriques. Avec moins de trois rubriques notées, il n'y a pas de note globale.",
        "Les seuils sont identiques pour toutes les sociétés : une banque et une société technologique au PER de 8 reçoivent la même note. Pour comparer des pairs, utilisez la médiane sectorielle.",
        "Une note de valorisation basse n'est pas un verdict de cherté ; elle situe seulement le multiple par rapport aux seuils.",
      ],
    },
    methodology: {
      tr: "Her gösterge eşiklere göre 1–5 puan alır. Örnekler: ROE %30 ve üzeri 5, %20 ve üzeri 4, %10 ve üzeri 3, %0 ve üzeri 2; F/K 8 ve altı 5, 12 ve altı 4, 18 ve altı 3, 25 ve altı 2 (zarar eden şirkette 1). Büyümede dönem sonu ayının yıllık TÜFE'siyle hesaplanan reel oran, yani (1 + büyüme) / (1 + TÜFE) − 1 puanlanır: %20 ve üzeri 5, %10 ve üzeri 4, %0 ve üzeri 3, −%10 ve üzeri 2, daha düşüğü 1. Eşikler basit ve sabit kurallardır.",
      en: "Each indicator is scored 1–5 against thresholds. Examples: ROE of 30% or more scores 5, 20% or more 4, 10% or more 3, 0% or more 2; P/E of 8 or less scores 5, up to 12 scores 4, up to 18 scores 3, up to 25 scores 2 (1 for a loss-making company). Growth is scored in real terms, (1 + growth) / (1 + CPI) − 1, using annual CPI for the period's last month: 20% or more scores 5, 10% or more 4, 0% or more 3, −10% or more 2 and anything lower 1. The thresholds are simple, fixed rules.",
      fr: "Chaque indicateur est noté de 1 à 5 selon des seuils. Exemples : ROE d'au moins 30 % = 5, 20 % = 4, 10 % = 3, 0 % = 2 ; PER jusqu'à 8 = 5, jusqu'à 12 = 4, jusqu'à 18 = 3, jusqu'à 25 = 2 (1 pour une société déficitaire). La croissance est notée en termes réels, (1 + croissance) / (1 + IPC) − 1, avec l'IPC annuel du dernier mois de la période : 20 % ou plus = 5, 10 % ou plus = 4, 0 % ou plus = 3, −10 % ou plus = 2, en dessous = 1. Ces seuils sont des règles simples et fixes.",
    },
    source: {
      tr: "KAP finansal tabloları, gecikmeli BIST fiyatları ve TÜİK enflasyon verisi (TÜFE)",
      en: "KAP financial statements, delayed BIST prices & TurkStat inflation data (CPI)",
      fr: "États financiers KAP, cours BIST différés et données d'inflation TurkStat (IPC)",
    },
    keywords: ["karne", "analiz karnesi", "sirket karnesi", "skor", "puan", "genel puan", "scorecard", "finansal saglik puani"],
    actions: [
      {
        kind: "chart",
        href: "/hisse/THYAO",
        label: { tr: "Şirket analiz karnesi: THYAO", en: "Stock scorecard: THYAO", fr: "Bulletin de l'action : THYAO" },
        description: { tr: "Dört kategorinin puanını ve altındaki göstergeleri hisse sayfasında görün.", en: "See the four category scores and their indicators on the stock page.", fr: "Consultez les quatre notes et leurs indicateurs sur la fiche de l'action." },
      },
      {
        kind: "sector",
        href: "/sektor",
        label: { tr: "KAP sektör medyanları", en: "KAP sector medians", fr: "Médianes sectorielles KAP" },
        description: { tr: "Karnenin yansıtmadığı sektör farklarını emsal medyanlarıyla görün.", en: "See the sector differences the scorecard does not reflect.", fr: "Voyez les différences sectorielles que le bulletin ne reflète pas." },
      },
    ],
    relatedSlugs: ["roe-ozkaynak-karliligi", "buyume-oranlari", "borc-ozkaynak", "fk-orani"],
  },
  {
    slug: "teknik-ozet",
    category: "technical",
    badge: "TEKNİK ÖZET",
    title: {
      tr: "Günlük Teknik Özet (Al / Sat / Nötr)",
      en: "Daily Technical Summary (Buy / Sell / Neutral)",
      fr: "Synthèse technique journalière (Achat / Vente / Neutre)",
    },
    cardDesc: {
      tr: "11 osilatör ve 15 hareketli ortalamanın oylarını tek etikette toplayan mekanik gösterge özeti.",
      en: "A mechanical summary that rolls the votes of 11 oscillators and 15 moving averages into one label.",
      fr: "Une synthèse mécanique qui réunit les votes de 11 oscillateurs et de 15 moyennes mobiles en une seule étiquette.",
    },
    question: {
      tr: "Günlük teknik özet nedir ve hangi göstergelere dayanır?",
      en: "What is the daily technical summary and which indicators is it based on?",
      fr: "Qu'est-ce que la synthèse technique journalière et sur quels indicateurs repose-t-elle ?",
    },
    intro: {
      tr: "Günlük teknik özet, çok sayıda teknik göstergenin ayrı ayrı verdiği al, sat veya nötr oylarını sayarak hisse için 'Güçlü al' ile 'Güçlü sat' arasında tek bir etiket üretir. Göstergelerin o günkü durumunu hızlıca görmeye yarar. Bir öneri değildir; göstergelerin mekanik özetidir.",
      en: "The daily technical summary counts the separate buy, sell or neutral votes of many technical indicators and produces one label for the stock, from 'Strong buy' to 'Strong sell'. It is a quick view of where the indicators stand that day. It is not a recommendation — it is a mechanical summary of the indicators.",
      fr: "La synthèse technique journalière compte les votes achat, vente ou neutre de nombreux indicateurs et produit une étiquette unique, d'« Achat fort » à « Vente forte ». Elle donne l'état des indicateurs du jour. Ce n'est pas une recommandation, mais une synthèse mécanique.",
    },
    formula: {
      tr: "Özet = 11 osilatör + 15 hareketli ortalamanın al / sat / nötr oyları",
      en: "Summary = buy / sell / neutral votes of 11 oscillators + 15 moving averages",
      fr: "Synthèse = votes achat / vente / neutre de 11 oscillateurs + 15 moyennes mobiles",
    },
    askTicker: {
      tr: "{t} için günlük teknik özet ne gösteriyor ve hangi göstergelere dayanıyor?",
      en: "What does {t}'s daily technical summary show, and which indicators is it based on?",
      fr: "Que montre la synthèse technique journalière de {t} et sur quels indicateurs repose-t-elle ?",
    },
    points: {
      tr: [
        "Oyların 15'i hareketli ortalamalardan geldiği için özet ağırlıklı olarak trendi izler; yatay piyasada sık sık yön değiştirebilir.",
        "Günlük zaman dilimine göre hesaplanır; haftalık görünüm farklı olabilir.",
        "Osilatörler (RSI, MACD gibi) ile hareketli ortalamalar ters yönde oy verebilir; toplam etiket bu ayrışmayı gizler, ayrıntı teknik analiz ekranındadır.",
        "Etiket geçmiş fiyat verisinden üretilir; şirketin bilançosunu, KAP bildirimlerini veya haberleri içermez.",
      ],
      en: [
        "Fifteen of the votes come from moving averages, so the summary mostly follows the trend and can flip often in a sideways market.",
        "It is calculated on the daily timeframe; the weekly picture can differ.",
        "Oscillators (such as RSI and MACD) and moving averages can vote in opposite directions; the single label hides that split — the detail is on the technical analysis page.",
        "The label is built from past price data; it does not include the company's financials, KAP disclosures or news.",
      ],
      fr: [
        "Quinze des votes viennent des moyennes mobiles : la synthèse suit surtout la tendance et peut s'inverser souvent en marché latéral.",
        "Elle est calculée en données journalières ; la lecture hebdomadaire peut différer.",
        "Oscillateurs (RSI, MACD) et moyennes mobiles peuvent voter en sens opposé ; l'étiquette unique masque cet écart, visible sur la page d'analyse technique.",
        "L'étiquette provient des cours passés ; elle n'intègre ni les comptes, ni les publications KAP, ni l'actualité.",
      ],
    },
    methodology: {
      tr: "Hisse Analizi TradingView'in günlük teknik derecelendirmesini kullanır: 11 osilatör (RSI, Stokastik, CCI, ADX, MACD ve diğerleri) ile 15 hareketli ortalama (EMA ve SMA 10–200, Ichimoku, VWMA, HullMA) al, sat veya nötr oyu verir; toplam puana göre Güçlü al, Al, Nötr, Sat veya Güçlü sat etiketi oluşur.",
      en: "Hisse Analizi uses TradingView's daily technical rating: 11 oscillators (RSI, Stochastic, CCI, ADX, MACD and others) and 15 moving averages (EMA and SMA 10–200, Ichimoku, VWMA, HullMA) each vote buy, sell or neutral, and the total gives Strong buy, Buy, Neutral, Sell or Strong sell.",
      fr: "Hisse Analizi utilise la note technique journalière de TradingView : 11 oscillateurs (RSI, Stochastique, CCI, ADX, MACD…) et 15 moyennes mobiles (EMA et SMA 10–200, Ichimoku, VWMA, HullMA) votent achat, vente ou neutre ; le total donne Achat fort, Achat, Neutre, Vente ou Vente forte.",
    },
    source: {
      tr: "BIST günlük fiyat serileri ve TradingView teknik derecelendirmesi",
      en: "BIST daily price series & TradingView technical rating",
      fr: "Séries de cours journalières BIST et note technique TradingView",
    },
    keywords: ["teknik ozet", "teknik gorunum", "teknik derecelendirme", "sinyal", "osilator", "guclu al", "guclu sat", "technical rating", "technical summary"],
    actions: [
      {
        kind: "chart",
        href: "/teknik/THYAO",
        label: { tr: "Teknik analiz ekranı: THYAO", en: "Technical analysis view: THYAO", fr: "Analyse technique : THYAO" },
        description: { tr: "Özetin arkasındaki osilatör ve hareketli ortalama oylarını tek tek görün.", en: "See the individual oscillator and moving-average votes behind the summary.", fr: "Consultez un à un les votes derrière la synthèse." },
      },
      {
        kind: "screener",
        href: "/tarama?view=technical&sort=tech_rating&dir=desc",
        label: { tr: "Teknik görünüme göre sıralı tarama", en: "Screener sorted by technical rating", fr: "Filtre trié par note technique" },
        description: { tr: "BIST hisselerini teknik görünüm sütununa göre sıralayın.", en: "Sort BIST stocks by the technical rating column.", fr: "Triez les actions BIST selon la note technique." },
      },
    ],
    relatedSlugs: ["rsi", "sma-kesisimleri"],
  },
];

export interface AtlasFaqItem {
  question: LocalizedText;
  answer: LocalizedText;
}

export const ATLAS_FAQS: readonly AtlasFaqItem[] = [
  {
    question: {
      tr: "Kavram atlasındaki oranlar hangi veri kaynaklarına dayanır?",
      en: "Which data sources back the metrics in the concept atlas?",
      fr: "Sur quelles sources de données reposent les indicateurs de l'atlas ?",
    },
    answer: {
      tr: "Finansal tablolar ve sektör sınıflandırmaları KAP'tan, gecikmeli fiyat ve teknik/TTM tarama göstergeleri TradingView ve İş Yatırım'dan, enflasyon ve faiz verileri ise TCMB/TÜİK kaynaklarından derlenir.",
      en: "Financial statements and sector classifications come from KAP, delayed price and technical/TTM metrics from TradingView and İş Yatırım, and inflation/policy rates from CBRT and TurkStat.",
      fr: "Les états financiers et secteurs proviennent du KAP, les cours différés et indicateurs TTM/techniques de TradingView et İş Yatırım, et les données macro de la BCRT et TurkStat.",
    },
  },
  {
    question: {
      tr: "Zarar eden şirketlerin F/K oranı neden boş görünür?",
      en: "Why is the P/E ratio blank for loss-making companies?",
      fr: "Pourquoi le PER est-il vide pour les sociétés en perte ?",
    },
    answer: {
      tr: "Negatif kârla bölünen fiyat anlamlı bir geri ödeme süresi vermez ve sıralamaları bozar. Bu yüzden son 12 ayı zararla kapatan hisseler 'Zararda' olarak işaretlenir ve düşük F/K taramaları ile sektör medyanına dahil edilmez.",
      en: "Dividing price by negative earnings does not produce a meaningful payback multiple and distorts sorting. Loss-making companies over the trailing 12 months are marked accordingly and excluded from low-P/E screens and sector medians.",
      fr: "Diviser un cours par une perte ne produit pas un multiple exploitable et fausse les classements. Les sociétés déficitaires sur 12 mois sont exclues des filtres de PER faible et des médianes sectorielles.",
    },
  },
  {
    question: {
      tr: "Atlas kavramlarından doğrudan ilgili grafik veya taramaya geçilebilir mi?",
      en: "Can I jump straight from a concept page to a live chart or screener?",
      fr: "Puis-je accéder directement à un graphique ou filtre depuis une fiche concept ?",
    },
    answer: {
      tr: "Evet. Her kavram sayfasında o kavramla ilişkili hazır Hisse Tarama filtreleri, örnek temel/teknik grafik ekranları ve ilgili endeks veya sektör sayfalarına doğrudan bağlantılar bulunur.",
      en: "Yes. Every concept page links directly to matching Stock Screener presets, live fundamental/technical charts, and relevant index or sector discovery pages.",
      fr: "Oui. Chaque fiche concept renvoie directement vers les filtres prédéfinis, graphiques techniques/fondamentaux et pages indices ou secteurs correspondantes.",
    },
  },
];

const CONCEPT_BY_SLUG: ReadonlyMap<string, AtlasConcept> = new Map(
  ATLAS_CONCEPTS.map((concept) => [concept.slug, concept]),
);

export function atlasHref(slug?: string): string {
  return slug ? `/atlas/${slug}` : "/atlas";
}

export function getAtlasConcept(slug: string): AtlasConcept | null {
  const key = slug.trim().toLowerCase();
  return CONCEPT_BY_SLUG.get(key) ?? null;
}

/** The concept whose detail page `pathname` is (`/atlas/<slug>`), else null. */
export function atlasConceptFromPath(pathname: string): AtlasConcept | null {
  const match = /^\/atlas\/([^/?#]+)\/?$/.exec(pathname);
  return match ? getAtlasConcept(decodeURIComponent(match[1])) : null;
}

export const ATLAS_ASK_DEFAULT_TICKER = "THYAO";
const ASK_TICKER_RE = /^[A-Z0-9]{2,10}$/;

/** Upper-cased BIST ticker typed by the user, or null when it cannot be one. */
export function normalizeAskTicker(raw: string): string | null {
  const ticker = raw.trim().toLocaleUpperCase("en-US");
  return ASK_TICKER_RE.test(ticker) ? ticker : null;
}

const ASK_HOW: LocalizedText = {
  tr: "{title} Hisse Analizi'nde nasıl hesaplanıyor ve hangi veriye dayanıyor?",
  en: "How does Hisse Analizi calculate {title}, and which data is it based on?",
  fr: "Comment Hisse Analizi calcule-t-il « {title} », et sur quelles données ?",
};

/** The concept's question for the assistant about one stock. */
export function atlasTickerQuestion(concept: AtlasConcept, locale: Locale, ticker: string): string {
  return concept.askTicker[locale].replace("{t}", normalizeAskTicker(ticker) ?? ATLAS_ASK_DEFAULT_TICKER);
}

/**
 * Ready questions that hand a concept over to the AI assistant: what it is,
 * how the app computes it, and the same metric on one stock with live data.
 */
export function atlasAskPrompts(concept: AtlasConcept, locale: Locale, ticker: string = ATLAS_ASK_DEFAULT_TICKER): string[] {
  return [
    concept.question[locale],
    ASK_HOW[locale].replace("{title}", concept.title[locale]),
    atlasTickerQuestion(concept, locale, ticker),
  ];
}

export function getRelatedConcepts(concept: AtlasConcept): AtlasConcept[] {
  return concept.relatedSlugs
    .map((slug) => CONCEPT_BY_SLUG.get(slug))
    .filter((item): item is AtlasConcept => item !== undefined);
}

/**
 * Matches Atlas concepts against a user search query (Turkish-folded).
 * Used both inside /atlas and in the site-wide header search bar.
 */
export function searchAtlasConcepts(
  query: string,
  locale: Locale,
  limit = 4,
): AtlasConcept[] {
  const needle = foldTr(query);
  if (!needle) return [];
  const tokens = needle.split(" ").filter(Boolean);
  if (tokens.length === 0) return [];

  const scored: Array<{ concept: AtlasConcept; score: number }> = [];
  for (const concept of ATLAS_CONCEPTS) {
    const badge = foldTr(concept.badge);
    const title = foldTr(concept.title[locale]);
    const titleTr = foldTr(concept.title.tr);
    const desc = foldTr(concept.cardDesc[locale]);
    const keywords = concept.keywords.map(foldTr);
    const haystack = `${badge} ${title} ${titleTr} ${desc} ${keywords.join(" ")}`;

    if (!tokens.every((token) => haystack.includes(token))) continue;

    let score = 4;
    if (badge === needle || keywords.some((kw) => kw === needle)) score = 0;
    else if (badge.startsWith(needle) || title.startsWith(needle) || titleTr.startsWith(needle)) score = 1;
    else if (keywords.some((kw) => kw.startsWith(needle))) score = 2;
    else if (tokens.every((token) => title.includes(token) || keywords.some((kw) => kw.includes(token)))) score = 3;

    scored.push({ concept, score });
  }

  scored.sort((a, b) => a.score - b.score || a.concept.title[locale].localeCompare(b.concept.title[locale], locale));
  return scored.slice(0, limit).map((item) => item.concept);
}
