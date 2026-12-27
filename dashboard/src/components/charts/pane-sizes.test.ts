import assert from "node:assert/strict";
import { test } from "node:test";
import { paneSizes } from "./pane-sizes.ts";

test("indicator panes get their height while the price pane keeps its share", () => {
  assert.deepEqual(paneSizes(628, 110, 0), { main: 600, pane: 0 });
  assert.deepEqual(paneSizes(628, 110, 2), { main: 380, pane: 110 });
});

test("in a short plot the indicator panes shrink, never the price below about half", () => {
  const { main, pane } = paneSizes(228, 110, 1);
  assert.equal(main, 136);
  assert.equal(pane, 64);
  for (let count = 1; count <= 6; count += 1) {
    const sizes = paneSizes(390, 110, count);
    assert.ok(sizes.main >= 188 && Math.abs(sizes.main + sizes.pane * count - 362) < 1e-9);
  }
});
