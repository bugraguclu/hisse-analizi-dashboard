import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { MIN_AREAS, realGrowth, SCORE_AREAS, scoreOnScale } from "../components/stock/scorecard.ts";
import {
  ATLAS_CATEGORIES,
  ATLAS_CATEGORY_LABELS,
  ATLAS_CONCEPTS,
  ATLAS_FAQS,
  atlasAskPrompts,
  atlasConceptFromPath,
  atlasHref,
  atlasTickerQuestion,
  getAtlasConcept,
  getRelatedConcepts,
  normalizeAskTicker,
  searchAtlasConcepts,
} from "./atlas.ts";

describe("ATLAS_CONCEPTS contract", () => {
  test("every concept has a unique canonical slug, complete TR/EN/FR copy, valid actions and valid relatedSlugs", () => {
    assert.ok(ATLAS_CONCEPTS.length >= 8);
    const slugs = new Set<string>();

    for (const concept of ATLAS_CONCEPTS) {
      assert.match(concept.slug, /^[a-z0-9]+(?:-[a-z0-9]+)*$/, `invalid slug: ${concept.slug}`);
      assert.ok(!slugs.has(concept.slug), `duplicate slug: ${concept.slug}`);
      slugs.add(concept.slug);
      assert.ok(ATLAS_CATEGORIES.includes(concept.category), concept.category);
      assert.ok(concept.badge.trim().length > 0, concept.slug);
      assert.ok(concept.actions.length >= 1, `missing actions on ${concept.slug}`);
      assert.ok(concept.keywords.length >= 2, `missing keywords on ${concept.slug}`);

      for (const locale of ["tr", "en", "fr"] as const) {
        assert.ok(concept.title[locale].trim().length > 0, `${concept.slug} title ${locale}`);
        assert.ok(concept.cardDesc[locale].trim().length > 0, `${concept.slug} cardDesc ${locale}`);
        assert.ok(concept.question[locale].trim().length > 0, `${concept.slug} question ${locale}`);
        assert.ok(concept.intro[locale].trim().length > 0, `${concept.slug} intro ${locale}`);
        assert.ok(concept.methodology[locale].trim().length > 0, `${concept.slug} methodology ${locale}`);
        assert.ok(concept.source[locale].trim().length > 0, `${concept.slug} source ${locale}`);
        assert.ok(concept.points[locale].length >= 2, `${concept.slug} points ${locale}`);
      }

      for (const action of concept.actions) {
        assert.ok(action.href.startsWith("/"), `${concept.slug} action href must be internal: ${action.href}`);
        for (const locale of ["tr", "en", "fr"] as const) {
          assert.ok(action.label[locale].trim().length > 0);
          assert.ok(action.description[locale].trim().length > 0);
        }
      }
    }

    for (const concept of ATLAS_CONCEPTS) {
      for (const rel of concept.relatedSlugs) {
        assert.ok(slugs.has(rel), `${concept.slug} references unknown related slug ${rel}`);
        assert.notEqual(rel, concept.slug, `${concept.slug} must not reference itself`);
      }
      assert.equal(getRelatedConcepts(concept).length, concept.relatedSlugs.length);
    }
  });

  test("categories and FAQs cover all three locales", () => {
    for (const cat of ATLAS_CATEGORIES) {
      for (const locale of ["tr", "en", "fr"] as const) {
        assert.ok(ATLAS_CATEGORY_LABELS[cat][locale].trim().length > 0);
      }
    }
    assert.ok(ATLAS_FAQS.length >= 3);
    for (const faq of ATLAS_FAQS) {
      for (const locale of ["tr", "en", "fr"] as const) {
        assert.ok(faq.question[locale].trim().length > 0);
        assert.ok(faq.answer[locale].trim().length > 0);
      }
    }
  });
});

describe("getAtlasConcept and searchAtlasConcepts", () => {
  test("resolves concepts by slug and builds canonical hrefs", () => {
    assert.equal(getAtlasConcept("fk-orani")?.badge, "F/K");
    assert.equal(getAtlasConcept("FK-ORANI")?.slug, "fk-orani");
    assert.equal(getAtlasConcept("olmayan-kavram"), null);
    assert.equal(atlasHref(), "/atlas");
    assert.equal(atlasHref("fk-orani"), "/atlas/fk-orani");
  });

  test("finds F/K, TTM, reel getiri, RSI and banka/sanayi queries", () => {
    assert.equal(searchAtlasConcepts("F/K", "tr")[0]?.slug, "fk-orani");
    assert.equal(searchAtlasConcepts("TTM", "tr")[0]?.slug, "ttm-son-12-ay");
    assert.equal(searchAtlasConcepts("reel getiri", "tr")[0]?.slug, "reel-getiri");
    assert.equal(searchAtlasConcepts("RSI", "tr")[0]?.slug, "rsi");
    assert.equal(searchAtlasConcepts("enflasyon", "tr")[0]?.slug, "reel-getiri");
    assert.equal(searchAtlasConcepts("banka", "tr").some((c) => c.slug === "banka-ve-sanayi-oranlari"), true);
    assert.equal(searchAtlasConcepts("dividend", "en")[0]?.slug, "temettu-verimi");
  });
});

