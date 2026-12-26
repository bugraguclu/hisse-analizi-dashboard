/**
 * Data and view model of the index (/endeks) and sector (/sektor) screens. Groups, medians and
 * sorting come from the website's own modules, so both show the same figures.
 */

import {
  allCanonicalSectorKeys,
  computeGroupMetrics,
  DISCOVERY_INDICES,
  type DiscoveryGroupMetrics,
} from "../../dashboard/src/lib/discovery.ts";
import { sectorLabel } from "../../dashboard/src/lib/sectors.ts";
import {
  defaultDir,
  foldText,
  sectorStats,
  sortRows,
  type Row,
  type SortDir,
} from "../../dashboard/src/components/tarama/model.ts";
import {
  sortSectors,
  type SectorRow,
  type SectorSort,
  type SectorSortKey,
} from "../../dashboard/src/components/discovery/sector-sort.ts";
import type { ChartPeriod, IndexHistoryOut, SnapshotOut } from "../../dashboard/src/types/index.ts";
import { MobileApiError, requestJson } from "./api.ts";
import {
  EMPTY_VALUE,
  formatCompactMoney,
  formatInteger,
  formatNumber,
  formatPercent,
  formatPrice,
  formatSignedPercent,
  MINUS_SIGN,
  parseIsoOrEpoch,
  toFiniteNumber,
} from "./format.ts";
import { parseChartHistory, type ChartBar } from "./stockParsers.ts";

export type { DiscoveryGroupMetrics, Row, SectorRow, SectorSort, SectorSortKey };

// ---------------------------------------------------------------------------
// Index levels
// ---------------------------------------------------------------------------

export interface IndexLevel {
  last: number;
  change: number | null;
  changePct: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  prevClose: number | null;
  /** Epoch ms of the upstream quote. */
  updatedAt: number | null;
}

/** Only codes with a level; a missing code has no value, not zero. */
export type IndexLevels = Partial<Record<string, IndexLevel>>;

function positive(value: unknown): number | null {
  const n = toFiniteNumber(value);
  return n !== null && n > 0 ? n : null;
}

export function parseIndexLevels(resp: SnapshotOut, codes: readonly string[]): IndexLevels {
  const out: IndexLevels = {};
  for (const code of codes) {
    const quote = resp?.snapshot?.[code];
    const last = positive(quote?.last_price);
    if (!quote || last === null) continue;
    out[code] = {
      last,
      change: toFiniteNumber(quote.change),
      changePct: toFiniteNumber(quote.change_percent),
      open: positive(quote.open),
      high: positive(quote.day_high),
      low: positive(quote.day_low),
      prevClose: positive(quote.previous_close),
      updatedAt: parseIsoOrEpoch(quote.updated_at),
    };
  }
  return out;
}

function parseHistoryLevel(info: IndexHistoryOut["info"]): IndexLevel | null {
  const last = positive(info?.last);
  if (!info || last === null) return null;
  const seconds = positive(info.timestamp);
  return {
    last,
    change: toFiniteNumber(info.change),
    changePct: toFiniteNumber(info.change_percent),
    open: positive(info.open),
    high: positive(info.high),
    low: positive(info.low),
    prevClose: positive(info.prev_close),
    updatedAt: seconds === null ? null : seconds * 1000,
  };
}

/** The more recent of two levels: a snapshot saved on the phone must not hide a fresher one. */
export function newerLevel(a: IndexLevel | null | undefined, b: IndexLevel | null | undefined): IndexLevel | null {
  if (!a || !b) return a ?? b ?? null;
  return (b.updatedAt ?? 0) > (a.updatedAt ?? 0) ? b : a;
}

// ---------------------------------------------------------------------------
// Index chart
// ---------------------------------------------------------------------------

type BarInterval = "intraday" | "daily" | "weekly" | "monthly";

