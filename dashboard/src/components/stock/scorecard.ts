/**
 * Rules of the "Şirket analiz karnesi" (scorecard): four areas, nine figures from
 * the company's statements and its market multiples, each marked 1–5 on a fixed
 * scale. Pure module — type imports only — so it runs under `node --test`.
 *
 * Ported to `mobile/lib/scorecard.ts` and `src/services/assistant/scorecard.py`;
 * their tests compare the scales with this file, so change all three together.
 */
import type { RatioKey, RatioPeriod, RatioSet } from "./types";

export type AreaId = "profitability" | "growth" | "health" | "valuation";
export type MetricId = "roe" | "netMargin" | "revGrowth" | "niGrowth" | "current" | "de" | "nde" | "pe" | "pb";
export type MetricSource = Exclude<RatioKey, "pe_ratio" | "pb_ratio"> | "pe" | "pb";

export interface MetricDef {
  id: MetricId;
  source: MetricSource;
  direction: "higher" | "lower";
  /** Cut-offs for 5, 4, 3 and 2 points (anything worse scores 1). */
  thresholds: readonly [number, number, number, number];
  /** What the scale is applied to: the figure itself, or the growth left after inflation. */
  basis: "value" | "real";
}

export interface AreaDef {
  id: AreaId;
  metrics: readonly MetricDef[];
}

export const SCORE_AREAS: readonly AreaDef[] = [
  {
    id: "profitability",
    metrics: [
      { id: "roe", source: "roe", direction: "higher", thresholds: [30, 20, 10, 0], basis: "value" },
      { id: "netMargin", source: "net_margin", direction: "higher", thresholds: [15, 8, 3, 0], basis: "value" },
    ],
  },
  {
    id: "growth",
    metrics: [
      { id: "revGrowth", source: "revenue_growth_yoy", direction: "higher", thresholds: [20, 10, 0, -10], basis: "real" },
      { id: "niGrowth", source: "net_income_growth_yoy", direction: "higher", thresholds: [20, 10, 0, -10], basis: "real" },
    ],
  },
  {
    id: "health",
    metrics: [
      { id: "current", source: "current_ratio", direction: "higher", thresholds: [2, 1.5, 1, 0.8], basis: "value" },
      { id: "de", source: "debt_to_equity", direction: "lower", thresholds: [0.5, 1, 2, 3], basis: "value" },
      { id: "nde", source: "net_debt_ebitda", direction: "lower", thresholds: [0, 1, 2.5, 4], basis: "value" },
    ],
  },
  {
    id: "valuation",
    metrics: [
      { id: "pe", source: "pe", direction: "lower", thresholds: [8, 12, 18, 25], basis: "value" },
      { id: "pb", source: "pb", direction: "lower", thresholds: [1, 2, 3, 5], basis: "value" },
    ],
  },
];

/** Areas that must be scored before the card shows one overall figure. */
export const MIN_AREAS = 3;

/** Figures that are not computed for banks, insurers and other financial companies. */
const NOT_FOR_FINANCIALS: ReadonlySet<MetricId> = new Set(["netMargin", "revGrowth", "current", "de", "nde"]);

/**
 * Why a figure is missing or scored without one:
 * - `loss`: no P/E, the company lost money (1 point)
 * - `negativeEquity`: liabilities exceed assets (debt/equity and P/B: 1 point)
 * - `negativeEbitda`: operations earn nothing to set the net debt against (1 point)
 * - `netCash`: more cash than financial debt (net debt/EBITDA: 5 points)
 * - `turnedProfit` / `stillLoss`: last year was a loss, so no growth rate exists
 * - `noInflation`: the growth rate is known, the CPI to compare it with is not
 */
export type MetricNote =
  | "loss"
  | "negativeEquity"
  | "negativeEbitda"
  | "netCash"
  | "turnedProfit"
  | "stillLoss"
  | "noInflation";

export interface ScoredMetric extends MetricDef {
  /** The published figure; null when there is none (see `note`). */
  value: number | null;
  /** Growth after inflation, in percent (`basis: "real"` only). */
  real: number | null;
  /** The same figure one year earlier. */
  previous: number | null;
  score: number | null;
  note: MetricNote | null;
}

export interface ScoredArea {
  id: AreaId;
  metrics: ScoredMetric[];
  score: number | null;
}

export interface Scorecard {
  areas: ScoredArea[];
  /** Mean of the scored areas; null when fewer than MIN_AREAS could be scored. */
  overall: number | null;
  scoredAreas: number;
  /** Bank, insurer…: the figures in NOT_FOR_FINANCIALS are left out, not missing. */
  financial: boolean;
  /** Annual CPI change the growth figures were compared with, and its month ("2026/09"). */
  inflation: { month: string; rate: number } | null;
}

/** Annual CPI change by month: { "2026/09": 29.73 }. */
export type InflationByMonth = Readonly<Record<string, number>>;

/** Month a ratio period ends in: "2026/09" → "2026/09", fiscal year "2025" → "2025/12". */
export function periodMonth(period: RatioPeriod | null | undefined): string | null {
  const match = period?.label.match(/^(\d{4})(?:\/(\d{2}))?$/);
  return match ? `${match[1]}/${match[2] ?? "12"}` : null;
}

/** `tufe_history` rows (`YearMonth: "09-2026"`) → annual change by month. */
export function inflationByMonth(rows: ReadonlyArray<{ YearMonth?: string; YearlyInflation?: number | null }> | null | undefined): InflationByMonth {
  const byMonth: Record<string, number> = {};
  for (const row of rows ?? []) {
    const match = row.YearMonth?.match(/^(\d{2})-(\d{4})$/);
    if (match && typeof row.YearlyInflation === "number" && Number.isFinite(row.YearlyInflation)) {
      byMonth[`${match[2]}/${match[1]}`] = row.YearlyInflation;
    }
  }
  return byMonth;
}

