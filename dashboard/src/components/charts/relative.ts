/**
 * How a stock did against its index over one stretch. Percentage points only mean something
 * while both moves are small: over years of inflation ("+%14.243.144" against "+%92.536.400")
 * they are noise, so long stretches compare the growth factors. Pure module (relative.test.ts).
 */
export type RelativeResult =
  /** Percentage-point gap (signed). */
  | { kind: "points"; value: number }
  /** Growth of the stock over growth of the index, minus one, in % (−84,6: ends with 84,6 % less). */
  | { kind: "percent"; value: number }
  /** The stock grew to this many times the index's result (≥ 2). */
  | { kind: "times"; value: number };

/** From this move on (either side, %), points give way to the ratio. */
export const RATIO_FROM = 200;

export function relativeTo(stockPercent: number, indexPercent: number): RelativeResult {
  const growth = 1 + indexPercent / 100;
  if (Math.max(stockPercent, indexPercent) < RATIO_FROM || growth <= 0) return { kind: "points", value: stockPercent - indexPercent };
  const ratio = (1 + stockPercent / 100) / growth;
  return ratio >= 2 ? { kind: "times", value: ratio } : { kind: "percent", value: (ratio - 1) * 100 };
}

/** A move this large (%) reads better as a multiple: "142.432 kat" instead of "+%14.243.144,44". */
export const MULTIPLE_FROM = 10_000;

export function asMultiple(percent: number): number | null {
  return percent >= MULTIPLE_FROM ? 1 + percent / 100 : null;
}
