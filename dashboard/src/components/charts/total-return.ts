import type { ChartSeries, IntervalKind } from "./types";
import { istanbulDayIndex } from "./units.ts";

export interface DividendPoint {
  /** Ex-date (Istanbul midnight), epoch ms. */
  time: number;
  /** Gross amount per share of today's capital (bonus issues re-based). */
  perShare: number;
}

export interface TotalReturn {
  /** Price if every gross dividend had been reinvested on its ex-date; null before the window. */
  values: Array<number | null>;
  /** Dividends inside the window. */
  count: number;
  /** % change of the total-return line over the window. */
  percent: number | null;
}

/** Borsa İstanbul opens at 10:00; until then the last close still includes the day's dividend. */
const SESSION_OPEN_MS = 10 * 3_600_000;

/**
 * Ordinal of the bar span an instant belongs to: its Istanbul day, week (from Monday) or
 * month. Weekly and monthly bars are stamped with their first day, not their last.
 */
function spanOf(ms: number, interval: IntervalKind): number {
  const day = istanbulDayIndex(ms);
  if (interval === "weekly") return Math.floor((day + 3) / 7); // 1970-01-01 was a Thursday
  if (interval !== "monthly") return day;
  const date = new Date(day * 86_400_000);
  return date.getUTCFullYear() * 12 + date.getUTCMonth();
}

/**
 * Dividend-reinvested ("total return", as on TradingView or Koyfin) line: it starts on the
 * close before the window and steps up by (1 + D / previous close) on each ex-date inside
 * the window, so the gap to the price line is what the dividends added. A weekly or monthly
 * bar takes the dividends of its whole week or month, each once its ex-date's session opens.
 */
export function totalReturn(series: ChartSeries, dividends: readonly DividendPoint[], now: number = Date.now()): TotalReturn | null {
  const { bars, windowStart, interval } = series;
  if (bars.length === 0 || windowStart >= bars.length) return null;
  const start = Math.max(0, windowStart - 1);
  const spans = bars.map((bar) => spanOf(bar.time, interval));
  const inWindow = dividends.filter((d) => {
    const span = spanOf(d.time, interval);
    return span > spans[start] && span <= spans[spans.length - 1] && d.time + SESSION_OPEN_MS <= now;
  });
  if (inWindow.length === 0) return { values: bars.map(() => null), count: 0, percent: null };
  const values: Array<number | null> = bars.map(() => null);
  let factor = 1;
  let next = 0;
  const sorted = [...inWindow].sort((a, b) => a.time - b.time);
  values[start] = bars[start].close;
  for (let i = start + 1; i < bars.length; i += 1) {
    while (next < sorted.length && spanOf(sorted[next].time, interval) <= spans[i]) {
      const previous = bars[i - 1].close;
      if (previous > 0) factor *= 1 + sorted[next].perShare / previous;
      next += 1;
    }
    values[i] = bars[i].close * factor;
  }
  const base = series.referenceClose ?? bars[start].close;
  const last = values[values.length - 1];
  return { values, count: sorted.length, percent: last !== null && base > 0 ? ((last - base) / base) * 100 : null };
}