/** Growth left after inflation: +40.86 % in a year of 29.73 % inflation → +8.58 %. */
export function realGrowth(nominal: number, inflation: number): number {
  return ((1 + nominal / 100) / (1 + inflation / 100) - 1) * 100;
}

export function scoreOnScale(value: number, def: Pick<MetricDef, "direction" | "thresholds">): number {
  const [s5, s4, s3, s2] = def.thresholds;
  if (def.direction === "higher") return value >= s5 ? 5 : value >= s4 ? 4 : value >= s3 ? 3 : value >= s2 ? 2 : 1;
  return value <= s5 ? 5 : value <= s4 ? 4 : value <= s3 ? 3 : value <= s2 ? 2 : 1;
}

function average(values: readonly number[]): number | null {
  return values.length > 0 ? values.reduce((sum, v) => sum + v, 0) / values.length : null;
}

const finite = (value: number | null | undefined): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

export function buildScorecard(input: {
  ratios: RatioSet | null | undefined;
  /** Market multiples from the quote: consolidated and current, so they win over computed ones. */
  marketPe?: number | null;
  marketPb?: number | null;
  inflation?: InflationByMonth | null;
}): Scorecard {
  const { ratios } = input;
  const values = ratios?.values ?? {};
  const previous = ratios?.previous ?? {};
  const financial = ratios?.financial ?? false;
  const pb = finite(input.marketPb) ?? finite(values.pb_ratio);
  const negativeEquity = pb != null && pb <= 0;
  const isLoss = (set: RatioSet["values"]) => (set.net_margin ?? set.roe ?? 0) < 0;
  // A computed P/E left over from a profitable period does not describe a loss-maker.
  const pe = finite(input.marketPe) ?? (isLoss(values) ? null : finite(values.pe_ratio));
  let usedInflation: Scorecard["inflation"] = null;

  const scoreMetric = (def: MetricDef): ScoredMetric => {
    const of = (parts: Partial<ScoredMetric>): ScoredMetric => ({
      ...def,
      value: null,
      real: null,
      previous: def.source === "pe" || def.source === "pb" ? null : finite(previous[def.source]),
      score: null,
      note: null,
      ...parts,
    });

    if (def.source === "pe") {
      // Data providers publish no P/E for a loss; dropping it would leave a
      // loss-maker's valuation resting on a low P/B alone.
      if ((pe != null && pe <= 0) || (pe == null && isLoss(values))) return of({ score: 1, note: "loss" });
      return of(pe == null ? {} : { value: pe, score: scoreOnScale(pe, def) });
    }
    if (def.source === "pb") {
      if (negativeEquity) return of({ value: pb, score: 1, note: "negativeEquity" });
      return of(pb == null ? {} : { value: pb, score: scoreOnScale(pb, def) });
    }

    const value = finite(values[def.source]);
    if (def.basis === "real") {
      if (value == null) {
        if (def.id === "niGrowth" && isLoss(previous) && (values.net_margin != null || values.roe != null)) {
          return of({ note: isLoss(values) ? "stillLoss" : "turnedProfit" });
        }
        return of({});
      }
      const month = periodMonth(ratios?.periods[def.source] ?? ratios?.mainPeriod);
      const rate = month ? finite(input.inflation?.[month]) : null;
      if (month == null || rate == null) return of({ value, note: "noInflation" });
      usedInflation ??= { month, rate };
      const real = realGrowth(value, rate);
      return of({ value, real, score: scoreOnScale(real, def) });
    }
    if (def.id === "de" && value == null && negativeEquity) return of({ score: 1, note: "negativeEquity" });
    if (def.id === "nde") {
      if (value == null && values.ebitda_margin != null && values.ebitda_margin < 0 && ratios?.netDebt != null) {
        return ratios.netDebt > 0 ? of({ score: 1, note: "negativeEbitda" }) : of({ score: 5, note: "netCash" });
      }
      if (value != null && value <= 0) return of({ value, score: 5, note: "netCash" });
    }
    return of(value == null ? {} : { value, score: scoreOnScale(value, def) });
  };

  const areas = SCORE_AREAS.map((area): ScoredArea => {
    const metrics = area.metrics.filter((def) => !(financial && NOT_FOR_FINANCIALS.has(def.id))).map(scoreMetric);
    return { id: area.id, metrics, score: average(metrics.flatMap((m) => (m.score == null ? [] : [m.score]))) };
  });
  const areaScores = areas.flatMap((area) => (area.score == null ? [] : [area.score]));
  return {
    areas,
    overall: areaScores.length >= MIN_AREAS ? average(areaScores) : null,
    scoredAreas: areaScores.length,
    financial,
    inflation: usedInflation,
  };
}

/** The best and the worst scored area; null when fewer than two are scored or they tie. */
export function extremeAreas(card: Scorecard): { best: ScoredArea[]; worst: ScoredArea[] } | null {
  const scored = card.areas.filter((area): area is ScoredArea & { score: number } => area.score != null);
  if (scored.length < 2) return null;
  const high = Math.max(...scored.map((area) => area.score));
  const low = Math.min(...scored.map((area) => area.score));
  if (high === low) return null;
  return { best: scored.filter((area) => area.score === high), worst: scored.filter((area) => area.score === low) };
}
