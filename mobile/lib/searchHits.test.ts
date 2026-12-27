import assert from "node:assert/strict";
import { test } from "node:test";
import type { ScreenerStockRow } from "./screener.ts";
import { searchLocal } from "./searchHits.ts";

const rows = [
  { symbol: "THYAO", name: "Türk Hava Yolları" },
  { symbol: "AKBNK", name: "Akbank" },
  { symbol: "ISCTR", name: "İş Bankası" },
] as ScreenerStockRow[];

test("an index is found by code or name, with or without the space", () => {
  for (const query of ["XU100", "xu100", "BIST 100", "bist100", " Bist 100 "]) {
    const [first] = searchLocal(query, rows);
    assert.deepEqual(first, { kind: "index", code: "XU100", name: "BIST 100", slug: "bist-100" }, query);
  }
  assert.ok(searchLocal("temettü", []).some((hit) => hit.kind === "index" && hit.slug.includes("temettu")));
});

test("shares keep their order and come before indices that match as loosely", () => {
  assert.deepEqual(searchLocal("THYAO", rows).map((hit) => hit.code), ["THYAO"]);
  const bank = searchLocal("bank", rows).map((hit) => hit.code);
  assert.deepEqual(bank.slice(0, 2), ["AKBNK", "ISCTR"]);
  assert.ok(bank.includes("XBANK"));
});

test("an unknown word matches nothing", () => {
  assert.deepEqual(searchLocal("ENFLASYON", rows), []);
  assert.deepEqual(searchLocal("  ", rows), []);
});