export interface IndexHistory {
  interval: BarInterval;
  /** Bar length of an intraday chart. */
  intervalMinutes: number | null;
  bars: ChartBar[];
  /** Last close before the period; null for "max". */
  referenceClose: number | null;
  level: IndexLevel | null;
}

export const INDEX_PERIODS: readonly { id: ChartPeriod; label: string; description: string }[] = [
  { id: "1d", label: "1G", description: "bugün" },
  { id: "5d", label: "5G", description: "5 gün" },
  { id: "1mo", label: "1A", description: "1 ay" },
  { id: "3mo", label: "3A", description: "3 ay" },
  { id: "6mo", label: "6A", description: "6 ay" },
  { id: "ytd", label: "YBB", description: "yıl başından" },
  { id: "1y", label: "1Y", description: "1 yıl" },
  { id: "5y", label: "5Y", description: "5 yıl" },
  { id: "max", label: "Tümü", description: "tüm zamanlar" },
];

function intervalOf(raw: string | null, period: ChartPeriod): Pick<IndexHistory, "interval" | "intervalMinutes"> {
  const value = (raw ?? "").trim().toLowerCase();
  const intraday = /^(\d+)(m|h)$/.exec(value);
  if (intraday) {
    return { interval: "intraday", intervalMinutes: Number(intraday[1]) * (intraday[2] === "h" ? 60 : 1) };
  }
  if (value === "1wk" || value === "1w") return { interval: "weekly", intervalMinutes: null };
  if (value === "1mo") return { interval: "monthly", intervalMinutes: null };
  if (value === "1d") return { interval: "daily", intervalMinutes: null };
  if (period === "1d") return { interval: "intraday", intervalMinutes: 15 };
  if (period === "5d") return { interval: "intraday", intervalMinutes: 30 };
  if (period === "5y") return { interval: "weekly", intervalMinutes: null };
  if (period === "max") return { interval: "monthly", intervalMinutes: null };
  return { interval: "daily", intervalMinutes: null };
}

export function parseIndexHistory(resp: IndexHistoryOut, period: ChartPeriod): IndexHistory {
  const chart = parseChartHistory(resp);
  return {
    ...intervalOf(chart.interval, period),
    bars: chart.bars,
    referenceClose: chart.referenceClose,
    level: parseHistoryLevel(resp?.info),
  };
}

const MINUTE_MS = 60_000;
const DAY_MS = 86_400_000;
/** Türkiye has kept UTC+3 all year since 2016. */
const ISTANBUL_OFFSET_MS = 3 * 60 * MINUTE_MS;

function barContains(history: IndexHistory, bar: ChartBar, at: number): boolean {
  const barWall = bar.time + ISTANBUL_OFFSET_MS;
  const atWall = at + ISTANBUL_OFFSET_MS;
  if (atWall < barWall) return false;
  switch (history.interval) {
    case "intraday":
      return history.intervalMinutes !== null && atWall < barWall + history.intervalMinutes * MINUTE_MS;
    case "daily":
      return Math.floor(atWall / DAY_MS) === Math.floor(barWall / DAY_MS);
    case "weekly":
      return atWall < barWall + 7 * DAY_MS;
    case "monthly":
      return new Date(barWall).toISOString().slice(0, 7) === new Date(atWall).toISOString().slice(0, 7);
  }
}

/**
 * The server keeps bars longer than quotes, so the newest bar can lag the level above the chart.
 * Brings that bar up to the level when the quote belongs to it, as the website does.
 */
export function withLiveLevel(history: IndexHistory, level: IndexLevel | null): IndexHistory {
  const bar = history.bars[history.bars.length - 1];
  if (!bar || !level?.updatedAt || bar.close === level.last || !barContains(history, bar, level.updatedAt)) {
    return history;
  }
  const live: ChartBar = {
    ...bar,
    close: level.last,
    high: bar.high === null ? null : Math.max(bar.high, level.last),
    low: bar.low === null ? null : Math.min(bar.low, level.last),
  };
  return { ...history, bars: [...history.bars.slice(0, -1), live] };
}

