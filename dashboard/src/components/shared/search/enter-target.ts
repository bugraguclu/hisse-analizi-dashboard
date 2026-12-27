/** Whether the stock names a typed ticker is checked against are at hand. */
export type StockLookup = "loading" | "unavailable" | "done";

interface Row {
  readonly kind: string;
  readonly code: string;
  readonly ticker?: string;
}

const TICKER_RE = /^[A-Z0-9]{2,10}$/;

/**
 * What Enter opens when no row is marked. Guides, sectors and screens match before
 * the stock list has arrived ("hedef" finds a screen), so text that may be a ticker
 * waits for the list, and without one it is taken as the ticker.
 */
export function enterTarget(typed: string, rows: readonly Row[], lookup: StockLookup): { row: number } | "ticker" | "wait" {
  // Tickers are ASCII: a Turkish-locale uppercase would turn "sise" into "SİSE".
  const symbol = typed.trim().toUpperCase();
  const stock = rows.findIndex((row) => row.kind === "stock" && (row.ticker ?? row.code).toUpperCase() === symbol);
  if (stock >= 0) return { row: stock };
  if (lookup === "done" || rows[0]?.kind === "stock" || !TICKER_RE.test(symbol)) return { row: 0 };
  if (lookup === "loading") return "wait";
  // An index or indicator typed by its own code ("XU100", "RSI").
  const code = rows.findIndex((row) => row.code.toUpperCase() === symbol);
  return code >= 0 ? { row: code } : "ticker";
}
