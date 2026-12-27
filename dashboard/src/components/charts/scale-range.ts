import type { PriceScaleKind } from "./types";

/**
 * A price range in the units Lightweight Charts keeps it in, for `priceScale.setVisibleRange()`:
 * prices, or its own logarithm (log₁₀(price + 0,0001) + 4). null where the library switches to
 * another log formula (a span under one unit), on the % scale (always automatic) and for an
 * unusable range; the chart then goes back to auto scale. Pure module (scale-range.test.ts).
 */
export function toScaleRange(range: { from: number; to: number }, scale: PriceScaleKind): { from: number; to: number } | null {
  if (!Number.isFinite(range.from) || !Number.isFinite(range.to) || range.to <= range.from || scale === "percent") return null;
  if (scale === "normal") return range;
  if (range.from <= 0 || range.to - range.from < 1) return null;
  const log = (price: number) => Math.log10(price + 0.0001) + 4;
  return { from: log(range.from), to: log(range.to) };
}
