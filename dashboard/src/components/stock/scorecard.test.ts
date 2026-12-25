import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { buildScorecard, extremeAreas, inflationByMonth, periodMonth, realGrowth, SCORE_AREAS, scoreOnScale } from "./scorecard.ts";
import type { MetricId, Scorecard } from "./scorecard.ts";
import type { RatioSet } from "./types.ts";

const ratioSet = (values: RatioSet["values"], extra: Partial<RatioSet> = {}): RatioSet => ({
  values,
  periods: {},
  mainPeriod: { label: "2026/09", ttm: true },
  previous: {},
  financial: false,
  netDebt: null,
  ...extra,
});
const CPI = { "2026/09": 29.73, "2025/12": 30.89 };
const metric = (card: Scorecard, id: MetricId) => card.areas.flatMap((area) => area.metrics).find((m) => m.id === id)!;
const area = (card: Scorecard, id: string) => card.areas.find((a) => a.id === id)!;

/** THYAO, 2026/09 (recorded from the live site, demo/data). */
const THYAO = ratioSet(
  { roe: 11.87, net_margin: 9.42, revenue_growth_yoy: 40.86, net_income_growth_yoy: 11.27, current_ratio: 0.97, debt_to_equity: 1.28, net_debt_ebitda: 3.85, ebitda_margin: 14.53 },
  { previous: { roe: 14.44, net_margin: 11.93 }, netDebt: 697273000000 },
);

describe("scorecard scale", () => {
  test("cut-offs are inclusive, in both directions", () => {
    const higher = { direction: "higher", thresholds: [30, 20, 10, 0] } as const;
    assert.deepEqual([30, 29.9, 20, 10, 0, -0.1].map((v) => scoreOnScale(v, higher)), [5, 4, 4, 3, 2, 1]);
    const lower = { direction: "lower", thresholds: [8, 12, 18, 25] } as const;
    assert.deepEqual([8, 8.1, 12, 18, 25, 25.1].map((v) => scoreOnScale(v, lower)), [5, 4, 4, 3, 2, 1]);
  });

  test("every scale runs from best to worst", () => {
    for (const { metrics } of SCORE_AREAS) {
      for (const { id, direction, thresholds } of metrics) {
        const sorted = [...thresholds].sort((a, b) => (direction === "higher" ? b - a : a - b));
        assert.deepEqual([...thresholds], sorted, id);
      }
    }
  });
});

describe("growth after inflation", () => {
  test("a nominal rise below inflation is a fall", () => {
    assert.ok(Math.abs(realGrowth(40.86, 29.73) - 8.58) < 0.01);
    const card = buildScorecard({ ratios: THYAO, marketPe: 3.94, marketPb: 0.39, inflation: CPI });
    assert.equal(metric(card, "revGrowth").score, 3);
    assert.equal(metric(card, "niGrowth").value, 11.27);
    assert.ok(metric(card, "niGrowth").real! < -14);
    assert.equal(metric(card, "niGrowth").score, 1);
    assert.deepEqual(card.inflation, { month: "2026/09", rate: 29.73 });
  });

  test("compares with the CPI of the figure's own period", () => {
    const card = buildScorecard({
      ratios: ratioSet({ net_income_growth_yoy: 30 }, { periods: { net_income_growth_yoy: { label: "2025", ttm: false } } }),
      inflation: CPI,
    });
    assert.equal(card.inflation?.month, "2025/12");
    assert.equal(metric(card, "niGrowth").score, 2);
  });

  test("without a CPI figure growth is shown but not scored", () => {
    const card = buildScorecard({ ratios: THYAO, inflation: {} });
    assert.equal(metric(card, "revGrowth").value, 40.86);
    assert.equal(metric(card, "revGrowth").score, null);
    assert.equal(metric(card, "revGrowth").note, "noInflation");
    assert.equal(area(card, "growth").score, null);
  });

  test("last year's loss leaves no growth rate, and the card says which way it went", () => {
    const from = (net_margin: number) =>
      metric(buildScorecard({ ratios: ratioSet({ net_margin }, { previous: { net_margin: -3 } }), inflation: CPI }), "niGrowth");
    assert.deepEqual([from(4).note, from(4).score], ["turnedProfit", null]);
    assert.deepEqual([from(-4).note, from(-4).score], ["stillLoss", null]);
  });

  test("CPI rows and period labels", () => {
    assert.deepEqual(inflationByMonth([{ YearMonth: "09-2026", YearlyInflation: 29.73 }, { YearMonth: "bad", YearlyInflation: 1 }, { YearMonth: "08-2026", YearlyInflation: null }]), { "2026/09": 29.73 });
    assert.equal(periodMonth({ label: "2025", ttm: false }), "2025/12");
    assert.equal(periodMonth({ label: "2026/09", ttm: true }), "2026/09");
    assert.equal(periodMonth(null), null);
  });
});

