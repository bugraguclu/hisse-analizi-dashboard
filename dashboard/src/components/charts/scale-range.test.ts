import assert from "node:assert/strict";
import { test } from "node:test";
import { toScaleRange } from "./scale-range.ts";

test("prices stay prices; the % scale is always automatic", () => {
  assert.deepEqual(toScaleRange({ from: 80, to: 130 }, "normal"), { from: 80, to: 130 });
  assert.equal(toScaleRange({ from: 80, to: 130 }, "percent"), null);
});

test("log ranges use the library's formula, and give up where it changes", () => {
  const log = toScaleRange({ from: 10, to: 1000 }, "log");
  assert.ok(log && Math.abs(log.from - 5) < 1e-4 && Math.abs(log.to - 7) < 1e-4);
  assert.equal(toScaleRange({ from: 0.2, to: 0.9 }, "log"), null);
  assert.equal(toScaleRange({ from: -1, to: 10 }, "log"), null);
});

test("an empty or upside-down range is dropped", () => {
  assert.equal(toScaleRange({ from: 5, to: 5 }, "normal"), null);
  assert.equal(toScaleRange({ from: Number.NaN, to: 5 }, "normal"), null);
});
