import assert from "node:assert/strict";
import { test } from "node:test";
import { priceCueTone } from "./price-cue.ts";

test("the price cue follows the direction of a visible change", () => {
  assert.equal(priceCueTone(302.5, 302.75), "up");
  assert.equal(priceCueTone(302.5, 301), "down");
});

test("no cue when the digits on screen stay the same or a value is missing", () => {
  assert.equal(priceCueTone(302.5, 302.5), null);
  assert.equal(priceCueTone(302.5, 302.501), null);
  assert.equal(priceCueTone(Number.NaN, 302.5), null);
});