describe("assistant hand-off", () => {
  test("every concept has a per-stock question with a ticker slot in all locales", () => {
    for (const concept of ATLAS_CONCEPTS) {
      for (const locale of ["tr", "en", "fr"] as const) {
        assert.equal(concept.askTicker[locale].split("{t}").length, 2, `${concept.slug} askTicker ${locale}`);
        if (concept.example) assert.ok(concept.example[locale].trim().length > 0, `${concept.slug} example ${locale}`);
        const prompts = atlasAskPrompts(concept, locale, "ASELS");
        assert.equal(prompts.length, 3);
        assert.equal(new Set(prompts).size, 3);
        assert.ok(prompts.every((prompt) => prompt.length <= 500 && !prompt.includes("{")), concept.slug);
        assert.ok(prompts[2].includes("ASELS"));
      }
    }
  });

  test("normalises typed tickers and falls back to the default", () => {
    assert.equal(normalizeAskTicker(" asels "), "ASELS");
    assert.equal(normalizeAskTicker("isctr"), "ISCTR");
    assert.equal(normalizeAskTicker("a"), null);
    assert.equal(normalizeAskTicker("THY AO"), null);
    const concept = getAtlasConcept("rsi")!;
    assert.ok(atlasTickerQuestion(concept, "tr", "garan").startsWith("GARAN"));
    assert.ok(atlasTickerQuestion(concept, "tr", "??").startsWith("THYAO"));
  });

  test("resolves the concept of a detail page path only", () => {
    assert.equal(atlasConceptFromPath("/atlas/fk-orani")?.slug, "fk-orani");
    assert.equal(atlasConceptFromPath("/atlas/fk-orani/")?.slug, "fk-orani");
    assert.equal(atlasConceptFromPath("/atlas"), null);
    assert.equal(atlasConceptFromPath("/atlas/yok"), null);
    assert.equal(atlasConceptFromPath("/hisse/THYAO"), null);
  });
});

describe("the scorecard as Atlas describes it", () => {
  const LOCALES = ["tr", "en", "fr"] as const;
  const card = getAtlasConcept("analiz-karnesi")!;
  const growth = getAtlasConcept("buyume-oranlari")!;
  const cutOffs = (id: string) => SCORE_AREAS.flatMap((area) => area.metrics).find((metric) => metric.id === id)!.thresholds;
  /** Percentages of the text in order, "−%10" and "−10 %" alike. */
  const percents = (text: string) =>
    [...text.matchAll(/([−-]?)(?:%(\d+)|(\d+)\s?%)/g)].map((m) => Number(m[2] ?? m[3]) * (m[1] ? -1 : 1));

  test("quotes the real cut-offs", () => {
    for (const locale of LOCALES) {
      assert.deepEqual(percents(growth.methodology[locale]), [...cutOffs("revGrowth")], `growth ${locale}`);
      assert.deepEqual(percents(card.methodology[locale]), [...cutOffs("roe"), ...cutOffs("revGrowth")], `card ${locale}`);
      const pe = card.methodology[locale].match(/(?:F\/K|P\/E|PER)[^(]*/)![0];
      for (const cutOff of cutOffs("pe")) assert.match(pe, new RegExp(`\\b${cutOff}\\b`), `P/E ${cutOff} ${locale}`);
    }
    assert.deepEqual(cutOffs("niGrowth"), cutOffs("revGrowth"));
  });

  test("gives the formula of real growth: subtracting CPI would lead to another score", () => {
    const score = (real: number) => scoreOnScale(real, { direction: "higher", thresholds: cutOffs("revGrowth") });
    assert.equal(score(realGrowth(40, 30)), 3);
    assert.equal(score(40 - 30), 4);
    for (const locale of LOCALES) {
      for (const concept of [growth, card]) {
        assert.match(concept.methodology[locale], /\(1 \+ [^)]+\) \/ \(1 \+ [^)]*(?:TÜFE|CPI|IPC)[^)]*\) − 1/, `${concept.slug} ${locale}`);
      }
    }
  });

  test("names four areas, the minimum of three and an example that adds up", () => {
    assert.equal(SCORE_AREAS.length, 4);
    assert.equal(MIN_AREAS, 3);
    const words = { tr: ["dört başlık", "Üçten az"], en: ["four headings", "fewer than three"], fr: ["quatre rubriques", "moins de trois"] };
    for (const locale of LOCALES) {
      assert.ok(card.intro[locale].includes(words[locale][0]), locale);
      assert.ok(card.points[locale][1].includes(words[locale][1]), locale);
      const [, terms, divisor, result] = card.example![locale].match(/\(([\d +]+)\) \/ (\d) = (\d[.,]\d)/)!;
      const scores = terms.split("+").map(Number);
      assert.equal(scores.length, SCORE_AREAS.length);
      assert.equal(Number(divisor), scores.length);
      assert.equal(Number(result.replace(",", ".")), scores.reduce((sum, score) => sum + score, 0) / scores.length);
    }
  });

  test("the technical summary is not part of the card", () => {
    const technical = getAtlasConcept("teknik-ozet")!;
    const names = { tr: /karne/i, en: /scorecard/i, fr: /bulletin/i };
    for (const locale of LOCALES) {
      assert.doesNotMatch(`${technical.intro[locale]} ${technical.methodology[locale]}`, names[locale]);
      assert.doesNotMatch(`${card.cardDesc[locale]} ${card.intro[locale]} ${card.methodology[locale]} ${card.source[locale]}`, /tekni|techni|TradingView/i);
    }
  });
});
