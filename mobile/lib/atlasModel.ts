import {
  ATLAS_CATEGORIES,
  ATLAS_CATEGORY_LABELS,
  ATLAS_CONCEPTS,
  searchAtlasConcepts,
  type AtlasAction,
  type AtlasCategory,
  type AtlasConcept,
} from "../../dashboard/src/lib/atlas.ts";

export interface AtlasSection {
  category: AtlasCategory;
  title: string;
  concepts: AtlasConcept[];
}

/** The whole atlas as chapters, one per category, in the site's order. */
export const ATLAS_SECTIONS: readonly AtlasSection[] = ATLAS_CATEGORIES.map((category) => ({
  category,
  title: ATLAS_CATEGORY_LABELS[category].tr,
  concepts: ATLAS_CONCEPTS.filter((concept) => concept.category === category),
})).filter((section) => section.concepts.length > 0);

/** Matches ranked best first, or null when nothing is typed and the chapters should show. */
export function searchAtlas(query: string): AtlasConcept[] | null {
  return query.trim() ? searchAtlasConcepts(query, "tr", ATLAS_CONCEPTS.length) : null;
}

/** Previous and next concept in reading order, which is the order the list shows them in. */
export function atlasNeighbours(slug: string): { previous: AtlasConcept | null; next: AtlasConcept | null } {
  const order = ATLAS_SECTIONS.flatMap((section) => section.concepts);
  const index = order.findIndex((concept) => concept.slug === slug);
  if (index < 0) return { previous: null, next: null };
  return { previous: order[index - 1] ?? null, next: order[index + 1] ?? null };
}

/** One line per formula: the registry joins two of them with a spaced "·" for wide screens. */
export function formulaLines(formula: string): string[] {
  return formula
    .split(/\s{2,}·\s{2,}/)
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter(Boolean);
}

/** Drops the site path some labels end with: "Enflasyon verisi (/makro)" → "Enflasyon verisi". */
export function actionLabel(label: string): string {
  return label.replace(/\s*\(\/[^)]*\)\s*$/, "");
}

/** The registry marks code with backticks, which plain text would show as they are. */
export function plainText(text: string): string {
  return text.replace(/`/g, "");
}

/** Site instructions for the chart's currency menu, which the app's charts do not have. */
const NEEDS_UNIT_MENU = /birim (menü|seçici)/i;
const SCORECARD = /karne/i;

/** The concept's links as they apply in the app; the texts and targets were written for the site. */
export function atlasActions(concept: AtlasConcept): AtlasAction[] {
  return concept.actions
    .filter((action) => !NEEDS_UNIT_MENU.test(`${action.label.tr} ${action.description.tr}`))
    .map((action) =>
      // The site shows the scorecard on the overview, the app on its own tab.
      SCORECARD.test(action.label.tr) ? { ...action, href: action.href.replace(/^\/hisse\//, "/analiz/") } : action,
    );
}
