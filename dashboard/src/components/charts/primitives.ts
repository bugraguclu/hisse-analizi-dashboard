/*
 * Series primitives drawn into the price pane of FinancialChart: the fill
 * between two band lines, session separators on multi-day intraday charts and
 * the event badges on the time axis. Pattern after the Apache-2.0 plugin
 * examples of TradingView Lightweight Charts™ (bands-indicator, vertical-line).
 */

import type {
  IChartApi,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  Logical,
  PrimitiveHoveredItem,
  PrimitivePaneViewZOrder,
  SeriesAttachedParameter,
  SeriesType,
  Time,
} from "lightweight-charts";
import type { IndicatorSeries } from "./indicators";
import type { ChartEventKind } from "./types";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

interface Attached {
  chart: IChartApi;
  series: ISeriesApi<SeriesType>;
  requestUpdate: () => void;
}

/** Bars [first, last] around the visible logical range, one bar of slack on each side. */
function visibleIndices(chart: IChartApi, count: number): [number, number] | null {
  const range = chart.timeScale().getVisibleLogicalRange();
  if (!range || count === 0) return null;
  const first = Math.max(0, Math.floor(range.from) - 1);
  const last = Math.min(count - 1, Math.ceil(range.to) + 1);
  return first <= last ? [first, last] : null;
}

abstract class BasePrimitive implements ISeriesPrimitive<Time> {
  protected host: Attached | null = null;
  private readonly views: readonly IPrimitivePaneView[];

  constructor(zOrder: PrimitivePaneViewZOrder) {
    const renderer: IPrimitivePaneRenderer = {
      draw: (target) => {
        if (zOrder !== "bottom") this.render(target);
      },
      drawBackground: (target) => {
        if (zOrder === "bottom") this.render(target);
      },
    };
    this.views = [{ zOrder: () => zOrder, renderer: () => renderer }];
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.host = { chart: param.chart as IChartApi, series: param.series, requestUpdate: param.requestUpdate };
  }

  detached(): void {
    this.host = null;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }

  protected update(): void {
    this.host?.requestUpdate();
  }

  protected abstract render(target: Target): void;
}

// ---------------------------------------------------------------------------
// Band fill
// ---------------------------------------------------------------------------

/** Translucent area between two lines (Bollinger bands), under the series. */
export class BandFillPrimitive extends BasePrimitive {
  constructor(
    private readonly upper: IndicatorSeries,
    private readonly lower: IndicatorSeries,
    private readonly color: string,
  ) {
    super("bottom");
  }

  protected render(target: Target): void {
    const host = this.host;
    if (!host) return;
    const span = visibleIndices(host.chart, this.upper.length);
    if (!span) return;
    const timeScale = host.chart.timeScale();
    target.useMediaCoordinateSpace(({ context }) => {
      context.fillStyle = this.color;
      let run: Array<[number, number, number]> = [];
      const flush = () => {
        if (run.length > 1) {
          context.beginPath();
          run.forEach(([x, top], i) => (i === 0 ? context.moveTo(x, top) : context.lineTo(x, top)));
          for (let i = run.length - 1; i >= 0; i -= 1) context.lineTo(run[i][0], run[i][2]);
          context.closePath();
          context.fill();
        }
        run = [];
      };
      for (let i = span[0]; i <= span[1]; i += 1) {
        const hi = this.upper[i];
        const lo = this.lower[i];
        const x = timeScale.logicalToCoordinate(i as Logical);
        const top = hi === null ? null : host.series.priceToCoordinate(hi);
        const bottom = lo === null ? null : host.series.priceToCoordinate(lo);
        if (x === null || top === null || bottom === null) {
          flush();
          continue;
        }
        run.push([x, top, bottom]);
      }
      flush();
    });
  }
}

// ---------------------------------------------------------------------------
// Session breaks
// ---------------------------------------------------------------------------

/** Faint vertical rule between trading days of a multi-day intraday chart (5G). */
export class SessionBreaksPrimitive extends BasePrimitive {
  constructor(
    /** Indices of the first bar of every session after the first. */
    private readonly starts: readonly number[],
    private readonly color: string,
  ) {
    super("bottom");
  }