describe("weak figures the ratios leave out still count", () => {
  test("a loss scores 1 on P/E even when no P/E is published", () => {
    const card = buildScorecard({ ratios: ratioSet({ net_margin: -4, pb_ratio: 0.8 }) });
    assert.deepEqual([metric(card, "pe").score, metric(card, "pe").note, metric(card, "pe").value], [1, "loss", null]);
    assert.equal(area(card, "valuation").score, 3);
    const stale = buildScorecard({ ratios: ratioSet({ net_margin: -4, pe_ratio: 3.77 }) });
    assert.equal(metric(stale, "pe").note, "loss");
  });

  test("negative equity scores 1 on P/B and debt/equity", () => {
    const card = buildScorecard({ ratios: ratioSet({ current_ratio: 0.6 }), marketPb: -0.8 });
    assert.deepEqual([metric(card, "pb").score, metric(card, "de").score, metric(card, "de").note], [1, 1, "negativeEquity"]);
  });

  test("negative EBITDA: 1 with net debt, 5 with net cash, no score when debt is unknown", () => {
    const score = (netDebt: number | null) => metric(buildScorecard({ ratios: ratioSet({ ebitda_margin: -2 }, { netDebt }) }), "nde");
    assert.deepEqual([score(10).score, score(10).note], [1, "negativeEbitda"]);
    assert.deepEqual([score(-10).score, score(-10).note], [5, "netCash"]);
    assert.equal(score(null).score, null);
  });
});

describe("overall score", () => {
  test("is the mean of the areas and names the best and the worst", () => {
    const card = buildScorecard({ ratios: THYAO, marketPe: 3.94, marketPb: 0.39, inflation: CPI });
    assert.deepEqual(card.areas.map((a) => a.score), [3.5, 2, 7 / 3, 5]);
    assert.ok(Math.abs(card.overall! - (3.5 + 2 + 7 / 3 + 5) / 4) < 1e-9);
    const extremes = extremeAreas(card)!;
    assert.deepEqual([extremes.best.map((a) => a.id), extremes.worst.map((a) => a.id)], [["valuation"], ["growth"]]);
    assert.equal(metric(card, "roe").previous, 14.44);
  });

  test("a bank is scored on the figures banks have", () => {
    const card = buildScorecard({
      ratios: ratioSet({ roe: 28.23, net_income_growth_yoy: 20.36 }, { financial: true, mainPeriod: { label: "2025", ttm: false } }),
      marketPe: 4.97,
      marketPb: 1.18,
      inflation: CPI,
    });
    assert.deepEqual(card.areas.map((a) => a.metrics.map((m) => m.id)), [["roe"], ["niGrowth"], [], ["pe", "pb"]]);
    assert.equal(card.scoredAreas, 3);
    assert.ok(card.overall != null);
  });

  test("fewer than three areas give no overall score", () => {
    const card = buildScorecard({ ratios: null, marketPe: 10, marketPb: 1 });
    assert.deepEqual([card.scoredAreas, card.overall], [1, null]);
    assert.equal(buildScorecard({ ratios: null }).scoredAreas, 0);
  });
});
