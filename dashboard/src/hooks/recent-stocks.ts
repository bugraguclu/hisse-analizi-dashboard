/**
 * Recently viewed stocks (most recent first), kept in this browser only. The stock
 * pages record a visit; the search box lists them when it opens with an empty
 * query, the "recently viewed" shortcut most quote sites offer.
 */

export const RECENT_STOCKS_KEY = "recent-stocks";
export const MAX_RECENT_STOCKS = 5;
const TICKER_RE = /^[A-Z0-9]{2,10}$/;

/** Validates untrusted storage content: unique, well-formed tickers, at most MAX_RECENT_STOCKS. */
export function parseRecentStocks(raw: string | null): string[] {
  if (!raw) return [];
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(value)) return [];
  const out: string[] = [];
  for (const entry of value) {
    if (typeof entry !== "string" || !TICKER_RE.test(entry) || out.includes(entry)) continue;
    out.push(entry);
    if (out.length >= MAX_RECENT_STOCKS) break;
  }
  return out;
}

/** Moves (or adds) `ticker` to the front; invalid tickers leave the list unchanged. */
export function pushRecentStock(list: readonly string[], ticker: string): string[] {
  const symbol = ticker.trim().toUpperCase();
  if (!TICKER_RE.test(symbol)) return [...list];
  return [symbol, ...list.filter((entry) => entry !== symbol)].slice(0, MAX_RECENT_STOCKS);
}

const EMPTY: readonly string[] = Object.freeze([]);
const listeners = new Set<() => void>();
let cachedRaw: string | null | undefined;
let cachedList: readonly string[] = EMPTY;

function readRaw(): string | null {
  try {
    return window.localStorage.getItem(RECENT_STOCKS_KEY);
  } catch {
    return null;
  }
}

function read(): string[] {
  return parseRecentStocks(readRaw());
}

/** useSyncExternalStore snapshot: the same array until the stored value changes. */
export function getRecentStocksSnapshot(): readonly string[] {
  const raw = readRaw();
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    cachedList = raw ? parseRecentStocks(raw) : EMPTY;
  }
  return cachedList;
}

export function getRecentStocksServerSnapshot(): readonly string[] {
  return EMPTY;
}

export function subscribeRecentStocks(listener: () => void): () => void {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => {
    if (event.key === RECENT_STOCKS_KEY || event.key === null) listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

export function recordRecentStock(ticker: string): void {
  if (typeof window === "undefined") return;
  const next = pushRecentStock(read(), ticker);
  try {
    window.localStorage.setItem(RECENT_STOCKS_KEY, JSON.stringify(next));
    listeners.forEach((listener) => listener());
  } catch {
    // Storage unavailable (private mode, quota): history is a nicety, skip it.
  }
}