  protected render(target: Target): void {
    const host = this.host;
    if (!host || this.starts.length === 0) return;
    const timeScale = host.chart.timeScale();
    target.useBitmapCoordinateSpace(({ context, bitmapSize, horizontalPixelRatio, verticalPixelRatio }) => {
      context.strokeStyle = this.color;
      context.lineWidth = Math.max(1, Math.floor(horizontalPixelRatio));
      context.setLineDash([3 * verticalPixelRatio, 3 * verticalPixelRatio]);
      for (const index of this.starts) {
        const a = timeScale.logicalToCoordinate((index - 1) as Logical);
        const b = timeScale.logicalToCoordinate(index as Logical);
        if (a === null || b === null) continue;
        const x = Math.round(((a + b) / 2) * horizontalPixelRatio) + 0.5;
        if (x < 0 || x > bitmapSize.width) continue;
        context.beginPath();
        context.moveTo(x, 0);
        context.lineTo(x, bitmapSize.height);
        context.stroke();
      }
      context.setLineDash([]);
    });
  }
}

// ---------------------------------------------------------------------------
// Event badges
// ---------------------------------------------------------------------------

export interface EventBadge {
  id: string;
  kind: ChartEventKind;
  /** Bar index the event falls on. */
  index: number;
  letter: string;
  color: string;
  /** An expected event in the future space, drawn with a dashed ring. */
  upcoming?: boolean;
}

export interface EventBadgeStyle {
  card: string;
  font: string;
  /** Badges sit in their own strip at the bottom of the pane (under the volume), with a hairline on top. */
  lane?: { height: number; color: string };
}

const BADGE_RADIUS = 8;
const BADGE_GAP = 2;
/** Badges at one place beyond this collapse into a "+n" badge. */
const BADGE_STACK = 3;
const HIT_SLOP = 3;

interface PlacedBadge {
  badge: EventBadge;
  x: number;
  y: number;
  label: string;
  /** Ids of every event the badge stands for. */
  members: string[];
}

/**
 * Small lettered discs along the bottom of the price pane (dividend, report,
 * capital, disclosure), stacked per bar. Hit-testable: the chart reports the
 * hovered badge as `hoveredInfo.objectId` = "event:<id>".
 */
export class EventBadgesPrimitive extends BasePrimitive {
  private badges: readonly EventBadge[] = [];
  private placed: PlacedBadge[] = [];
  private active: string | null = null;

  constructor(private style: EventBadgeStyle) {
    super("top");
  }

  setBadges(badges: readonly EventBadge[]): void {
    this.badges = badges;
    this.update();
  }

  setActive(id: string | null): void {
    if (this.active === id) return;
    this.active = id;
    this.update();
  }

  /** Centre of a badge in media coordinates of the pane (tooltip anchor). */
  positionOf(id: string): { x: number; y: number } | null {
    const hit = this.placed.find((placed) => placed.badge.id === id);
    return hit ? { x: hit.x, y: hit.y } : null;
  }

