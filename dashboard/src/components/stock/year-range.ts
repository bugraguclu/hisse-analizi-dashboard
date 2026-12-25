/**
 * Where the last price sits in its 52-week range (the bar under the stock stats).
 * `fraction` is 0 at the low and 1 at the high, clamped, because the feed's
 * 52-week extremes can lag a fresh intraday high or low by a session.
 * `fromHigh` / `fromLow` are percent distances (fromHigh ≤ 0, fromLow ≥ 0 inside the range).
 */
export interface YearRange {
  fraction: number;
  fromHigh: number;
  fromLow: number;
}

export function yearRange(
  last: number | null | undefined,
  low: number | null | undefined,
  high: number | null | undefined,
): YearRange | null {
  if (last == null || low == null || high == null) return null;
  if (![last, low, high].every(Number.isFinite) || last <= 0 || low <= 0 || high <= low) return null;
  const fraction = Math.min(1, Math.max(0, (last - low) / (high - low)));
  return {
    fraction,
    fromHigh: ((last - high) / high) * 100,
    fromLow: ((last - low) / low) * 100,
  };
}
