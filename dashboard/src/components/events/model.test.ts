import assert from "node:assert/strict";
import { register } from "node:module";
import { test } from "node:test";

// model.ts takes its code lists from a .tsx component, which node cannot load: stub that
// one and resolve the other aliases the bundler way.
register(
  "data:text/javascript," +
    encodeURIComponent(`
      const src = ${JSON.stringify(new URL("../../", import.meta.url).href)};
      const badge = "data:text/javascript," + encodeURIComponent(
        "export const CATEGORY_CODES = []; export const SEVERITY_LEVELS = []; export const toCategoryKey = () => null; export const toSeverity = () => null;");
      export async function resolve(s, c, next) {
        if (s === "@/components/shared/SeverityBadge") return { url: badge, shortCircuit: true };
        if (s.startsWith("@/")) s = src + s.slice(2);
        if (/^(\\.|file:)/.test(s) && !/\\.\\w+$/.test(s)) { try { return await next(s + ".ts", c); } catch {} }
        return next(s, c);
      }`),
);
const { MAX_QUERY_LENGTH, parseEventsParams } = await import("./model.ts");

test("a search from a shared link is cut to what the API accepts", () => {
  assert.equal(MAX_QUERY_LENGTH, 100);
  assert.equal(parseEventsParams(new URLSearchParams({ q: "a".repeat(120) })).q.length, 100);
  assert.equal(parseEventsParams(new URLSearchParams({ q: " pay geri alım " })).q, "pay geri alım");
});
