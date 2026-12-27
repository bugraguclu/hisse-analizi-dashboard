import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import { companyNames } from "@/lib/company-directory";
import { pageMetadata } from "@/lib/page-metadata";
import { requestLocale } from "@/lib/request-locale";
import { stockText, type StockKey } from "./i18n-dict";
import { normalizeTicker } from "./ticker";

type TickerParams = Promise<{ ticker: string }>;

const VIEW_PATHS = {
  "meta.overview": "/hisse",
  "meta.technical": "/teknik",
  "meta.fundamental": "/temel",
  "meta.combined": "/analiz",
} satisfies Partial<Record<StockKey, string>>;

/**
 * Per-ticker title, description, canonical address and share preview in the
 * visitor's language (locale cookie). The combined page repeats the cards of the
 * others, so search engines are pointed to the overview instead.
 */
export async function stockMetadata(params: TickerParams, titleKey: keyof typeof VIEW_PATHS): Promise<Metadata> {
  const { ticker } = await params;
  const symbol = normalizeTicker(ticker);
  const locale = await requestLocale();
  if (!symbol) return { title: stockText("notFound.title", locale), robots: { index: false } };
  const name = (await companyNames(1000)).get(symbol);
  const label = name ? `${symbol} ${name}` : symbol;
  return pageMetadata({
    locale,
    title: stockText(titleKey, locale, { ticker: label }),
    description: stockText("meta.description", locale, { ticker: label }),
    path: `${VIEW_PATHS[titleKey]}/${symbol}`,
    canonical: titleKey === "meta.combined" ? `/hisse/${symbol}` : undefined,
    image: { path: `/hisse/${symbol}/opengraph-image`, alt: label },
  });
}

/**
 * Canonical ticker for a route: malformed symbols render the segment's
 * not-found page (HTTP 404), lowercase ones redirect to the uppercase URL.
 */
export async function resolveTicker(params: TickerParams, basePath: string): Promise<string> {
  const { ticker } = await params;
  const symbol = normalizeTicker(ticker);
  if (!symbol) notFound();
  if (symbol !== ticker) redirect(`${basePath}/${symbol}`);
  return symbol;
}
