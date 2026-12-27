"use client";

import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { isFeatureEnabled } from "@/lib/demo";
import { installMarketSession, marketCalendar, type MarketCalendar } from "@/lib/market-calendar";
import { getMarketStatus, isLiveDataWindow, istanbulClock, isWeekday, type MarketStatus } from "@/lib/market-hours";
import { LIVE_REFETCH_MS } from "@/lib/queryClient";
import { useNow } from "./use-now";

/** A circuit breaker has to show within seconds; at night a late decision may take minutes. */
const SESSION_REFETCH_MS = 20_000;
const QUIET_REFETCH_MS = 5 * 60_000;

/** The exchange's calendar (holidays, closures, halts), kept current while the page is open. */
export function useMarketCalendar(): MarketCalendar | null {
  const now = useNow();
  const clock = now === null ? null : istanbulClock(now);
  // By weekday, not by the calendar: a day it calls closed by mistake must be corrected quickly too.
  const busy = clock !== null && isWeekday(clock) && clock.minutes >= 9 * 60 && clock.minutes < 18 * 60 + 30;
  const { data } = useQuery({
    queryKey: ["market-session"],
    queryFn: async ({ signal }) => installMarketSession(await api.marketSession(signal)),
    staleTime: SESSION_REFETCH_MS / 2,
    refetchInterval: busy ? SESSION_REFETCH_MS : QUIET_REFETCH_MS,
    enabled: now !== null && isFeatureEnabled("liveRefresh"),
    structuralSharing: false, // holds a Map
  });
  return data ?? (now === null ? null : marketCalendar());
}

/**
 * BIST session status, re-evaluated every 30 s and with every calendar update.
 * `null` until mounted (SSR). Pass the latest quote time (epoch ms or a Date —
 * IndexQuote.timestamp is in seconds, convert it with quoteTimeMs()) where there is
 * one, so a session nobody trades in reads as "no trading".
 */
export function useMarketStatus(lastQuoteAt?: Date | number | null): MarketStatus | null {
  const now = useNow();
  const calendar = useMarketCalendar();
  return useMemo(
    () => (now === null ? null : getMarketStatus(now, lastQuoteAt, calendar)),
    [now, lastQuoteAt, calendar],
  );
}

/**
 * refetchInterval for live queries: polls from the open until the closing-auction
 * prints have come through the delayed feed (isLiveDataWindow, 10:00–18:30) and
 * resumes automatically at the open (useNow re-renders every 30 s). Off where
 * live refresh is (the static demo, lib/demo.ts).
 */
export function useLiveRefetchInterval(intervalMs: number = LIVE_REFETCH_MS): number | false {
  const now = useNow();
  return now !== null && isLiveDataWindow(now) && isFeatureEnabled("liveRefresh") ? intervalMs : false;
}