export interface IndexChartSummary {
  /** Close the period's change is measured from. */
  base: number;
  baseLabel: string;
  change: number;
  changePct: number;
  figures: ReadonlyArray<{ label: string; value: string }>;
}

/** Change, high and low of the shown period; null without bars. */
export function summarizeIndexChart(
  history: IndexHistory,
  level: IndexLevel | null,
  period: ChartPeriod,
): IndexChartSummary | null {
  const { bars } = history;
  if (bars.length === 0) return null;
  const first = bars[0];
  const last = bars[bars.length - 1];
  const intraday = period === "1d";
  const prevClose = level?.prevClose ?? null;
  const base = (intraday ? prevClose : null) ?? history.referenceClose ?? first.open ?? first.close;
  // A feed glitch can report an open or close outside the bar's own range.
  const high = Math.max(...bars.map((bar) => Math.max(bar.high ?? bar.close, bar.close, bar.high === null ? 0 : (bar.open ?? 0))));
  const low = Math.min(...bars.map((bar) => Math.min(bar.low ?? bar.close, bar.close, bar.low === null ? Infinity : (bar.open ?? Infinity))));
  const change = last.close - base;
  const changePct = (change / base) * 100;
  return {
    base,
    baseLabel: intraday ? "Önceki kapanış" : "Dönem başı",
    // The official daily change wins over one worked out from the bars.
    change: intraday ? (level?.change ?? change) : change,
    changePct: intraday ? (level?.changePct ?? changePct) : changePct,
    figures: intraday
      ? [
          { label: "Açılış", value: formatNumber(level?.open ?? first.open) },
          { label: "Yüksek", value: formatNumber(level?.high ?? high) },
          { label: "Düşük", value: formatNumber(level?.low ?? low) },
          { label: "Önceki kapanış", value: formatNumber(prevClose) },
        ]
      : [
          { label: "Dönem başı", value: formatNumber(base) },
          { label: period === "1y" ? "52H yüksek" : "Dönem yüksek", value: formatNumber(high) },
          { label: period === "1y" ? "52H düşük" : "Dönem düşük", value: formatNumber(low) },
          { label: "Dönem getirisi", value: formatSignedPercent(changePct) },
        ],
  };
}

/** "+104,11" / "−104,11"; index points carry no currency. */
export function formatSignedPoints(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return EMPTY_VALUE;
  const body = formatNumber(Math.abs(value));
  if (body === formatNumber(0)) return body;
  return `${value > 0 ? "+" : MINUS_SIGN}${body}`;
}

const SESSION_FINAL_MINUTES = 18 * 60 + 10;

/**
 * Time shown next to a level. The delayed feed keeps moving its stamp after the session and over
 * the weekend, although prices stopped at 18:10; such stamps read as the last session's 18:10.
 */
export function sessionQuoteTime(at: number | null): number | null {
  if (at === null) return null;
  let wall = at + ISTANBUL_OFFSET_MS;
  for (let weekday = new Date(wall).getUTCDay(); weekday === 0 || weekday === 6; weekday = new Date(wall).getUTCDay()) {
    wall = Math.floor(wall / DAY_MS) * DAY_MS - MINUTE_MS;
  }
  const sessionEnd = Math.floor(wall / DAY_MS) * DAY_MS + SESSION_FINAL_MINUTES * MINUTE_MS;
  return Math.min(wall, sessionEnd) - ISTANBUL_OFFSET_MS;
}

// ---------------------------------------------------------------------------
// Group figures (index constituents, sector companies)
// ---------------------------------------------------------------------------

export const INDEX_CODES: readonly string[] = DISCOVERY_INDICES.map((item) => item.code);

export function indexConstituents(rows: readonly Row[], code: string): Row[] {
  return rows.filter((row) => row.indices?.includes(code));
}

