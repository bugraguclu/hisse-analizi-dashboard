import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { indexByCode } from "../../lib/discovery.ts";
import { SECTOR_LABELS } from "../../lib/sectors.ts";
import { sectorIndexOf } from "./sector-index.ts";

const LOCALES = ["tr", "en", "fr"] as const;

describe("sector index suggestion", () => {
  it("names the index in the reader's language", () => {
    assert.deepEqual(sectorIndexOf("bankalar", "en"), { symbol: "XBANK", name: "BIST Banks" });
    assert.deepEqual(sectorIndexOf("bankalar", "fr"), { symbol: "XBANK", name: "BIST Banques" });
    assert.deepEqual(sectorIndexOf("bankalar"), { symbol: "XBANK", name: "BIST Banka" });
  });

  it("has no suggestion for a missing or uncovered sector", () => {
    assert.equal(sectorIndexOf(null), null);
    assert.equal(sectorIndexOf("constructor"), null);
    assert.equal(sectorIndexOf("insan-sagligi-ve-sosyal-hizmetler", "en"), null);
  });

  it("uses the same name as the index's own page", () => {
    for (const key of Object.keys(SECTOR_LABELS)) {
      for (const locale of LOCALES) {
        const index = sectorIndexOf(key, locale);
        const page = index && indexByCode(index.symbol);
        if (page) assert.equal(index.name, page.name[locale]);
      }
    }
  });
});
