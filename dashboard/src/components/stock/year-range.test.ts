import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { yearRange } from "./year-range.ts";

describe("yearRange", () => {
  test("places the price inside the range with distances to both ends", () => {
    const range = yearRange(300, 200, 400);
    assert.ok(range);
    assert.equal(range.fraction, 0.5);
    assert.equal(range.fromHigh, -25);
    assert.equal(range.fromLow, 50);
  });

  test("clamps a price outside a lagging range", () => {
    assert.equal(yearRange(450, 200, 400)?.fraction, 1);
    assert.equal(yearRange(150, 200, 400)?.fraction, 0);
  });

  test("returns null for missing or degenerate input", () => {
    assert.equal(yearRange(null, 200, 400), null);
    assert.equal(yearRange(300, undefined, 400), null);
    assert.equal(yearRange(300, 400, 400), null);
    assert.equal(yearRange(300, 500, 400), null);
    assert.equal(yearRange(0, 200, 400), null);
    assert.equal(yearRange(Number.NaN, 200, 400), null);
  });
});
