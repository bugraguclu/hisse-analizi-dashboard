import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { nextSort, sortSectors, type SectorRow } from "./sector-sort.ts";

const row = (label: string, pe: number | null): SectorRow => ({ key: label, label, pe, size: 1, cap: 1, pb: 1, roe: 1 });

describe("sector list order", () => {
  const rows = [row("Savunma", 38), row("Çimento", null), row("Bankalar", 4), row("Cam", 4)];

  test("sectors without a value stay last in both directions", () => {
    assert.deepEqual(sortSectors(rows, { key: "pe", dir: "asc" }, "tr").map((r) => r.label), ["Bankalar", "Cam", "Savunma", "Çimento"]);
    assert.deepEqual(sortSectors(rows, { key: "pe", dir: "desc" }, "tr").map((r) => r.label), ["Savunma", "Bankalar", "Cam", "Çimento"]);
  });

  test("names follow the Turkish alphabet", () => {
    assert.deepEqual(sortSectors(rows, { key: "label", dir: "asc" }, "tr").map((r) => r.label), ["Bankalar", "Cam", "Çimento", "Savunma"]);
  });

  test("a new column starts in its useful direction, the same column reverses", () => {
    assert.deepEqual(nextSort({ key: "cap", dir: "desc" }, "pe"), { key: "pe", dir: "asc" });
    assert.deepEqual(nextSort({ key: "pe", dir: "asc" }, "roe"), { key: "roe", dir: "desc" });
    assert.deepEqual(nextSort({ key: "roe", dir: "desc" }, "roe"), { key: "roe", dir: "asc" });
  });
});
