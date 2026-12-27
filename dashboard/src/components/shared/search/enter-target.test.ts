import assert from "node:assert/strict";
import test from "node:test";
import { enterTarget } from "./enter-target.ts";

const screen = { kind: "screen", code: "AL" };
const stock = { kind: "stock", code: "HEDEF", ticker: "HEDEF" };

test("Enter waits for the stock list instead of opening a guide or screen", () => {
  assert.equal(enterTarget("hedef", [screen], "loading"), "wait");
  assert.deepEqual(enterTarget("hedef", [stock, screen], "done"), { row: 0 });
});

test("the exact stock wins wherever it stands", () => {
  assert.deepEqual(enterTarget("hedef", [screen, stock], "done"), { row: 1 });
});

test("without a stock list the typed ticker is opened, but an index code stays an index", () => {
  assert.equal(enterTarget("hedef", [screen], "unavailable"), "ticker");
  assert.deepEqual(enterTarget("xu100", [{ kind: "index", code: "XU100" }], "unavailable"), { row: 0 });
});

test("a word that is no ticker opens the first row", () => {
  assert.deepEqual(enterTarget("banka", [{ kind: "sector", code: "SEKTÖR" }], "done"), { row: 0 });
  assert.deepEqual(enterTarget("temettü verimi", [screen], "loading"), { row: 0 });
});
