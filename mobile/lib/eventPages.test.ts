import assert from "node:assert/strict";
import { test } from "node:test";
import type { EventItemPayload } from "./api.ts";
import { EVENTS_PAGE_SIZE, withFirstPage, withNextPage } from "./eventPages.ts";

/** Disclosures `from`…`to`, newest (highest number) first. */
function feed(from: number, to: number): EventItemPayload[] {
  return Array.from({ length: from - to + 1 }, (_, i) => ({
    id: `e${from - i}`,
    published_at: new Date(Date.UTC(2026, 11, 1) + (from - i) * 60_000).toISOString(),
  }));
}
const ids = (items: EventItemPayload[]) => items.map((item) => item.id);

test("pages are appended until one comes back short", () => {
  const first = withFirstPage(null, "k", feed(120, 71));
  assert.equal(first.items.length, EVENTS_PAGE_SIZE);
  assert.deepEqual([first.nextOffset, first.hasMore], [50, true]);
  const second = withNextPage(first, 50, feed(70, 21));
  assert.deepEqual([second.nextOffset, second.hasMore], [100, true]);
  const third = withNextPage(second, 100, feed(20, 1));
  assert.equal(third.hasMore, false);
  assert.deepEqual(ids(third.items), ids(feed(120, 1)));
});

test("a short first page has nothing more to load", () => {
  assert.equal(withFirstPage(null, "k", feed(3, 1)).hasMore, false);
});

test("disclosures published in between do not repeat or reorder the list", () => {
  const first = withFirstPage(null, "k", feed(120, 71));
  // 60 newer ones arrived: offset 50 now starts with 10 of them and repeats 40 loaded ones.
  const page = [...feed(130, 121), ...feed(120, 81)];
  const second = withNextPage(first, 50, page);
  assert.deepEqual(ids(second.items), ids(feed(130, 71)));
  assert.equal(second.nextOffset, 100);
});

test("a refresh keeps the loaded older pages only when it reaches them", () => {
  const loaded = withNextPage(withFirstPage(null, "k", feed(120, 71)), 50, feed(70, 21));
  const near = withFirstPage(loaded, "k", feed(125, 76));
  assert.deepEqual(ids(near.items), ids(feed(125, 21)));
  assert.deepEqual([near.nextOffset, near.hasMore], [105, true]);
  const far = withFirstPage(loaded, "k", feed(300, 251));
  assert.equal(far.items.length, EVENTS_PAGE_SIZE);
  assert.equal(far.nextOffset, 50);
});

test("another filter starts over", () => {
  const loaded = withFirstPage(null, "k", feed(120, 71));
  assert.deepEqual(ids(withFirstPage(loaded, "k2", feed(120, 71)).items), ids(feed(120, 71)));
  assert.equal(withFirstPage(loaded, "k2", []).items.length, 0);
});
