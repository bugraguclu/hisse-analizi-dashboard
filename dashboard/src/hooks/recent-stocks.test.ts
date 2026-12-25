import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { MAX_RECENT_STOCKS, parseRecentStocks, pushRecentStock } from "./recent-stocks.ts";

describe("recent stocks", () => {
  test("pushRecentStock moves a ticker to the front without duplicates", () => {
    assert.deepEqual(pushRecentStock(["GARAN", "THYAO", "SISE"], "thyao"), ["THYAO", "GARAN", "SISE"]);
    assert.deepEqual(pushRecentStock([], "ASELS"), ["ASELS"]);
  });

  test("pushRecentStock caps the list and ignores invalid tickers", () => {
    const full = ["A1", "B2", "C3", "D4", "E5"];
    assert.equal(full.length, MAX_RECENT_STOCKS);
    assert.deepEqual(pushRecentStock(full, "F6"), ["F6", "A1", "B2", "C3", "D4"]);
    assert.deepEqual(pushRecentStock(["GARAN"], "bad ticker!"), ["GARAN"]);
  });

  test("parseRecentStocks keeps only valid, unique tickers", () => {
    assert.deepEqual(parseRecentStocks('["THYAO","x",3,"THYAO","GARAN"]'), ["THYAO", "GARAN"]);
    assert.deepEqual(parseRecentStocks("not json"), []);
    assert.deepEqual(parseRecentStocks('{"a":1}'), []);
    assert.deepEqual(parseRecentStocks(null), []);
  });
});
