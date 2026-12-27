import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { widgetText } from "./i18n-dict.ts";

const LOCALES = ["tr", "en", "fr"] as const;

describe("widget descriptions", () => {
  it("promise only what the cards show", () => {
    for (const locale of LOCALES) {
      // Price multiples are on the key-figures and company-profile cards.
      assert.doesNotMatch(widgetText("w.stock.ratios.desc", locale), /F\/K|PD\/DD|P\/E|P\/B|PER|C\/VC/);
      assert.match(widgetText("w.stock.analysts.desc", locale), /İş Yatırım/);
      assert.doesNotMatch(widgetText("w.stock.quote.desc", locale), /Son fiyat|Last price|Dernier cours/);
      assert.doesNotMatch(widgetText("w.stock.profile.desc", locale), /iletişim|contact|coordonnées/i);
    }
  });
});

describe("French texts", () => {
  const files = ["./i18n-dict.ts", "../makro/i18n-dict.ts", "../shared/search/catalog.ts", "../../app/makro/layout.tsx"];
  for (const file of files) {
    const source = readFileSync(new URL(file, import.meta.url), "utf8");
    const texts = [...source.matchAll(/\bfr: "((?:[^"\\]|\\.)*)"/g)].map((match) => match[1]);

    it(`${file} calls the central bank BCRT`, () => {
      assert.ok(texts.length > 0);
      assert.deepEqual(texts.filter((text) => text.includes("CBRT")), []);
    });

    it(`${file} puts a space before two-part punctuation`, () => {
      assert.deepEqual(texts.filter((text) => /[^\s][:;?!»](?=\s|$)/.test(text)), []);
    });
  }
});
