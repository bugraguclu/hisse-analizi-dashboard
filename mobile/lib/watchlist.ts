/** Adding a ticker to a stored watchlist; `AppContext` persists the result. */

import type { LocalWatchlist } from "./storage.ts";

export const MAX_WATCHLIST_TICKERS = 40;

/** `invalid` covers a malformed ticker and an unknown list; only `added` changes anything. */
export type WatchlistAddResult = "added" | "duplicate" | "full" | "invalid";

export function addToWatchlist(
  watchlists: LocalWatchlist[],
  listId: string,
  rawTicker: string,
  atIndex?: number,
): { watchlists: LocalWatchlist[]; result: WatchlistAddResult } {
  const ticker = rawTicker.trim().toUpperCase();
  const target = watchlists.find((list) => list.id === listId);
  if (!target || !/^[A-Z0-9]{2,10}$/.test(ticker)) return { watchlists, result: "invalid" };
  if (target.tickers.includes(ticker)) return { watchlists, result: "duplicate" };
  if (target.tickers.length >= MAX_WATCHLIST_TICKERS) return { watchlists, result: "full" };

  const tickers = [...target.tickers];
  const slot = atIndex === undefined ? tickers.length : Math.max(0, Math.min(atIndex, tickers.length));
  tickers.splice(slot, 0, ticker);
  return {
    watchlists: watchlists.map((list) => (list === target ? { ...list, tickers } : list)),
    result: "added",
  };
}
