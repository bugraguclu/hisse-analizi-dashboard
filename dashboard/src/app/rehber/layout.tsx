import type { Metadata } from "next";
import type { Locale } from "@/lib/i18n";
import { pageMetadata } from "@/lib/page-metadata";
import { requestLocale } from "@/lib/request-locale";

const TITLES: Record<Locale, string> = {
  tr: "Kavram Rehberi ve Yardım",
  en: "Concept Guide & Help",
  fr: "Guide des notions et aide",
};

const DESCRIPTIONS: Record<Locale, string> = {
  tr: "F/K, PD/DD, TTM, RSI, reel getiri, enflasyon, politika faizi ve platform kullanım açıklamaları.",
  en: "Explanations for P/E, P/B, TTM, RSI, real return, inflation, policy rate and platform usage.",
  fr: "Explications sur PER, C/VC, TTM, RSI, rendement réel, inflation, taux directeur et utilisation.",
};

export async function generateMetadata(): Promise<Metadata> {
  const locale = await requestLocale();
  return pageMetadata({ locale, title: TITLES[locale], description: DESCRIPTIONS[locale], path: "/rehber" });
}

export default function RehberLayout({ children }: { children: React.ReactNode }) {
  return children;
}
