import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { mobileApi, MobileApiError, requestJson } from "./api.ts";

const originalFetch = globalThis.fetch;
const originalBase = process.env.EXPO_PUBLIC_API_URL;
const requests: URL[] = [];
let responses: Record<string, unknown>;

beforeEach(() => {
  requests.length = 0;
  responses = {};
  process.env.EXPO_PUBLIC_API_URL = "https://example.test/api";
  globalThis.fetch = async (input, init) => {
    const url = new URL(String(input));
    requests.push(url);
    init?.signal?.throwIfAborted();
    const data = responses[url.pathname];
    return data === undefined ? new Response(null, { status: 404 }) : Response.json(data);
  };
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalBase === undefined) delete process.env.EXPO_PUBLIC_API_URL;
  else process.env.EXPO_PUBLIC_API_URL = originalBase;
});

test("market screen consumes the backend index quote fields", async () => {
  responses["/api/market/indices"] = { indices: ["XU100"], quotes: [{ symbol: "XU100", last: 10000, change_percent: -0.5, timestamp: 1798210800 }] };
  // The time shown is the quote's own, not the moment of the download.
  assert.deepEqual(await mobileApi.marketOverview(), { updated_at: "2026-12-25T15:00:00.000Z", indices: [{ code: "XU100", name: "XU100", price: 10000, change_pct: -0.5 }] });
});

test("stock screen combines snapshot, company name and financial ratios", async () => {
  responses["/api/market/snapshot"] = { symbols: ["THYAO"], snapshot: { THYAO: { last_price: 310, change_percent: 1.2 } } };
  responses["/api/companies/THYAO"] = { display_name: "Türk Hava Yolları" };
  responses["/api/financials/ratios"] = [{ pe_ratio: 5.5, pb_ratio: 0.8 }];
  assert.deepEqual(await mobileApi.stockSummary("THYAO"), { ticker: "THYAO", name: "Türk Hava Yolları", close: 310, change_pct: 1.2, pe: 5.5, pb: 0.8 });
  assert.equal(requests.find((url) => url.pathname.endsWith("snapshot"))?.searchParams.get("symbols"), "THYAO");
});

test("missing company fundamentals do not hide an available stock quote", async () => {
  responses["/api/market/snapshot"] = { snapshot: { THYAO: { last_price: 310, change_percent: 1.2 } } };
  const summary = await mobileApi.stockSummary("THYAO");
  assert.equal(summary.close, 310);
  assert.equal(summary.pe, null);
});

test("events screen consumes the backend array and preserves filters", async () => {
  responses["/api/events"] = [{ id: "event-1", ticker: "THYAO", title: "Finansal rapor", severity: "WATCH" }];
  const data = await mobileApi.events({ ticker: "THYAO", severity: "watch" });
  assert.equal(data.items[0].id, "event-1");
  assert.equal(data.items[0].title, "Finansal rapor");
  assert.equal(requests[0].searchParams.get("severity"), "watch");
});

test("later pages of the KAP feed are asked for by offset", async () => {
  responses["/api/events"] = [];
  await mobileApi.events({ limit: 50, offset: 100 });
  assert.equal(requests[0].search, "?limit=50&offset=100");
});

test("HTTP failures are surfaced and an already cancelled request stays cancelled", async () => {
  await assert.rejects(mobileApi.marketOverview(), (error: unknown) => error instanceof MobileApiError && error.status === 404);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(mobileApi.marketOverview(controller.signal), { name: "AbortError" });
});

test("failed extras parts are reported, while a 404 (nothing for this symbol) is not", async () => {
  globalThis.fetch = async (input) => {
    const url = new URL(String(input));
    requests.push(url);
    if (url.pathname.endsWith("/dividends")) return new Response(null, { status: 503 });
    if (url.pathname.endsWith("/recommendations") || url.pathname.endsWith("/price-targets")) {
      return new Response(null, { status: 500 });
    }
    if (url.pathname.startsWith("/api/news/")) return new Response(null, { status: 404 });
    return Response.json([]);
  };
  const extras = await mobileApi.stockOverviewExtras("THYAO");
  assert.deepEqual(extras.failed, ["dividends", "analyst"]);
});

/** Every request fails with 500 except the paths listed in `ok`; a listed `null` answers 404. */
function failExcept(ok: Record<string, unknown>) {
  globalThis.fetch = async (input) => {
    const { pathname } = new URL(String(input));
    if (!(pathname in ok)) return new Response(null, { status: 500 });
    return ok[pathname] === null ? new Response(null, { status: 404 }) : Response.json(ok[pathname]);
  };
}

test("missing ratios are reported as failed only when a ratio request broke", async () => {
  const snapshot = { snapshot: { THYAO: { last_price: 310 } } };
  failExcept({ "/api/market/snapshot": snapshot });
  const broken = await mobileApi.stockAnalysisOverview("THYAO");
  assert.equal(broken.quote?.last, 310);
  assert.deepEqual([broken.ratios, broken.failed], [null, ["ratios"]]);

  failExcept({ "/api/market/snapshot": snapshot, "/api/fundamentals/THYAO/live-ratios": null, "/api/financials/ratios": [] });
  assert.deepEqual((await mobileApi.stockAnalysisOverview("THYAO")).failed, []);

  failExcept({ "/api/market/snapshot": snapshot, "/api/financials/ratios": [{ pe_ratio: 5.5, period: "2026/09" }] });
  const fromDb = await mobileApi.stockAnalysisOverview("THYAO");
  assert.equal(fromDb.ratios?.values.pe_ratio, 5.5);
  assert.deepEqual(fromDb.failed, []);
});