  /** Ids of the events stacked on the badge (a "+n" badge stands for those that do not fit). */
  groupOf(id: string): string[] {
    const hit = this.placed.find((placed) => placed.badge.id === id);
    if (!hit) return [];
    return hit.members;
  }

  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    for (const placed of this.placed) {
      if (Math.hypot(placed.x - x, placed.y - y) <= BADGE_RADIUS + HIT_SLOP) {
        return { externalId: `event:${placed.badge.id}`, zOrder: "top", cursorStyle: "pointer", itemType: "marker", hitTestPriority: 2 };
      }
    }
    return null;
  }

  protected render(target: Target): void {
    const host = this.host;
    this.placed = [];
    if (!host || this.badges.length === 0) return;
    const timeScale = host.chart.timeScale();
    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      const byIndex = new Map<number, EventBadge[]>();
      for (const badge of this.badges) {
        const list = byIndex.get(badge.index);
        if (list) list.push(badge);
        else byIndex.set(badge.index, [badge]);
      }
      const lane = this.style.lane;
      const baseY = lane ? mediaSize.height - lane.height / 2 : mediaSize.height - BADGE_RADIUS - 4;
      if (lane) {
        context.fillStyle = lane.color;
        context.fillRect(0, Math.round(mediaSize.height - lane.height) - 0.5, mediaSize.width, 1);
      }
      const step = 2 * BADGE_RADIUS + BADGE_GAP;
      // In the lane the badges run sideways (the strip is one badge tall): bars closer than one badge
      // share a place, and each place stops where the next one starts.
      const places: { x: number; list: EventBadge[] }[] = [];
      for (const [index, list] of [...byIndex].sort(([left], [right]) => left - right)) {
        const x = timeScale.logicalToCoordinate(index as Logical);
        if (x === null) continue;
        const last = places.at(-1);
        if (lane && last && x - last.x < step) last.list.push(...list);
        else places.push({ x, list: [...list] });
      }
      places.forEach(({ x, list }, place) => {
        if (x < -BADGE_STACK * step || x > mediaSize.width + BADGE_RADIUS) return;
        const next = lane ? places[place + 1] : undefined;
        const room = next ? Math.max(1, Math.min(BADGE_STACK, Math.floor((next.x - x) / step))) : BADGE_STACK;
        const at = (i: number) => (lane ? { x: x + i * step, y: baseY } : { x, y: baseY - i * step });
        const shown = list.length > room ? list.slice(0, room - 1) : list;
        shown.forEach((badge, i) => this.placed.push({ badge, ...at(i), label: badge.letter, members: [badge.id] }));
        const rest = list.slice(shown.length);
        if (rest.length > 0) {
          this.placed.push({ badge: rest[0], ...at(shown.length), label: `+${rest.length}`, members: rest.map((badge) => badge.id) });
        }
      });
      context.textAlign = "center";
      context.textBaseline = "middle";
      for (const placed of this.placed) {
        const active = placed.badge.id === this.active;
        // A disc; "+11" needs a little more width.
        const half = BADGE_RADIUS + 3 * Math.max(0, placed.label.length - 2);
        context.beginPath();
        context.roundRect(placed.x - half, placed.y - BADGE_RADIUS, 2 * half, 2 * BADGE_RADIUS, BADGE_RADIUS);
        context.fillStyle = active ? placed.badge.color : this.style.card;
        context.fill();
        context.lineWidth = active ? 1.5 : 1.25;
        context.strokeStyle = placed.badge.color;
        if (placed.badge.upcoming) context.setLineDash([2, 2]);
        context.stroke();
        context.setLineDash([]);
        context.fillStyle = active ? this.style.card : placed.badge.color;
        context.font = `600 11px ${this.style.font}`;
        context.fillText(placed.label, placed.x, placed.y + 0.5);
      }
    });
  }
}

// ---------------------------------------------------------------------------
// Analyst price-target fan in the future space
// ---------------------------------------------------------------------------

export interface TargetFan {
  /** Logical index of the last real bar (fan origin) and of the fan's end (last future slot). */
  from: number;
  to: number;
  last: number;
  low: number;
  mean: number;
  high: number;
  labels: { low: string; mean: string; high: string; title: string };
  colors: { fill: string; line: string; mean: string; text: string; muted: string; card: string };
  font: string;
}

/** Room kept free at the right edge of the plot for price-line titles, px. */
const FAN_TITLE_ROOM = 100;
/** Narrower than this the fan is not worth drawing (a short future space on a crowded chart), px. */
const FAN_MIN_WIDTH = 24;

/** Yahoo/TradingView-style projection: dashed lines from the last close to the low, mean and high target. */
export class TargetFanPrimitive extends BasePrimitive {
  constructor(private readonly fan: TargetFan) {
    super("top");
  }

