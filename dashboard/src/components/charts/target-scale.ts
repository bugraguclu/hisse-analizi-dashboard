/**
 * Price range of a chart that also shows analyst targets. Pure module — no
 * React — so it runs under `node --test` (target-scale.test.ts).
 */
export interface PriceRange {
  minValue: number;
  maxValue: number;
}

/** Least share of the plot's height the price itself keeps when far targets would squash it. */
export const MIN_PRICE_SHARE = 0.55;

/**
 * Widens `range` to `pinned` prices (alarm and cost levels: always in view) and
 * then toward the targets, but only as far as the price keeps MIN_PRICE_SHARE of
 * the height. A target beyond that stays off the plot (the fan names it at the edge).
 */
export function withTargets(range: PriceRange, pinned: readonly number[], targets: { low: number; high: number } | null): PriceRange {
  const minValue = Math.min(range.minValue, ...pinned);
  const maxValue = Math.max(range.maxValue, ...pinned);
  if (!targets) return { minValue, maxValue };
  const up = Math.max(0, targets.high - maxValue);
  const down = Math.max(0, minValue - targets.low);
  const span = maxValue - minValue;
  const room = span * (1 / MIN_PRICE_SHARE - 1);
  const fit = span > 0 && up + down > room ? room / (up + down) : 1;
  return { minValue: minValue - down * fit, maxValue: maxValue + up * fit };
}
