/**
 * Pure candle math for the mobile chart: groups bars into candles, projects them
 * to pixels and words their labels. Bars are aggregated, never sampled, so no
 * session's high, low or volume is dropped on long periods.
 */

import {
  EMPTY_VALUE,
  formatCompactCount,
  formatIstanbulDate,
  formatIstanbulDateTime,
  formatIstanbulShortDate,
  formatIstanbulTime,
  formatNumber,
  formatPrice,
} from "./format.ts";
import { computeYDomain, projectY, type LineSegment, type YDomain } from "./indicators.ts";
import type { ChartBar } from "./stockParsers.ts";

const MINUTE_MS = 60_000;
const DAY_MS = 24 * 60 * MINUTE_MS;
const ISTANBUL_OFFSET_MS = 3 * 60 * MINUTE_MS;

const MIN_SLOT = 4.5;
const MIN_CANDLES = 20;
const MAX_CANDLES = 90;
const MAX_BODY_WIDTH = 14;

export interface Candle {
  /** Time of the first and last bar inside the candle. */
  startTime: number;
  endTime: number;
  barCount: number;
  /** The first bar's open; null when that bar has none. */
  open: number | null;
  /** Null when any bar inside lacks it: the extreme of the rest could be wrong. */
  high: number | null;
  low: number | null;
  close: number;
  /** Null when any bar inside lacks it: a partial sum would read as a quiet spell. */
  volume: number | null;
}

export interface CompleteCandle extends Candle {
  open: number;
  high: number;
  low: number;
}

export function isComplete(candle: Candle): candle is CompleteCandle {
  return candle.open !== null && candle.high !== null && candle.low !== null;
}

/** A flat candle counts as rising, as on the website. */
export function isRising(candle: CompleteCandle): boolean {
  return candle.close >= candle.open;
}

// ---------------------------------------------------------------------------
// Aggregation
// ---------------------------------------------------------------------------

/** One candle from consecutive bars, or null when there are none. */
export function aggregateBars(bars: readonly ChartBar[]): Candle | null {
  if (bars.length === 0) return null;
  const first = bars[0];
  const last = bars[bars.length - 1];
  let high: number | null = -Infinity;
  let low: number | null = Infinity;
  let volume: number | null = 0;
  for (const bar of bars) {
    // A feed glitch can report an open or close outside the bar's own range.
    const open = bar.open ?? bar.close;
    high = high === null || bar.high === null ? null : Math.max(high, bar.high, bar.close, open);
    low = low === null || bar.low === null ? null : Math.min(low, bar.low, bar.close, open);
    volume = volume === null || bar.volume === null || bar.volume < 0 ? null : volume + bar.volume;
  }
  return {
    startTime: first.time,
    endTime: last.time,
    barCount: bars.length,
    open: first.open,
    high,
    low,
    close: last.close,
    volume,
  };
}

export type BarUnit = { kind: "intraday"; minutes: number } | { kind: "day" | "week" | "month" };

/** Bar length from the median spacing, so weekends and holidays do not skew it. */
export function detectBarUnit(bars: readonly ChartBar[]): BarUnit {
  const gaps: number[] = [];
  for (let i = 1; i < bars.length; i += 1) gaps.push(bars[i].time - bars[i - 1].time);
  if (gaps.length === 0) return { kind: "day" };
  gaps.sort((a, b) => a - b);
  const median = gaps[Math.floor((gaps.length - 1) / 2)];
  if (median >= 25 * DAY_MS) return { kind: "month" };
  if (median >= 5 * DAY_MS) return { kind: "week" };
  if (median >= 20 * 60 * MINUTE_MS) return { kind: "day" };
  return { kind: "intraday", minutes: Math.max(1, Math.round(median / MINUTE_MS)) };
}

function splitByIstanbulDay(bars: readonly ChartBar[]): ChartBar[][] {
  const days: ChartBar[][] = [];
  let currentDay: number | null = null;
  for (const bar of bars) {
    const day = Math.floor((bar.time + ISTANBUL_OFFSET_MS) / DAY_MS);
    if (day !== currentDay) {
      days.push([]);
      currentDay = day;
    }
    days[days.length - 1].push(bar);
  }
  return days;
}

export interface CandleSet {
  candles: Candle[];
  /** Bars per candle; only the first candle of a run can hold fewer. */
  barsPerCandle: number;
  unit: BarUnit;
}

/**
 * Groups ascending bars into at most `maxCandles` equal buckets. Intraday candles
 * never span two sessions. Buckets are counted back from the newest bar, so the
 * short one is the oldest and the latest volume does not look like a drop.
 */
export function buildCandles(bars: readonly ChartBar[], maxCandles: number): CandleSet {
  const limit = Math.max(1, Math.floor(maxCandles));
  const unit = detectBarUnit(bars);
  const days = unit.kind === "intraday" ? splitByIstanbulDay(bars) : [];
  const groups: ReadonlyArray<readonly ChartBar[]> = days.length > 0 && days.length <= limit ? days : [bars];

  let size = Math.max(1, Math.ceil(bars.length / limit));
  while (groups.reduce((sum, group) => sum + Math.ceil(group.length / size), 0) > limit) size += 1;

  const candles: Candle[] = [];
  for (const group of groups) {
    const firstEnd = group.length % size || size;
    for (let end = firstEnd; end <= group.length; end += size) {
      const candle = aggregateBars(group.slice(Math.max(0, end - size), end));
      if (candle) candles.push(candle);
    }
  }
  return { candles, barsPerCandle: size, unit };
}

