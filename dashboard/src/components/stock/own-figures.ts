/**
 * One company, one set of figures: the stock's own row in the sector and
 * similar-company tables repeats what the page header and cards show. The
 * screener behind those tables carries the previous close's market cap and
 * the provider's own P/E, P/B and dividend yield, which differ slightly.
 * Pure module — no React — so it runs under `node --test`.
 */
import type { CompanySector } from "./sector.ts";
import type { FastInfo } from "./types.ts";

export interface OwnFigures {
  market_cap?: number;
  pe?: number;
  pb?: number;
  dividend_yield?: number;
}

const positive = (value: number | null | undefined): number | undefined => (value != null && value > 0 ? value : undefined);

/** Only what the page knows: a source that has not answered leaves the table's value in place. */
export function ownFigures(info: Pick<FastInfo, "marketCap" | "pe" | "pb"> | null | undefined, trailingYield: number | null | undefined): OwnFigures {
  const out: OwnFigures = {};
  if (info) {
    // An undefined multiple also counts (the header shows none), so the table must not show another.
    out.pe = positive(info.pe);
    out.pb = positive(info.pb);
    const marketCap = positive(info.marketCap);
    if (marketCap !== undefined) out.market_cap = marketCap;
  }
  if (trailingYield != null) out.dividend_yield = trailingYield;
  return out;
}

/**
 * The last 12 months closed with a loss: the P/E is undefined, not missing. A P/E from the
 * trailing 12 months of statements contradicts that; one from the last annual report (the
 * trailing sum needs an interim period the company did not publish) is only older.
 */
export function isLossMaking(
  sector: CompanySector | null | undefined,
  ticker: string,
  pe: number | null | undefined,
  trailing: boolean | undefined,
): boolean {
  if (pe != null && pe > 0 && trailing !== false) return false;
  return sector?.peers.find((peer) => peer.symbol === ticker)?.loss === true;
}
