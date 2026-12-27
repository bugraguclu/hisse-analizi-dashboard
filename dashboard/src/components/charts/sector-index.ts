import type { Locale } from "@/lib/i18n";

/** Same names as lib/discovery.ts for the indices that have a page of their own. */
const INDEX_NAMES = {
  XAKUR: { tr: "BIST Aracı Kurumlar", en: "BIST Brokerage Houses", fr: "BIST Sociétés de bourse" },
  XBANK: { tr: "BIST Banka", en: "BIST Banks", fr: "BIST Banques" },
  XBLSM: { tr: "BIST Bilişim", en: "BIST Information Technology", fr: "BIST Informatique" },
  XELKT: { tr: "BIST Elektrik", en: "BIST Electricity", fr: "BIST Électricité" },
  XFINK: { tr: "BIST Fin. Kir. Faktoring", en: "BIST Leasing & Factoring", fr: "BIST Crédit-bail et affacturage" },
  XGIDA: { tr: "BIST Gıda İçecek", en: "BIST Food & Beverage", fr: "BIST Alimentation et boissons" },
  XGMYO: { tr: "BIST GYO", en: "BIST REITs", fr: "BIST Foncières (SIIC)" },
  XHOLD: { tr: "BIST Holding ve Yatırım", en: "BIST Holding & Investment", fr: "BIST Holdings et investissement" },
  XILTM: { tr: "BIST İletişim", en: "BIST Telecommunications", fr: "BIST Télécommunications" },
  XINSA: { tr: "BIST İnşaat", en: "BIST Construction", fr: "BIST Construction" },
  XKAGT: { tr: "BIST Orman Kağıt Basım", en: "BIST Wood, Paper & Printing", fr: "BIST Bois, papier et imprimerie" },
  XKMYA: { tr: "BIST Kimya Petrol Plastik", en: "BIST Chemicals, Petroleum & Plastics", fr: "BIST Chimie, pétrole et plastiques" },
  XMADN: { tr: "BIST Madencilik", en: "BIST Mining", fr: "BIST Mines" },
  XMANA: { tr: "BIST Metal Ana", en: "BIST Basic Metals", fr: "BIST Métallurgie de base" },
  XMESY: { tr: "BIST Metal Eşya Makina", en: "BIST Metal Products & Machinery", fr: "BIST Produits métalliques et machines" },
  XSGRT: { tr: "BIST Sigorta", en: "BIST Insurance", fr: "BIST Assurances" },
  XSPOR: { tr: "BIST Spor", en: "BIST Sports", fr: "BIST Sport" },
  XTAST: { tr: "BIST Taş Toprak", en: "BIST Non-Metallic Minerals", fr: "BIST Minéraux non métalliques" },
  XTCRT: { tr: "BIST Ticaret", en: "BIST Trade", fr: "BIST Commerce" },
  XTEKS: { tr: "BIST Tekstil Deri", en: "BIST Textiles & Leather", fr: "BIST Textile et cuir" },
  XTRZM: { tr: "BIST Turizm", en: "BIST Tourism", fr: "BIST Tourisme" },
  XULAS: { tr: "BIST Ulaştırma", en: "BIST Transportation", fr: "BIST Transports" },
  XUMAL: { tr: "BIST Mali", en: "BIST Financials", fr: "BIST Finance" },
  XYORT: { tr: "BIST Menkul Kıymet Yat. Ort.", en: "BIST Investment Trusts", fr: "BIST Sociétés d'investissement" },
} satisfies Record<string, Record<Locale, string>>;

/**
 * KAP sector key (`sector_key` in src/services/sector_service.py) → the BIST sector index
 * that tracks it, offered as a one-click comparison on the stock chart. Every symbol here
 * answers /market/index/{symbol} with chart history. Sectors without a dedicated index
 * (healthcare, defence, publishing…) get no suggestion rather than a loose one.
 */
const SECTOR_INDEX: Record<string, keyof typeof INDEX_NAMES> = {
  "ana-metal-sanayi": "XMANA",
  "araci-kurumlar": "XAKUR",
  bankalar: "XBANK",
  bilisim: "XBLSM",
  "elektrik-gaz-ve-buhar": "XELKT",
  "finansal-kiralama-ve-faktoring-sirketleri": "XFINK",
  "finansman-sirketleri": "XUMAL",
  "girisim-sermayesi-yatirim-ortakliklari": "XUMAL",
  "varlik-yonetim-sirketleri": "XUMAL",
  "gayrimenkul-yatirim-ortakliklari": "XGMYO",
  "gida-icecek-ve-tutun": "XGIDA",
  "holdingler-ve-yatirim-sirketleri": "XHOLD",
  "insaat-ve-bayindirlik-isleri": "XINSA",
  "kagit-ve-kagit-urunleri-basim": "XKAGT",
  "orman-urunleri-ve-mobilya": "XKAGT",
  "kimya-ilac-petrol-lastik-ve-plastik-urunler": "XKMYA",
  konaklama: "XTRZM",
  "yiyecek-ve-icecek-hizmetleri": "XTRZM",
  "menkul-kiymet-yatirim-ortakliklari": "XYORT",
  "metal-esya-makine-elektrikli-cihazlar-ve-ulasim-araclari": "XMESY",
  "perakende-ticaret": "XTCRT",
  "toptan-ticaret": "XTCRT",
  "sigorta-sirketleri": "XSGRT",
  "spor-faaliyetleri-eglence-ve-oyun-faaliyetleri": "XSPOR",
  "tas-ve-topraga-dayali": "XTAST",
  "tekstil-giyim-esyasi-ve-deri": "XTEKS",
  telekomunikasyon: "XILTM",
  "ulastirma-ve-depolama": "XULAS",
  "metal-cevheri-madenciligi": "XMADN",
  "komur-ve-linyit-madenciligi": "XMADN",
  "diger-madencilik-ve-tas-ocakciligi": "XMADN",
};

export function sectorIndexOf(sectorKey: string | null | undefined, locale: Locale = "tr"): { symbol: string; name: string } | null {
  const symbol = sectorKey && Object.hasOwn(SECTOR_INDEX, sectorKey) ? SECTOR_INDEX[sectorKey] : null;
  return symbol ? { symbol, name: INDEX_NAMES[symbol][locale] } : null;
}
