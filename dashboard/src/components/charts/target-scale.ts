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

/** Least share it keeps when the reader's own levels are pinned into view. */
export const MIN_PRICE_SHARE_WITH_LEVELS = 0.35;

/**
 * Widens `range` to a level of the reader's own (average cost), nearest first, while the price
 * keeps its share of the height. A cost of years ago (16 TL under a 320 TL price) stays off the
 * plot instead of flattening the chart; the summary line still names it.
 */
function withLevels(range: PriceRange, levels: readonly number[]): PriceRange {
  const span = range.maxValue - range.minValue;
  const distance = (level: number) => Math.max(range.minValue - level, level - range.maxValue);
  let { minValue, maxValue } = range;
  for (const level of [...levels].sort((a, b) => distance(a) - distance(b))) {
    const next = { minValue: Math.min(minValue, level), maxValue: Math.max(maxValue, level) };
    if (span > 0 && span / (next.maxValue - next.minValue) < MIN_PRICE_SHARE_WITH_LEVELS) continue;
    ({ minValue, maxValue } = next);
  }
  return { minValue, maxValue };
}

/**
 * Widens `range` to `pinned` prices (the reader's cost, see `withLevels`) and
 * then toward the targets, but only as far as the price keeps MIN_PRICE_SHARE of
 * the height. A target beyond that stays off the plot (the fan names it at the edge).
 */
export function withTargets(range: PriceRange, pinned: readonly number[], targets: { low: number; high: number } | null): PriceRange {
  const { minValue, maxValue } = withLevels(range, pinned);
  if (!targets) return { minValue, maxValue };
  const up = Math.max(0, targets.high - maxValue);
  const down = Math.max(0, minValue - targets.low);
  const span = maxValue - minValue;
  const room = span * (1 / MIN_PRICE_SHARE - 1);
  const fit = span > 0 && up + down > room ? room / (up + down) : 1;
  return { minValue: minValue - down * fit, maxValue: maxValue + up * fit };
}