export function sectorCompanies(rows: readonly Row[], sectorKey: string): Row[] {
  return rows.filter((row) => row.kap_sector === sectorKey);
}

/** "62 / 35"; "—" when no company has a daily change. */
export function formatBreadth({ up, down, flat }: DiscoveryGroupMetrics["breadth"]): string {
  return up + down + flat === 0 ? EMPTY_VALUE : `${up} / ${down}`;
}

export interface GroupTile {
  label: string;
  value: string;
}

export function groupTiles(
  metrics: DiscoveryGroupMetrics,
  options: { countLabel: string; second: "pb" | "ev_ebitda" },
): GroupTile[] {
  const { medians } = metrics;
  return [
    { label: options.countLabel, value: formatInteger(metrics.count) },
    { label: "Toplam piyasa değeri", value: formatCompactMoney(metrics.totalMarketCap, "TRY") },
    { label: "Yükselen / düşen", value: formatBreadth(metrics.breadth) },
    { label: "Medyan F/K", value: formatNumber(medians.pe) },
    options.second === "pb"
      ? { label: "Medyan PD/DD", value: formatNumber(medians.pb) }
      : { label: "Medyan FD/FAVÖK", value: formatNumber(medians.ev_ebitda) },
    { label: "Medyan ROE", value: formatPercent(medians.roe, 1) },
  ];
}

/** Figures of every index with a page, from one pass over the universe. */
export function indexGroupMetrics(rows: readonly Row[]): ReadonlyMap<string, DiscoveryGroupMetrics> {
  const map = new Map<string, DiscoveryGroupMetrics>();
  for (const code of INDEX_CODES) {
    const members = indexConstituents(rows, code);
    // The membership list can be missing for a while: unknown, not an index of zero companies.
    if (members.length > 0) map.set(code, computeGroupMetrics(members));
  }
  return map;
}

// ---------------------------------------------------------------------------
// Company list
// ---------------------------------------------------------------------------

export type StockMetricKey = "market_cap" | "pe" | "pb" | "ev_ebitda" | "roe" | "dividend_yield";
export type StockSortKey = "symbol" | "close" | "change_pct" | StockMetricKey;

export interface StockSort {
  key: StockSortKey;
  dir: SortDir;
}

export const DEFAULT_STOCK_SORT: StockSort = { key: "market_cap", dir: "desc" };

export const STOCK_LABELS: Readonly<Record<StockSortKey, string>> = {
  symbol: "Hisse",
  close: "Fiyat",
  change_pct: "Günlük",
  market_cap: "Piyasa değeri",
  pe: "F/K",
  pb: "PD/DD",
  ev_ebitda: "FD/FAVÖK",
  roe: "ROE",
  dividend_yield: "Temettü",
};

const STOCK_METRICS: readonly StockMetricKey[] = ["market_cap", "pe", "pb", "ev_ebitda", "roe", "dividend_yield"];

/** FD/FAVÖK is left out for banks and other financials, and when no company has it. */
export function visibleStockMetrics(rows: readonly Row[], hideEvEbitda: boolean): StockMetricKey[] {
  return STOCK_METRICS.filter(
    (key) => key !== "ev_ebitda" || (!hideEvEbitda && rows.some((row) => row.ev_ebitda !== undefined)),
  );
}

export function formatStockMetric(key: StockMetricKey, value: number | undefined): string {
  switch (key) {
    case "market_cap":
      return formatCompactMoney(value, "TRY");
    case "roe":
      return formatPercent(value, 1);
    case "dividend_yield":
      return formatPercent(value);
    default:
      return formatNumber(value);
  }
}

/** A company's value as listed: a loss maker has no F/K, which is said instead of leaving a gap. */
export function stockMetricText(row: Row, key: StockMetricKey): string {
  const text = formatStockMetric(key, row[key]);
  return text === EMPTY_VALUE && key === "pe" && row.loss ? "Zararda" : text;
}