  protected render(target: Target): void {
    const host = this.host;
    if (!host) return;
    const fan = this.fan;
    const timeScale = host.chart.timeScale();
    const x0 = timeScale.logicalToCoordinate(fan.from as Logical);
    const end = timeScale.logicalToCoordinate(fan.to as Logical);
    const y0 = host.series.priceToCoordinate(fan.last);
    const yHigh = host.series.priceToCoordinate(fan.high);
    const yMean = host.series.priceToCoordinate(fan.mean);
    const yLow = host.series.priceToCoordinate(fan.low);
    if (x0 === null || end === null || y0 === null || yHigh === null || yMean === null || yLow === null) return;
    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      // Price-line titles ("Dönem başı", "Maliyetim") sit at the plot's right edge: the fan stops short of them.
      const x1 = Math.min(end, mediaSize.width - FAN_TITLE_ROOM);
      if (x1 - x0 < FAN_MIN_WIDTH) return;
      context.save();
      // Cone
      context.beginPath();
      context.moveTo(x0, y0);
      context.lineTo(x1, yHigh);
      context.lineTo(x1, yLow);
      context.closePath();
      context.fillStyle = fan.colors.fill;
      context.fill();
      // Rays
      const ray = (y: number, color: string, width: number) => {
        context.beginPath();
        context.moveTo(x0, y0);
        context.lineTo(x1, y);
        context.strokeStyle = color;
        context.lineWidth = width;
        context.setLineDash([4, 3]);
        context.stroke();
      };
      ray(yHigh, fan.colors.line, 1);
      ray(yLow, fan.colors.line, 1);
      ray(yMean, fan.colors.mean, 1.5);
      context.setLineDash([]);
      // End dots; a target off the plot (the scale keeps the price's room) is named at the edge it leaves by.
      const inPlot = (y: number) => y >= 0 && y <= mediaSize.height;
      for (const [y, color] of [
        [yHigh, fan.colors.line],
        [yMean, fan.colors.mean],
        [yLow, fan.colors.line],
      ] as const) {
        if (!inPlot(y)) continue;
        context.beginPath();
        context.arc(x1, y, 3, 0, Math.PI * 2);
        context.fillStyle = color;
        context.fill();
        context.lineWidth = 1.5;
        context.strokeStyle = fan.colors.card;
        context.stroke();
      }
      // Labels, right-aligned left of the end dots; nudged apart when they would overlap.
      context.textAlign = "right";
      context.textBaseline = "middle";
      const placed: number[] = [];
      const label = (y: number, name: string, color: string, weight: string) => {
        const text = inPlot(y) ? name : `${name} ${y < 0 ? "↑" : "↓"}`;
        // The title keeps the line above the highest label.
        let ly = Math.min(Math.max(y, 26), mediaSize.height - 10);
        const down = y < mediaSize.height / 2;
        for (let guard = 0; guard < 3 && placed.some((other) => Math.abs(other - ly) < 14); guard += 1) ly += down ? 14 : -14;
        placed.push(ly);
        context.font = `${weight} 11px ${fan.font}`;
        const width = context.measureText(text).width;
        const right = x1 - 8;
        context.fillStyle = fan.colors.card;
        context.globalAlpha = 0.85;
        context.fillRect(right - width - 4, ly - 7, width + 8, 14);
        context.globalAlpha = 1;
        context.fillStyle = color;
        context.fillText(text, right, ly + 0.5);
      };
      // From the side the fan leans to, so labels pushed apart stay in price order.
      const labels = [
        [yHigh, fan.labels.high, fan.colors.text, "500"],
        [yMean, fan.labels.mean, fan.colors.mean, "600"],
        [yLow, fan.labels.low, fan.colors.text, "500"],
      ] as const;
      for (const [y, name, color, weight] of yMean <= y0 ? labels : [...labels].reverse()) label(y, name, color, weight);
      // Title above the cone
      const titleY = Math.max(10, Math.min(...placed) - 15);
      context.font = `500 11px ${fan.font}`;
      context.textAlign = "right";
      const titleWidth = context.measureText(fan.labels.title).width;
      context.fillStyle = fan.colors.card;
      context.globalAlpha = 0.85;
      context.fillRect(x1 - 8 - titleWidth - 4, titleY - 7, titleWidth + 8, 14);
      context.globalAlpha = 1;
      context.fillStyle = fan.colors.muted;
      context.fillText(fan.labels.title, x1 - 8, titleY);
      context.restore();
    });
  }
}
