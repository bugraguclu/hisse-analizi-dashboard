import type { Metadata } from "next";
import type { Locale } from "@/lib/i18n";
import { pageMetadata } from "@/lib/page-metadata";
import { requestLocale } from "@/lib/request-locale";

const TITLES: Record<Locale, string> = {
  tr: "Makro Ekonomi",
  en: "Macroeconomy",
  fr: "Macro-économie",
};

const DESCRIPTIONS: Record<Locale, string> = {
  tr: "TCMB politika faizi ve faiz koridoru, reel faiz, TÜFE/ÜFE enflasyonu, büyüme ve istihdam, cari denge ve rezervler, tahvil getirileri, döviz ve altın, TCMB gösterge kurları ve ekonomik takvim.",
  en: "CBRT policy rate and corridor, real rate, CPI/PPI inflation, growth and labour, current account and reserves, bond yields, FX and gold, CBRT indicative rates and the economic calendar.",
  fr: "Taux directeur et corridor de la BCRT, taux réel, inflation IPC/IPP, croissance et emploi, compte courant et réserves, rendements obligataires, change et or, cours indicatifs de la BCRT et calendrier économique.",
};

export async function generateMetadata(): Promise<Metadata> {
  const locale = await requestLocale();
  return pageMetadata({ locale, title: TITLES[locale], description: DESCRIPTIONS[locale], path: "/makro" });
}

export default function MakroLayout({ children }: { children: React.ReactNode }) {
  return children;
}
