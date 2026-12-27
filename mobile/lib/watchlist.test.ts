import assert from "node:assert/strict";
import { test } from "node:test";
import { addToWatchlist, MAX_WATCHLIST_TICKERS } from "./watchlist.ts";

const list = (tickers: string[], id = "default") => ({ id, name: "Liste", tickers });

test("adds a new ticker at the end, or at its old slot on undo", () => {
  const lists = [list(["THYAO", "GARAN"]), list(["SISE"], "diger")];
  const end = addToWatchlist(lists, "default", " asels ");
  assert.equal(end.result, "added");
  assert.deepEqual(end.watchlists.map((l) => l.tickers), [["THYAO", "GARAN", "ASELS"], ["SISE"]]);
  assert.deepEqual(addToWatchlist(lists, "default", "ASELS", 1).watchlists[0].tickers, ["THYAO", "ASELS", "GARAN"]);
});

test("a full list reports it and stays as it was", () => {
  const full = [list(Array.from({ length: MAX_WATCHLIST_TICKERS }, (_, i) => `HIS${i}`))];
  for (const atIndex of [undefined, 0]) {
    const { watchlists, result } = addToWatchlist(full, "default", "THYAO", atIndex);
    assert.equal(result, "full");
    assert.equal(watchlists, full);
  }
  assert.equal(addToWatchlist(full, "default", "HIS3").result, "duplicate");
});

test("duplicates, malformed tickers and unknown lists change nothing", () => {
  const lists = [list(["THYAO"])];
  assert.equal(addToWatchlist(lists, "default", "thyao").result, "duplicate");
  assert.equal(addToWatchlist(lists, "default", "BIST 100").result, "invalid");
  assert.equal(addToWatchlist(lists, "yok", "GARAN").result, "invalid");
});
