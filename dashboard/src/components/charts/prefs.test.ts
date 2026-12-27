import assert from "node:assert/strict";
import test from "node:test";
import "../../lib/testing/alias-hooks.ts";

const KEY = "hisse.chart.overview.v2";
const stored = new Map<string, string>();
let full = false;
const page = Object.assign(new EventTarget(), {
  localStorage: {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => {
      if (full) throw new DOMException("full", "QuotaExceededError");
      stored.set(key, value);
    },
  },
});
(globalThis as { window?: unknown }).window = page;
const { chartPrefsStore } = await import("./prefs.ts");

test("a choice made while storage is full counts until another tab saves a newer one", () => {
  let changes = 0;
  const unsubscribe = chartPrefsStore.subscribe(() => (changes += 1));
  chartPrefsStore.write(KEY, "candles");
  full = true;
  chartPrefsStore.write(KEY, "line");
  assert.equal(stored.get(KEY), "candles");
  assert.equal(chartPrefsStore.read(KEY), "line");

  full = false;
  stored.set(KEY, "area");
  page.dispatchEvent(Object.assign(new Event("storage"), { key: KEY }));
  assert.equal(chartPrefsStore.read(KEY), "area");
  assert.equal(changes, 3);

  full = true;
  chartPrefsStore.write(KEY, "bars");
  full = false;
  chartPrefsStore.write(KEY, "line");
  stored.delete(KEY);
  assert.equal(chartPrefsStore.read(KEY), null, "a stored choice leaves nothing behind in memory");
  unsubscribe();
});
