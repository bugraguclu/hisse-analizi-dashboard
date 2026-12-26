import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { MIN_PRICE_SHARE, withTargets } from "./target-scale.ts";

const range = { minValue: 280, maxValue: 340 };

describe("withTargets", () => {
  it("shows near targets in full", () => {
    assert.deepEqual(withTargets(range, [], { low: 270, high: 360 }), { minValue: 270, maxValue: 360 });
  });

  it("keeps the price at its share of the height when targets are far", () => {
    const out = withTargets(range, [], { low: 300, high: 700 });
    assert.equal(out.minValue, 280);
    assert.ok(Math.abs(60 / (out.maxValue - out.minValue) - MIN_PRICE_SHARE) < 1e-9);
  });

  it("splits the spare room between both sides in proportion", () => {
    const out = withTargets(range, [], { low: 180, high: 640 });
    assert.ok(Math.abs((out.maxValue - 340) / (280 - out.minValue) - 3) < 1e-9);
  });

  it("shows the reader's own levels", () => {
    assert.deepEqual(withTargets(range, [240, 380], null), { minValue: 240, maxValue: 380 });
  });

  it("does not flatten the price for a cost of years ago", () => {
    assert.deepEqual(withTargets(range, [16, 260], null), { minValue: 260, maxValue: 340 });
  });

  it("does not divide by an empty range", () => {
    assert.deepEqual(withTargets({ minValue: 10, maxValue: 10 }, [], { low: 9, high: 14 }), { minValue: 9, maxValue: 14 });
  });
});
