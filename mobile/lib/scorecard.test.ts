import assert from "node:assert/strict";
import { describe, test } from "node:test";
import * as web from "../../dashboard/src/components/stock/scorecard.ts";
import * as phone from "./scorecard.ts";
import { mergeRatios } from "./stockParsers.ts";

const CPI = [{ YearMonth: "09-2026", YearlyInflation: 29.73 }, { YearMonth: "12-2025", YearlyInflation: 30.89 }];
const live = (ratios: Record<string, number | null>, extra: object = {}) => ({ as_of: "2026/09", basis: "ttm", template: "industrial", ratios, ...extra });

const CASES: Array<{ name: string; live: unknown; db?: unknown; pe: number | null; pb: number | null }> = [
  {
    name: "THYAO",
    live: live({ roe: 11.87, net_margin: 9.42, revenue_growth_yoy: 40.86, net_income_growth_yoy: 11.27, current_ratio: 0.97, debt_to_equity: 1.28, net_debt_ebitda: 3.85 }),
    db: [{ period: "2026/09", basis: "ttm", roe: 11.87 }, { period: "2025/09", basis: "ttm", roe: 14.44, net_margin: 11.93 }],
    pe: 3.94,
    pb: 0.39,
  },
  {
    name: "bank",
    live: live({ roe: 28.23, net_income_growth_yoy: 20.36 }, { as_of: "2025/12", basis: "annual", template: "bank" }),
    pe: 4.97,
    pb: 1.18,
  },
  {
    name: "loss, negative equity and EBITDA",
    live: live({ roe: -12.4, net_margin: -6.1, ebitda_margin: -2.2, revenue_growth_yoy: 4, pe_ratio: 3.8 }, { valuation: { net_debt: 5e9 } }),
    db: [{ period: "2025/09", basis: "ttm", net_margin: -3 }],
    pe: null,
    pb: -0.8,
  },
];

describe("scorecard", () => {
  test("the phone and the web page use the same scales", () => {
    assert.deepEqual(phone.SCORE_AREAS, web.SCORE_AREAS);
    assert.equal(phone.MIN_AREAS, web.MIN_AREAS);
  });

  for (const { name, live, db, pe, pb } of CASES) {
    test(`same card as the web page: ${name}`, () => {
      const ratios = mergeRatios(live, db ?? []);
      const cards = [phone, web].map((rules) =>
        rules.buildScorecard({ ratios, marketPe: pe, marketPb: pb, inflation: rules.inflationByMonth(CPI) }),
      );
      assert.ok(cards[0].overall != null);
      assert.deepEqual(cards[0], cards[1]);
    });
  }

  test("last year's figure comes from the same quarter a year earlier", () => {
    const ratios = mergeRatios(CASES[0].live, CASES[0].db);
    assert.deepEqual(ratios?.previous, { roe: 14.44, net_margin: 11.93 });
  });

  test("a ratio built from the last fiscal year is labelled with that year", () => {
    const ratios = mergeRatios(live({ pe_ratio: 6, ev_ebitda: 4 }, { ratio_bases: { ev_ebitda: "annual:2025/12" } }), []);
    assert.deepEqual(ratios?.periods.ev_ebitda, { label: "2025", ttm: false });
    assert.deepEqual(ratios?.periods.pe_ratio, { label: "2026/09", ttm: true });
  });

  test("missing inputs: no overall score, nothing counted as zero", () => {
    const card = phone.buildScorecard({ ratios: null });
    assert.equal(card.overall, null);
    assert.equal(card.scoredAreas, 0);
  });
});
