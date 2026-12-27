import assert from "node:assert/strict";
import { describe, test } from "node:test";
import "../../../lib/testing/alias-hooks.ts";
import type { CalendarRow } from "./types.ts";

const { daysBetween, fetchWindowFor, MAX_WINDOW_DAYS, toCsv } = await import("./utils.ts");

const TODAY = "2026-12-26";

describe("fetchWindowFor", () => {
  test("the backend default while the range fits in it", () => {
    assert.equal(fetchWindowFor({ from: "2026-12-01", to: "2027-01-31" }, TODAY), null);
  });

  test("whole months around a range elsewhere", () => {
    assert.deepEqual(fetchWindowFor({ from: "2026-05-15", to: "2026-07-10" }, TODAY), { from: "2026-05-01", to: "2026-07-31" });
  });

  test("the exact range when its months exceed the limit but it does not", () => {
    const range = { from: "2026-05-15", to: "2026-09-14" };
    assert.deepEqual(fetchWindowFor(range, TODAY), range);
  });

  test("a longer range keeps its first MAX_WINDOW_DAYS days", () => {
    const loaded = fetchWindowFor({ from: "2026-01-15", to: "2026-09-14" }, TODAY);
    assert.equal(loaded?.from, "2026-01-15");
    assert.equal(daysBetween(loaded!.from, loaded!.to) + 1, MAX_WINDOW_DAYS);
  });
});

describe("toCsv", () => {
  const row = (parts: Partial<CalendarRow>) =>
    ({ date: "2026-12-10", time: "10:00", countryCode: "TR", countryName: null, importance: "high", title: "Aylık TÜFE",
      period: null, actual: null, forecast: null, previous: null, unit: null, tags: ["inflation"], ...parts }) as CalendarRow;

  test("negative figures are written without a guard apostrophe", () => {
    const figures = row({ actual: "%-0,3", forecast: "-5,24" });
    assert.ok(toCsv([figures], "tr").includes(";-%0,3;-5,24;"));
    assert.ok(toCsv([figures], "en").includes(",-0.3%,-5.24,"));
    assert.ok(toCsv([row({ actual: "-5,24B", unit: "$" })], "en").includes(",-$5.24B,"));
  });

  test("text that a spreadsheet would run as a formula stays guarded", () => {
    for (const title of ["=1+1", "+cmd", "@SUM(A1)", "-A1", "-%A1"]) {
      assert.ok(toCsv([row({ title })], "tr").includes(`;'${title};`), title);
    }
  });
});
