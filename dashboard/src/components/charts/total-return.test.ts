import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { totalReturn } from "./total-return.ts";
import type { ChartSeries, IntervalKind } from "./types.ts";

const at = (iso: string) => Date.parse(`${iso}T09:00:00+03:00`);

function series(closes: Array<[string, number]>, windowStart: number, interval: IntervalKind = "daily"): ChartSeries {
  return {
    symbol: "TEST",
    period: "1y",
    interval,
    intervalMinutes: null,
    bars: closes.map(([iso, close]) => ({ time: at(iso), open: close, high: close, low: close, close, volume: null })),
    windowStart,
    referenceClose: closes[windowStart - 1]?.[1] ?? null,
    info: null,
    currency: "TRY",
    fxRate: null,
  };
}

const bars: Array<[string, number]> = [
  ["2026-06-01", 100],
  ["2026-06-02", 100],
  ["2026-06-03", 95],
  ["2026-06-04", 96],
];

describe("totalReturn", () => {
  test("no dividend in the window: nothing to draw", () => {
    const result = totalReturn(series(bars, 1), [{ time: Date.parse("2026-01-10T00:00:00+03:00"), perShare: 5 }]);
    assert.ok(result);
    assert.equal(result.count, 0);
    assert.ok(result.values.every((value) => value === null));
  });

  test("reinvests on the ex-date: the line steps up by 1 + D / previous close", () => {
    // Ex-date 06-03 (midnight): the 06-03 bar already trades without the 5 TL dividend.
    const result = totalReturn(series(bars, 1), [{ time: Date.parse("2026-06-03T00:00:00+03:00"), perShare: 5 }]);
    assert.ok(result);
    assert.equal(result.count, 1);
    const factor = 1 + 5 / 100;
    assert.deepEqual(result.values.slice(0, 2), [100, 100]);
    assert.ok(Math.abs((result.values[2] ?? 0) - 95 * factor) < 1e-9);
    assert.ok(Math.abs((result.values[3] ?? 0) - 96 * factor) < 1e-9);
    assert.ok(Math.abs((result.percent ?? 0) - (96 * factor - 100)) < 1e-9);
  });

  test("ignores dividends after the last bar (announced, not paid yet)", () => {
    const result = totalReturn(series(bars, 1), [{ time: Date.parse("2026-07-01T00:00:00+03:00"), perShare: 5 }]);
    assert.ok(result);
    assert.equal(result.count, 0);
  });

  const ex = (iso: string, perShare: number) => ({ time: Date.parse(`${iso}T00:00:00+03:00`), perShare });
  const close = (a: number | null, b: number) => assert.ok(a !== null && Math.abs(a - b) < 1e-9, `${a} != ${b}`);

  test("daily: an ex-date without a session counts on the next bar", () => {
    const weekend: Array<[string, number]> = [["2026-06-04", 100], ["2026-06-05", 100], ["2026-06-08", 95]];
    const result = totalReturn(series(weekend, 1), [ex("2026-06-06", 5)]);
    close(result!.values[1], 100);
    close(result!.values[2], 95 * 1.05);
  });

  // Weeks are stamped with their first session; 23 March's starts on a Tuesday here.
  const weeks: Array<[string, number]> = [["2026-03-09", 100], ["2026-03-16", 100], ["2026-03-24", 95], ["2026-03-30", 96]];

  test("weekly: a mid-week ex-date belongs to that week's bar", () => {
    const result = totalReturn(series(weeks, 1, "weekly"), [ex("2026-03-25", 5)]);
    close(result!.values[1], 100);
    close(result!.values[2], 95 * 1.05);
    close(result!.values[3], 96 * 1.05);
  });

  test("weekly: an ex-date before the week's first session stays in that week", () => {
    const result = totalReturn(series(weeks, 1, "weekly"), [ex("2026-03-23", 5)]);
    close(result!.values[1], 100);
    close(result!.values[2], 95 * 1.05);
  });

  test("the current week or month counts its dividend from the ex-date on", () => {
    const running = series(weeks.slice(0, 3), 1, "weekly");
    const dividend = [ex("2026-03-26", 5)];
    close(totalReturn(running, dividend, at("2026-03-27"))!.values[2], 95 * 1.05);
    assert.equal(totalReturn(running, dividend, at("2026-03-25"))!.count, 0);
    // The week's last close is still Wednesday's before Thursday's session opens.
    assert.equal(totalReturn(running, dividend, Date.parse("2026-03-26T08:00:00+03:00"))!.count, 0);
    assert.equal(totalReturn(running, dividend, Date.parse("2026-03-26T10:30:00+03:00"))!.count, 1);

    const months = series([["2026-02-02", 100], ["2026-03-02", 100], ["2026-04-01", 96]], 1, "monthly");
    close(totalReturn(months, [ex("2026-04-07", 4)], at("2026-04-29"))!.values[2], 96 * 1.04);
  });

  test("a dividend from the reference bar's own week is not counted", () => {
    const result = totalReturn(series(weeks, 1, "weekly"), [ex("2026-03-11", 5)]);
    assert.equal(result!.count, 0);
  });
});
