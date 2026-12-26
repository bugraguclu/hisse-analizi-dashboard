import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, mock, test } from "node:test";
import { createCompanyDirectory, parseCompanies } from "./company-directory.ts";

const PAYLOAD = { count: 2, companies: [{ symbol: "THYAO", name: "Türk Hava Yolları" }, { symbol: "GARAN", name: "Garanti BBVA" }] };
const HOUR = 60 * 60 * 1000;

beforeEach(() => {
  mock.method(console, "error", () => {});
});
afterEach(() => {
  mock.restoreAll();
});

test("parseCompanies keeps valid tickers and tolerates bad rows", () => {
  const names = parseCompanies({
    companies: [{ symbol: " thyao ", name: "Türk Hava Yolları" }, { symbol: "A/B", name: "x" }, null, { name: "y" }, { symbol: "ASELS", name: null }],
  });
  assert.deepEqual([...names], [["THYAO", "Türk Hava Yolları"], ["ASELS", ""]]);
  for (const bad of [null, "x", [], { companies: "x" }]) assert.equal(parseCompanies(bad).size, 0);
});

describe("createCompanyDirectory", () => {
  test("concurrent callers share one request and the list is reused while fresh", async () => {
    let time = 0;
    const fetchImpl = mock.fn(async () => Response.json(PAYLOAD));
    const names = createCompanyDirectory({ fetchImpl, now: () => time });
    const [a, b] = await Promise.all([names(1000), names(1000)]);
    assert.equal(a.get("THYAO"), "Türk Hava Yolları");
    assert.equal(b, a);
    time = 5 * HOUR;
    await names(1000);
    assert.equal(fetchImpl.mock.callCount(), 1);
  });

  test("keeps the last list when a later refresh fails", async () => {
    let time = 0;
    let up = true;
    const fetchImpl = mock.fn(async () => (up ? Response.json(PAYLOAD) : new Response("", { status: 503 })));
    const names = createCompanyDirectory({ fetchImpl, now: () => time });
    await names(1000);
    up = false;
    time = 7 * HOUR;
    assert.equal((await names(1000)).size, 2);
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal((await names(1000)).size, 2);
    assert.equal(fetchImpl.mock.callCount(), 2);
  });

  test("an unreachable API gives an empty list and is not asked again right away", async () => {
    let time = 0;
    const fetchImpl = mock.fn(async (): Promise<Response> => {
      throw new Error("connect ECONNREFUSED");
    });
    const names = createCompanyDirectory({ fetchImpl, now: () => time });
    assert.equal((await names(1000)).size, 0);
    await names(1000);
    assert.equal(fetchImpl.mock.callCount(), 1);
    time = 61_000;
    await names(1000);
    assert.equal(fetchImpl.mock.callCount(), 2);
  });

  test("an empty answer never replaces a good list", async () => {
    let time = 0;
    let payload: unknown = PAYLOAD;
    const names = createCompanyDirectory({ fetchImpl: async () => Response.json(payload), now: () => time });
    await names(1000);
    payload = { companies: [] };
    time = 7 * HOUR;
    await names(1000);
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal((await names(1000)).size, 2);
  });

  test("a hanging API holds the caller only for its wait", async () => {
    const names = createCompanyDirectory({ fetchImpl: () => new Promise<Response>(() => {}) });
    assert.equal((await names(5)).size, 0);
  });
});
