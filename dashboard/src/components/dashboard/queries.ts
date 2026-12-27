"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { STALE_TIME } from "@/lib/queryClient";
import { useLiveRefetchInterval, useMarketStatus } from "@/hooks/use-market-status";
import type { MarketStatus } from "@/lib/market-hours";
import type { IndexQuote } from "@/types";

/** Live quotes for all BIST indices (shared cache key with the screening page). */
export function useIndexQuotes() {
  const refetchInterval = useLiveRefetchInterval(60_000);
  return useQuery({
    queryKey: ["indexQuotes"],
    queryFn: ({ signal }) => api.indices(signal),
    staleTime: STALE_TIME.market,
    refetchInterval,
  });
}

export function findQuote(quotes: readonly IndexQuote[] | undefined, symbol: string): IndexQuote | null {
  return quotes?.find((q) => q.symbol === symbol) ?? null;
}

/** Quote timestamps are epoch seconds. */
export function quoteTimeMs(quote: Pick<IndexQuote, "timestamp"> | null | undefined): number | null {
  const ts = quote?.timestamp;
  return typeof ts === "number" && Number.isFinite(ts) && ts > 0 ? ts * 1000 : null;
}

/**
 * Session status for pages without an index quote of their own (stock pages, charts): the
 * BIST 100 quote tells a weekday holiday or an early close from an open session, so the page
 * agrees with the market strip. A single stock's quote cannot: it also goes quiet when halted.
 */
export function useSessionStatus(): MarketStatus | null {
  return useMarketStatus(quoteTimeMs(findQuote(useIndexQuotes().data?.quotes, "XU100")));
}

/** Default screener rows (all BIST stocks with close / change_pct / volume / market_cap). */
export function useScreenerRows() {
  const refetchInterval = useLiveRefetchInterval(120_000);
  return useQuery({
    queryKey: ["screener", "dashboard-default"],
    queryFn: ({ signal }) => api.screener(undefined, signal),
    staleTime: STALE_TIME.market,
    refetchInterval,
  });
}

/** Tracked companies (BIST 100 constituents at seed time) with display names. */
export function useCompanies() {
  return useQuery({
    queryKey: ["companies"],
    queryFn: () => api.companies(),
    staleTime: STALE_TIME.reference,
  });
}

/**
 * Full BIST equity universe from store-first `/market/companies/all`
 * (shared query key with TickerSearch and ComparePicker).
 */
export function useAllCompanies(enabled = true) {
  return useQuery({
    queryKey: ["market-companies-all"],
    queryFn: ({ signal }) => api.allCompanies(signal),
    staleTime: STALE_TIME.reference,
    enabled,
  });
}
