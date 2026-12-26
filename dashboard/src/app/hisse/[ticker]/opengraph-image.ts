import { stockText } from "@/components/stock/i18n-dict";
import { normalizeTicker } from "@/components/stock/ticker";
import { companyNames } from "@/lib/company-directory";
import { shareImage } from "@/lib/share-image";

export const dynamic = "force-dynamic";

/** Share image of a stock: ticker and company name, used by all four stock pages. */
export default async function Image({ params }: { params: Promise<{ ticker: string }> }): Promise<Response> {
  const ticker = normalizeTicker((await params).ticker);
  if (!ticker) return new Response(null, { status: 404 });
  const name = (await companyNames(3000)).get(ticker);
  return shareImage({
    ticker,
    title: name,
    text: stockText("meta.description", "tr", { ticker }),
    // Without a name (API down or a brand-new listing) try again soon.
    maxAge: name ? 86_400 : 300,
  });
}