test("failed parts of the technical data are reported", async () => {
  failExcept({ "/api/technical/THYAO/moving-averages": { sma: { "20": 300 }, ema: { "20": 301 } } });
  const technical = await mobileApi.stockTechnical("THYAO");
  assert.equal(technical.movingAverages.length, 1);
  assert.deepEqual(technical.failed, ["signals", "timeframes", "pivots"]);

  failExcept({ "/api/technical/THYAO/pivots": null, "/api/technical/THYAO/signals/all-timeframes": {} });
  assert.deepEqual((await mobileApi.stockTechnical("THYAO")).failed, ["signals", "movingAverages"]);
});

test("stock news keeps the tickers and the other outlets' copies, newest first", async () => {
  globalThis.fetch = async (input) => {
    if (!new URL(String(input)).pathname.startsWith("/api/news/")) return Response.json([]);
    const story = (title: string, day: string) => ({ title, published_at: `2026-12-${day}T09:00:00Z`, tickers: ["THYAO", "PGSUS"] });
    return Response.json({
      news: [story("Eski", "20"), { ...story("Yeni", "24"), also: [{ title: "Kopya", source: "B" }] }],
    });
  };
  const { news } = await mobileApi.stockOverviewExtras("THYAO");
  assert.deepEqual(news.map((item) => item.title), ["Yeni", "Eski"]);
  assert.deepEqual(news[0].tickers, ["THYAO", "PGSUS"]);
  assert.deepEqual(news[0].also.map((copy) => copy.source), ["B"]);
});

test("pull-to-refresh refetches the screener universe instead of reusing a finished response", async () => {
  responses["/api/market/screener/universe"] = { rows: [] };
  await mobileApi.screenerUniverse(undefined, { force: true });
  await mobileApi.screenerUniverse();
  assert.equal(requests.length, 1, "a normal call within 45 s reuses the response");
  await mobileApi.screenerUniverse(undefined, { force: true });
  assert.equal(requests.length, 2, "a forced call goes to the server again");
});

test("a stock row without its symbol is left out instead of crashing the lists", async () => {
  responses["/api/market/screener/universe"] = { rows: [{ symbol: "THYAO" }, { symbol: null }, null] };
  const { rows } = await mobileApi.screenerUniverse(undefined, { force: true });
  assert.deepEqual(rows.map((row) => row.symbol), ["THYAO"]);
});

test("requestJson sends method, JSON body and headers, and resolves 204 to null", async () => {
  let sent: RequestInit | undefined;
  globalThis.fetch = async (_input, init) => {
    sent = init;
    return new Response(null, { status: 204 });
  };
  const result = await requestJson<null>("/me/notes/THYAO", {
    method: "PUT",
    body: { text: "not", base_version: 2 },
    headers: { "X-Device-Key": "k" },
  });
  assert.equal(result, null);
  assert.equal(sent?.method, "PUT");
  assert.equal(sent?.body, '{"text":"not","base_version":2}');
  assert.deepEqual(sent?.headers, {
    Accept: "application/json",
    "Content-Type": "application/json",
    "X-Device-Key": "k",
  });
});

test("plain reads stay GET requests without a body or content type", async () => {
  let sent: RequestInit | undefined;
  globalThis.fetch = async (_input, init) => {
    sent = init;
    return Response.json({ ok: true });
  };
  assert.deepEqual(await requestJson("/health"), { ok: true });
  assert.equal(sent?.method, "GET");
  assert.equal(sent?.body, undefined);
  assert.deepEqual(sent?.headers, { Accept: "application/json" });
});

test("a conflict exposes the backend code and the current record, including a deleted one", async () => {
  let current: unknown = { version: 3 };
  globalThis.fetch = async () =>
    Response.json({ detail: "Kayıt değişti.", code: "version_conflict", current }, { status: 409 });
  const conflict = async () => {
    try {
      await requestJson("/me/alerts/1", { method: "PUT", body: {} });
    } catch (error) {
      assert.ok(error instanceof MobileApiError);
      return error;
    }
    return assert.fail("expected a conflict");
  };
  const changed = await conflict();
  assert.deepEqual(
    [changed.status, changed.message, changed.code, changed.apiCode, changed.current],
    [409, "Kayıt değişti.", "http", "version_conflict", { version: 3 }],
  );
  current = null;
  assert.equal((await conflict()).current, null);
});

test("a rate limit exposes Retry-After; a non-JSON error has no backend code", async () => {
  globalThis.fetch = async () => new Response("<html>", { status: 429, headers: { "Retry-After": "12" } });
  await assert.rejects(requestJson("/assistant/status"), (error: unknown) => {
    assert.ok(error instanceof MobileApiError);
    assert.deepEqual([error.message, error.retryAfter, error.apiCode, error.current], ["HTTP 429", 12, null, undefined]);
    return true;
  });
});
