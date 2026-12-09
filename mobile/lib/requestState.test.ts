import assert from "node:assert/strict";
import { test } from "node:test";
import {
  applyCachedSnapshot,
  applyFetchError,
  applyFetchStart,
  initialResourceState,
} from "./requestState.ts";
import { foldText } from "./screener.ts";

test("a cached snapshot arriving after a failed fetch keeps the error and stops the spinner", () => {
  let state = applyFetchStart(initialResourceState<number>("k"), "k");
  state = applyFetchError(state, "k", "Sunucuya ulaşılamıyor.", null);
  state = applyCachedSnapshot(state, "k", 42, "2026-11-24T10:00:00.000Z");
  assert.equal(state.status, "stale");
  assert.equal(state.data, 42);
  assert.equal(state.refreshing, false);
  assert.equal(state.error, "Sunucuya ulaşılamıyor.");
});

test("a cached snapshot arriving before the fetch settles shows as refreshing", () => {
  let state = applyFetchStart(initialResourceState<number>("k"), "k");
  state = applyCachedSnapshot(state, "k", 42, "2026-11-24T10:00:00.000Z");
  assert.equal(state.status, "stale");
  assert.equal(state.refreshing, true);
  assert.equal(state.error, null);
});

test("ticker search folds the dotless ı so BIMAS, SISE and ISCTR match", () => {
  // Turkish lower-casing turns a typed "BIMAS" into "bımas"; the symbol must fold the same way.
  for (const symbol of ["BIMAS", "SISE", "ISCTR"]) {
    const typed = symbol.toLocaleLowerCase("tr-TR");
    assert.ok(foldText(symbol).startsWith(foldText(typed)), symbol);
  }
  assert.equal(foldText("Şişecam"), "sisecam");
  assert.equal(foldText("İŞ BANKASI"), "is bankasi");
});
