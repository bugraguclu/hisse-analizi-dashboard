import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import robots from "../app/robots.ts";
import sitemap from "../app/sitemap.ts";

afterEach(() => {
  mock.restoreAll();
});

test("robots.txt opens the pages and their data, closes the rest of /api, names the sitemap", () => {
  const { rules, sitemap: address } = robots();
  assert.ok(!Array.isArray(rules));
  const allow = rules.allow as string[];
  assert.equal(allow[0], "/");
  assert.equal(rules.disallow, "/api/");
  for (const path of allow.slice(1)) assert.match(path, /^\/api\/[a-z]+$/);
  for (const closed of ["me", "push", "assistant", "stats", "admin"]) assert.ok(!allow.includes(`/api/${closed}`));
  assert.match(String(address), /^https?:\/\/[^/]+\/sitemap\.xml$/);
});

test("sitemap keeps the fixed pages while the API is down and adds one page per stock when it answers", async () => {
  mock.method(console, "error", () => {});
  mock.timers.enable({ apis: ["Date"], now: 0 });
  try {
    // The shared directory asks the first time (now >= 0) and again after its retry pause.
    const fetchMock = mock.method(globalThis, "fetch", async () => new Response("", { status: 503 }));
    const fixed = (await sitemap()).map((entry) => entry.url);
    assert.ok(fixed.length >= 80);
    assert.ok(!fixed.some((url) => url.includes("/hisse/")));

    fetchMock.mock.mockImplementation(async () => Response.json({ companies: [{ symbol: "THYAO", name: "Türk Hava Yolları" }, { symbol: "AEFES", name: "Anadolu Efes" }] }));
    mock.timers.setTime(120_000);
    const urls = (await sitemap()).map((entry) => entry.url);
    assert.deepEqual(urls.slice(0, fixed.length), fixed);
    assert.deepEqual(urls.slice(fixed.length).map((url) => new URL(url).pathname), ["/hisse/AEFES", "/hisse/THYAO"]);
    assert.equal(new Set(urls).size, urls.length);
  } finally {
    mock.timers.reset();
  }
});
