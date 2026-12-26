import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { formatParsedPeriod, parsePeriod, type PeriodLocale } from "./period.ts";

function label(raw: string, locale: PeriodLocale = "tr", releaseYear = 2026): string | null {
  const parsed = parsePeriod(raw);
  return parsed ? formatParsedPeriod(parsed, locale, releaseYear) : null;
}

describe("calendar release periods", () => {
  test("the older notation", () => {
    assert.equal(label("Aug"), "Ağu");
    assert.equal(label("Sept"), "Eyl");
    assert.equal(label("Sep/04"), "4 Eyl");
    assert.equal(label("Q3"), "3. Çeyrek");
    assert.equal(label("Q3", "fr"), "T3");
  });

  test("the notation with a year, in the UI language", () => {
    assert.equal(label("Nov. 2026"), "Kas");
    assert.equal(label("Oct 2026", "en"), "Oct");
    assert.equal(label("Dec. 14, 2026"), "14 Ara");
    assert.equal(label("10 Nov 2026", "en"), "Nov 10");
    assert.equal(label("w/o Nov. 23, 2026"), "23 Kas haftası");
    assert.equal(label("w/o Nov. 23, 2026", "en"), "Week of Nov 23");
    assert.equal(label("Q3 2026"), "3. Çeyrek");
    assert.equal(label("2026"), "2026");
  });

  test("the year shows when the figure belongs to another year than its release", () => {
    assert.equal(label("Dec. 2026", "tr", 2027), "Ara 2026");
    assert.equal(label("Q4 2026", "en", 2027), "Q4 2026");
    assert.equal(label("w/o Dec. 28, 2026", "tr", 2027), "28 Ara 2026 haftası");
  });

  test("unknown text is left to the caller", () => {
    for (const raw of ["Eylül", "H1", "Foo. 2026", "w/o Nov. 2026", "Nov. 45, 2026", ""]) assert.equal(parsePeriod(raw), null, raw);
  });
});
