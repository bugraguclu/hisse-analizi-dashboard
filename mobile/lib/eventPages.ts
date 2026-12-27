/** Paging of the KAP feed: which disclosures are loaded and where the next page starts. */

import type { EventItemPayload } from "./api.ts";
import { parseIsoOrEpoch } from "./format.ts";

export const EVENTS_PAGE_SIZE = 50;

export interface EventPages {
  /** Filters the pages were loaded for. */
  key: string;
  items: EventItemPayload[];
  nextOffset: number;
  hasMore: boolean;
}

function without(items: readonly EventItemPayload[], known: readonly EventItemPayload[]): EventItemPayload[] {
  const ids = new Set(known.map((item) => String(item.id)));
  return items.filter((item) => !ids.has(String(item.id)));
}

/**
 * A new first page. Older pages stay loaded while the new page still reaches them;
 * otherwise the disclosures in between would be missing without a sign.
 */
export function withFirstPage(prev: EventPages | null, key: string, page: EventItemPayload[]): EventPages {
  const full = page.length >= EVENTS_PAGE_SIZE;
  if (full && prev?.key === key) {
    const older = without(prev.items, page);
    if (older.length < prev.items.length) {
      const items = [...page, ...older];
      return { key, items, nextOffset: items.length, hasMore: prev.hasMore };
    }
  }
  return { key, items: page, nextOffset: page.length, hasMore: full };
}

/** Appends the page requested at `offset`; new disclosures shift the offsets, so pages may overlap. */
export function withNextPage(prev: EventPages, offset: number, page: EventItemPayload[]): EventPages {
  const time = (item: EventItemPayload) => parseIsoOrEpoch(item.published_at ?? null) ?? -Infinity;
  const items = [...prev.items, ...without(page, prev.items)];
  return {
    ...prev,
    // Stable: items published at the same moment keep the server's order.
    items: items.sort((a, b) => (time(a) === time(b) ? 0 : time(b) - time(a))),
    nextOffset: offset + page.length,
    hasMore: page.length >= EVENTS_PAGE_SIZE,
  };
}