/** How many candles fit without the bodies running into each other. */
export function maxCandlesForWidth(width: number): number {
  return Math.max(MIN_CANDLES, Math.min(MAX_CANDLES, Math.floor(width / MIN_SLOT)));
}

// ---------------------------------------------------------------------------
// Geometry
// ---------------------------------------------------------------------------

export function candleDomain(candles: readonly Candle[]): YDomain | null {
  return computeYDomain([candles.map((c) => c.close), ...candles.filter(isComplete).map((c) => [c.open, c.high, c.low])]);
}

/** Candles sit in the middle of equal slots, so the first and last are not cut off. */
export function candleCenterX(index: number, count: number, width: number): number {
  return ((index + 0.5) * width) / Math.max(1, count);
}

export function candleIndexAt(x: number, count: number, width: number): number | null {
  if (count <= 0 || width <= 0 || !Number.isFinite(x)) return null;
  return Math.max(0, Math.min(count - 1, Math.floor((x / width) * count)));
}

export function candleBodyWidth(count: number, width: number): number {
  return Math.max(1.5, Math.min(MAX_BODY_WIDTH, (width / Math.max(1, count)) * 0.68));
}

export interface CandleShape {
  index: number;
  centerX: number;
  wickTop: number;
  wickHeight: number;
  bodyTop: number;
  bodyHeight: number;
  rising: boolean;
}

/** Shapes of the candles whose four prices are known; the others get the close line. */
export function buildCandleShapes(
  candles: readonly Candle[],
  domain: YDomain,
  width: number,
  height: number,
): CandleShape[] {
  const shapes: CandleShape[] = [];
  if (width <= 0 || height <= 0) return shapes;
  candles.forEach((candle, index) => {
    if (!isComplete(candle)) return;
    const wickTop = projectY(candle.high, domain, height);
    const bodyTop = projectY(Math.max(candle.open, candle.close), domain, height);
    const bodyBottom = projectY(Math.min(candle.open, candle.close), domain, height);
    // An unchanged price still needs a visible 1pt body.
    const bodyHeight = Math.max(1, bodyBottom - bodyTop);
    shapes.push({
      index,
      centerX: candleCenterX(index, candles.length, width),
      wickTop,
      wickHeight: Math.max(1, projectY(candle.low, domain, height) - wickTop),
      bodyTop: Math.min(height - bodyHeight, bodyTop),
      bodyHeight,
      rising: isRising(candle),
    });
  });
  return shapes;
}

/** Close line through every candle that cannot be drawn, joined to its neighbours. */
export function buildCloseLine(
  candles: readonly Candle[],
  domain: YDomain,
  width: number,
  height: number,
  strokeWidth = 2,
): LineSegment[] {
  const segments: LineSegment[] = [];
  if (width <= 0 || height <= 0) return segments;
  for (let i = 1; i < candles.length; i += 1) {
    if (isComplete(candles[i - 1]) && isComplete(candles[i])) continue;
    const x1 = candleCenterX(i - 1, candles.length, width);
    const x2 = candleCenterX(i, candles.length, width);
    const y1 = projectY(candles[i - 1].close, domain, height);
    const y2 = projectY(candles[i].close, domain, height);
    const length = Math.hypot(x2 - x1, y2 - y1);
    segments.push({
      key: String(i),
      left: (x1 + x2) / 2 - length / 2,
      top: (y1 + y2) / 2 - strokeWidth / 2,
      width: length + 0.5,
      angleRad: Math.atan2(y2 - y1, x2 - x1),
    });
  }
  return segments;
}

/** Highest known volume; null when no candle has one. */
export function maxVolume(candles: readonly Candle[]): number | null {
  const known = candles.map((c) => c.volume).filter((v): v is number => v !== null);
  return known.length > 0 ? Math.max(...known) : null;
}

/** Bar height of a volume; a small traded volume stays visible, none draws nothing. */
export function volumeBarHeight(volume: number | null, max: number | null, height: number): number {
  if (volume === null || max === null || volume <= 0 || max <= 0) return 0;
  return Math.max(1, (volume / max) * height);
}

// ---------------------------------------------------------------------------
// Wording
// ---------------------------------------------------------------------------

/** Early split-adjusted prices are a few kuruş, where two decimals would read as 0. */
export function priceDecimals(value: number): number {
  return value > 0 && value < 1 ? 4 : 2;
}

export function formatCandlePrice(value: number | null): string {
  return value === null ? EMPTY_VALUE : formatNumber(value, priceDecimals(value));
}

function formatMonth(time: number): string {
  return new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", month: "short", year: "numeric" }).format(
    new Date(time),
  );
}