export function nextStockSort(current: StockSort, key: StockSortKey): StockSort {
  if (current.key === key) return { key, dir: current.dir === "asc" ? "desc" : "asc" };
  return { key, dir: defaultDir(key) };
}

export function listStocks(rows: readonly Row[], query: string, sort: StockSort): Row[] {
  const needle = foldText(query.trim());
  const matching = needle
    ? rows.filter((row) => foldText(row.symbol).includes(needle) || (row.name ? foldText(row.name).includes(needle) : false))
    : rows;
  return sortRows(matching, sort.key, sort.dir);
}

/** Screen reader text of a price and metrics card; "—" is read as missing data. */
export function spoken(parts: ReadonlyArray<string | null | undefined>): string {
  return parts.filter(Boolean).join(", ").split(EMPTY_VALUE).join("veri yok");
}

export function stockSpokenLabel(row: Row, metrics: readonly StockMetricKey[]): string {
  return spoken([
    row.symbol,
    row.name,
    `fiyat ${formatPrice(row.close)}`,
    `günlük ${formatSignedPercent(row.change_pct)}`,
    ...metrics.map((key) => `${STOCK_LABELS[key]} ${stockMetricText(row, key)}`),
  ]);
}

// ---------------------------------------------------------------------------
// Sector list
// ---------------------------------------------------------------------------

export const DEFAULT_SECTOR_SORT: SectorSort = { key: "cap", dir: "desc" };

export const SECTOR_SORT_LABELS: Readonly<Record<SectorSortKey, string>> = {
  label: "Sektör",
  size: "Şirket sayısı",
  cap: "Piyasa değeri",
  pe: "Medyan F/K",
  pb: "Medyan PD/DD",
  roe: "Medyan ROE",
};

/** All 48 KAP sectors; the figures stay null until the company data is there. */
export function sectorHubRows(rows: readonly Row[] | null): SectorRow[] {
  const stats = rows ? sectorStats(rows) : null;
  const caps = new Map<string, number>();
  for (const row of rows ?? []) {
    if (!row.kap_sector || !row.market_cap || !Number.isFinite(row.market_cap)) continue;
    caps.set(row.kap_sector, (caps.get(row.kap_sector) ?? 0) + row.market_cap);
  }
  return allCanonicalSectorKeys().map((key) => {
    const stat = stats?.get(key);
    return {
      key,
      label: sectorLabel(key, "tr"),
      size: stat?.size ?? null,
      cap: caps.get(key) ?? null,
      pe: stat?.medians.pe ?? null,
      pb: stat?.medians.pb ?? null,
      roe: stat?.medians.roe ?? null,
    };
  });
}

export function listSectors(sectors: readonly SectorRow[], query: string, sort: SectorSort): SectorRow[] {
  const needle = foldText(query.trim());
  const matching = needle
    ? sectors.filter((sector) => foldText(sector.label).includes(needle) || sector.key.includes(needle))
    : sectors;
  return sortSectors(matching, sort, "tr");
}

// ---------------------------------------------------------------------------
// Requests
// ---------------------------------------------------------------------------

export const indexApi = {
  async levels(codes: readonly string[], signal?: AbortSignal): Promise<IndexLevels> {
    const symbols = encodeURIComponent(codes.join(","));
    const levels = parseIndexLevels(await requestJson<SnapshotOut>(`/market/snapshot?symbols=${symbols}`, { signal }), codes);
    if (Object.keys(levels).length === 0) {
      throw new MobileApiError(502, "Endeks değerleri şu an alınamıyor.", "upstream_error");
    }
    return levels;
  },

  async history(code: string, period: ChartPeriod, signal?: AbortSignal): Promise<IndexHistory> {
    const resp = await requestJson<IndexHistoryOut>(
      `/market/index/${encodeURIComponent(code)}?period=${encodeURIComponent(period)}`,
      { signal },
    );
    return parseIndexHistory(resp, period);
  },
};
