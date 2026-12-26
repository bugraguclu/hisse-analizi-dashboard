/** Instant matches of the search screen: shares of the quote board and the app's index pages. */

import { DISCOVERY_INDICES } from "../../dashboard/src/lib/discovery.ts";
import { foldText, type ScreenerStockRow } from "./screener.ts";

export interface StockHit {
  kind: "stock";
  code: string;
  name: string | null;
  row?: ScreenerStockRow;
}

export interface IndexHit {
  kind: "index";
  code: string;
  name: string;
  slug: string;
}

export type SearchHit = StockHit | IndexHit;

const compact = (text: string) => foldText(text).replace(/\s+/g, "");

const INDEX_ENTRIES = DISCOVERY_INDICES.map((item) => {
  const hit: IndexHit = { kind: "index", code: item.code, name: item.name.tr, slug: item.slug };
  return { hit, code: compact(item.code), name: compact(item.name.tr) };
});

/** Exact matches first, then prefixes, then the rest; shares come before indices within each group. */
export function searchLocal(query: string, rows: readonly ScreenerStockRow[], limit = 30): SearchHit[] {
  const folded = foldText(query.trim());
  if (!folded) return [];
  const exact: SearchHit[] = [];
  const starts: SearchHit[] = [];
  const contains: SearchHit[] = [];
  for (const row of rows) {
    const sym = foldText(row.symbol);
    const name = foldText(row.name ?? "");
    const hit: StockHit = { kind: "stock", code: row.symbol, name: row.name ?? null, row };
    if (sym === folded) exact.push(hit);
    else if (sym.startsWith(folded) || name.startsWith(folded)) starts.push(hit);
    else if (folded.length >= 2 && (name.includes(folded) || sym.includes(folded))) contains.push(hit);
  }
  // "BIST100" and "xu 100" are the same index as "BIST 100" and "XU100".
  const joined = compact(query);
  for (const { hit, code, name } of INDEX_ENTRIES) {
    if (code === joined || name === joined) exact.push(hit);
    else if (code.startsWith(joined) || name.startsWith(joined)) starts.push(hit);
    else if (joined.length >= 2 && (name.includes(joined) || code.includes(joined))) contains.push(hit);
  }
  return [...exact, ...starts, ...contains].slice(0, limit);
}
