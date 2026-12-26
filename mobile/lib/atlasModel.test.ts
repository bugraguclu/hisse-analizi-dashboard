import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ATLAS_CONCEPTS, getAtlasConcept, getRelatedConcepts } from "../../dashboard/src/lib/atlas.ts";
import {
  ATLAS_SECTIONS,
  actionLabel,
  atlasActions,
  atlasNeighbours,
  formulaLines,
  plainText,
  searchAtlas,
} from "./atlasModel.ts";

describe("atlas model", () => {
  it("lists every concept once, under its own category", () => {
    const listed = ATLAS_SECTIONS.flatMap((section) => section.concepts);
    assert.equal(listed.length, ATLAS_CONCEPTS.length);
    assert.equal(new Set(listed.map((concept) => concept.slug)).size, ATLAS_CONCEPTS.length);
    for (const section of ATLAS_SECTIONS) {
      assert.ok(section.concepts.every((concept) => concept.category === section.category));
    }
  });

  it("shows the chapters for a blank query and ranked matches otherwise", () => {
    assert.equal(searchAtlas(""), null);
    assert.equal(searchAtlas("   "), null);
    assert.equal(searchAtlas("rsi")?.[0]?.slug, "rsi");
    assert.equal(searchAtlas("TEMETTÜ")?.[0]?.slug, "temettu-verimi");
    assert.equal(searchAtlas("temettu")?.[0]?.slug, "temettu-verimi");
    assert.deepEqual(searchAtlas("zzzz"), []);
  });

  it("does not cap the matches", () => {
    assert.ok((searchAtlas("a")?.length ?? 0) > 4);
  });

  it("walks the whole list in both directions", () => {
    const order = ATLAS_SECTIONS.flatMap((section) => section.concepts.map((concept) => concept.slug));
    const walked: string[] = [];
    for (let slug: string | undefined = order[0]; slug; slug = atlasNeighbours(slug).next?.slug) walked.push(slug);
    assert.deepEqual(walked, order);
    assert.equal(atlasNeighbours(order[0]).previous, null);
    assert.equal(atlasNeighbours(order[1]).previous?.slug, order[0]);
    assert.deepEqual(atlasNeighbours("yok"), { previous: null, next: null });
  });

  it("splits joined formulas and collapses padding", () => {
    assert.deepEqual(formulaLines("A = B / C   ·   D = E  =  F"), ["A = B / C", "D = E = F"]);
    assert.deepEqual(formulaLines("A = B · C"), ["A = B · C"]);
    for (const concept of ATLAS_CONCEPTS) {
      if (concept.formula) assert.ok(formulaLines(concept.formula.tr).length > 0, concept.slug);
    }
  });

  it("removes site paths from action labels only", () => {
    assert.equal(actionLabel("Enflasyon verisi (/makro)"), "Enflasyon verisi");
    assert.equal(actionLabel("Düşük F/K taramasını aç (F/K ≤ 10)"), "Düşük F/K taramasını aç (F/K ≤ 10)");
    for (const action of ATLAS_CONCEPTS.flatMap((concept) => concept.actions)) {
      assert.ok(actionLabel(action.label.tr));
      assert.doesNotMatch(actionLabel(action.label.tr), /\(\//);
    }
  });

  it("keeps only the links the app can follow as described", () => {
    const hrefs = (slug: string) => atlasActions(getAtlasConcept(slug)!).map((action) => action.href);
    assert.deepEqual(hrefs("reel-getiri"), ["/makro"]);
    assert.deepEqual(hrefs("analiz-karnesi"), ["/analiz/THYAO", "/sektor"]);
    assert.ok(hrefs("borc-ozkaynak").includes("/analiz/THYAO"));
    for (const concept of ATLAS_CONCEPTS) {
      const links = hrefs(concept.slug);
      assert.ok(links.length > 0, concept.slug);
      assert.equal(new Set(links).size, links.length, concept.slug);
    }
  });

  it("shows no code marks in the methodology", () => {
    assert.equal(plainText("her gün `1 + D` ile"), "her gün 1 + D ile");
  });

  it("has a page for every related concept", () => {
    for (const concept of ATLAS_CONCEPTS) {
      assert.equal(getRelatedConcepts(concept).length, concept.relatedSlugs.length, concept.slug);
    }
  });
});
