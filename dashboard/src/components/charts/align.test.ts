import assert from "node:assert/strict";
import { test } from "node:test";
import { alignCloses, alignedPercent, alignKey } from "./align.ts";

const bar = (day: number, close: number) => ({ time: day, close });

test("one value per main bar, whatever the other symbol's own days are", () => {
  const main = [10, 11, 12, 13];
  // Longer history, a day the main symbol missed (none here), a halted day (12).
  const other = [bar(8, 1), bar(9, 2), bar(10, 3), bar(11, 4), bar(13, 5)];
  assert.deepEqual(alignCloses(main, other, 10), [3, 4, 4, 5]);
});

test("a symbol listed later starts at its first bar", () => {
  const main = [10, 11, 12];
  assert.deepEqual(alignCloses(main, [bar(11, 7), bar(12, 8)], 1), [null, 7, 8]);
});

test("a delisted symbol ends instead of running on flat", () => {
  const main = [10, 11, 12, 20];
  assert.deepEqual(alignCloses(main, [bar(10, 5), bar(11, 6)], 3), [5, 6, 6, null]);
  assert.deepEqual(alignCloses(main, [], 1), [null, null, null, null]);
});

test("percent change starts at the axis' base bar, or the first value after it", () => {
  assert.equal(alignedPercent([100, 110, 121], 0, 2), 21);
  assert.equal(alignedPercent([null, 50, 60], 0, 2), 20);
  assert.equal(alignedPercent([null, 50, 60], 0, 0), null);
  assert.equal(alignedPercent([null, null], 0, 1), null);
  assert.equal(alignedPercent([100, 110], -1, 1)?.toFixed(6), "10.000000");
});

test("stamps that differ by seconds (intraday) or hours (a live daily bar) share a key", () => {
  const noon = Date.UTC(2026, 10, 20, 12) / 1000;
  assert.equal(alignKey(noon - 5, true), alignKey(noon + 20, true));
  assert.notEqual(alignKey(noon, true), alignKey(noon + 15 * 60, true));
  assert.equal(alignKey(noon - 2 * 3600, false), alignKey(noon + 6 * 3600, false));
  assert.notEqual(alignKey(noon, false), alignKey(noon + 24 * 3600, false));
});
