import { formatPrice } from "../../lib/format.ts";

/** Direction of a refresh that changed the price on screen; null when the digits stayed the same. */
export function priceCueTone(previous: number, next: number): "up" | "down" | null {
  if (!Number.isFinite(previous) || !Number.isFinite(next) || formatPrice(previous) === formatPrice(next)) return null;
  return next > previous ? "up" : "down";
}
