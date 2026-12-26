import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { PRIVACY, PRIVACY_UPDATED } from "./content.ts";

describe("privacy page content", () => {
  const shape = (locale: keyof typeof PRIVACY) =>
    PRIVACY[locale].sections.map(({ id, lead, items }) => ({ id, lead: Boolean(lead), items: items.length }));

  test("TR, EN and FR have the same sections, each with the same number of statements", () => {
    assert.ok(PRIVACY.tr.sections.length > 0);
    assert.deepEqual(shape("en"), shape("tr"));
    assert.deepEqual(shape("fr"), shape("tr"));
  });

  test("no text is empty and section ids are unique", () => {
    for (const [locale, content] of Object.entries(PRIVACY)) {
      const texts = [content.title, content.description, content.updated];
      for (const section of content.sections) texts.push(section.title, ...section.items, ...(section.lead === undefined ? [] : [section.lead]));
      assert.ok(texts.every((text) => text.trim().length > 0), locale);
      assert.equal(new Set(content.sections.map((section) => section.id)).size, content.sections.length, locale);
    }
  });

  test("the update date is a real calendar day", () => {
    assert.equal(new Date(`${PRIVACY_UPDATED}T00:00:00Z`).toISOString().slice(0, 10), PRIVACY_UPDATED);
  });
});