/** Date readout of one candle: a single date, or the range it covers. */
export function candleDateLabel(candle: Candle, unit: BarUnit): string {
  if (unit.kind === "intraday") return formatIstanbulDateTime(candle.startTime);
  const format = unit.kind === "month" ? formatMonth : formatIstanbulDate;
  const start = format(candle.startTime);
  const end = format(candle.endTime);
  const single = start === end;
  const label = single ? start : `${start} – ${end}`;
  // Weekly bars carry the date their week starts on.
  return unit.kind === "week" ? `${label} ${single ? "haftası" : "haftaları"}` : label;
}

/** Start, middle and end labels under the chart. */
export function candleAxisLabels(candles: readonly Candle[], unit: BarUnit): [string, string, string] {
  if (candles.length === 0) return ["", "", ""];
  const start = candles[0].startTime;
  const middle = candles[Math.floor(candles.length / 2)].startTime;
  const end = candles[candles.length - 1].endTime;
  const oneSession = formatIstanbulDate(start) === formatIstanbulDate(end);
  const format =
    unit.kind === "month"
      ? formatMonth
      : unit.kind !== "intraday"
        ? formatIstanbulDate
        : oneSession
          ? formatIstanbulTime
          : formatIstanbulShortDate;
  return [format(start), format(middle), format(end)];
}

/** Length of one candle in words: "4 işlem günü", "10 dakika", "5 hafta". */
export function candleSpanLabel(barsPerCandle: number, unit: BarUnit): string {
  if (unit.kind === "intraday") {
    const minutes = barsPerCandle * unit.minutes;
    return minutes % 60 === 0 ? `${minutes / 60} saat` : `${minutes} dakika`;
  }
  if (unit.kind === "day") return `${barsPerCandle} işlem günü`;
  return unit.kind === "week" ? `${barsPerCandle} hafta` : `${barsPerCandle} ay`;
}

/** What the chart could not draw, in the user's words. */
export function candleNotes(candles: readonly Candle[]): string[] {
  if (candles.length === 0) return [];
  const notes: string[] = [];
  const complete = candles.filter(isComplete).length;
  if (complete === 0) {
    notes.push("Açılış, en yüksek veya en düşük fiyat verisi eksik; yalnızca kapanış çizgisi gösteriliyor.");
  } else if (complete < candles.length) {
    notes.push("Açılış, en yüksek veya en düşük fiyatı eksik olan bölümlerde yalnızca kapanış çizgisi var.");
  }
  const withVolume = candles.filter((c) => c.volume !== null).length;
  if (withVolume === 0) notes.push("Hacim verisi yok.");
  else if (withVolume < candles.length) notes.push("Bazı bölümlerde hacim verisi eksik.");
  return notes;
}

/** Screen readers spell "Mn" and "Mr" out letter by letter. */
function spokenCount(value: number): string {
  return formatCompactCount(value)
    .replace(/ Mr$/, " milyar")
    .replace(/ Mn$/, " milyon");
}

/** VoiceOver summary of the whole chart. */
export function describeCandles({ candles, barsPerCandle, unit }: CandleSet): string {
  if (candles.length === 0) return "Mum grafiği, veri yok";
  const spoken = (value: number) => formatPrice(value, priceDecimals(value));
  const complete = candles.filter(isComplete);
  const first = candles[0];
  const last = candles[candles.length - 1];
  const [start, , end] = candleAxisLabels(candles, unit);
  const parts = [`${complete.length > 0 ? "Mum" : "Kapanış"} grafiği, ${start} – ${end}`];

  parts.push(`${complete.length > 0 ? "Mum" : "Nokta"} başına ${candleSpanLabel(barsPerCandle, unit)}`);
  parts.push(
    first.open !== null
      ? `İlk açılış ${spoken(first.open)}, son kapanış ${spoken(last.close)}`
      : `İlk kapanış ${spoken(first.close)}, son kapanış ${spoken(last.close)}`,
  );
  if (complete.length === candles.length) {
    const high = Math.max(...complete.map((c) => c.high));
    const low = Math.min(...complete.map((c) => c.low));
    parts.push(`En yüksek ${spoken(high)}, en düşük ${spoken(low)}`);
  } else {
    const closes = candles.map((c) => c.close);
    parts.push(`En yüksek kapanış ${spoken(Math.max(...closes))}, en düşük kapanış ${spoken(Math.min(...closes))}`);
  }
  if (complete.length > 0) {
    const flat = complete.filter((c) => c.close === c.open).length;
    const falling = complete.filter((c) => c.close < c.open).length;
    const counts = [`${complete.length - flat - falling} yükselen`, `${falling} düşen`];
    if (flat > 0) counts.push(`${flat} değişmeyen`);
    parts.push(`${counts.join(", ")} mum`);
  }
  const volumes = candles.map((c) => c.volume);
  if (volumes.every((v): v is number => v !== null)) {
    parts.push(`Toplam hacim ${spokenCount(volumes.reduce((sum, v) => sum + v, 0))} lot`);
  }
  return parts.join(". ");
}
