import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, test } from "node:test";
import { clearApiMeta, latestFor } from "./api-meta.ts";
import { ApiError, REQUEST_TIMEOUT_MS, api, isApiError, seg, serverDetail } from "./api.ts";

const originalFetch = globalThis.fetch;

beforeEach(() => {
  clearApiMeta();
});

afterEach(() => {
  globalThis.fetch = originalFetch;
});

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

describe("api client metadata, headers, timeouts and encoding", () => {
  test("REQUEST_TIMEOUT_MS stays above the 30 s proxy timeout", () => {
    assert.ok(REQUEST_TIMEOUT_MS >= 35_000, `expected REQUEST_TIMEOUT_MS >= 35000, got ${REQUEST_TIMEOUT_MS}`);
  });

  test("records X-Data-Meta and X-Data-* headers on list endpoints without altering array payloads", async () => {
    const seenUrls: string[] = [];
    globalThis.fetch = (async (input: string | URL | Request) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      seenUrls.push(url);
      if (url.includes("/financials/ratios")) {
        return jsonResponse(
          [{ id: "r1", period: "2026/06", basis: "ttm", roe: 24.1, calculated_at: "2026-11-25T07:00:00Z" }],
          200,
          {
            "X-Data-Meta": JSON.stringify({
              source: "kap+isyatirim",
              as_of: "2026/06",
              fetched_at: "2026-11-25T07:00:00Z",
              served_from: "store",
              stale: false,
            }),
            "X-Data-Source": "kap+isyatirim",
            "X-Data-Served-From": "store",
            "X-Data-Stale": "false",
          },
        );
      }
      return jsonResponse(
        [{ id: "p1", ticker: "THYAO", source: "tradingview", trading_date: "2026-11-24", interval: "1d", fetched_at: "2026-11-25T07:00:00Z" }],
        200,
        {
          "X-Data-Source": "tradingview",
          "X-Data-Served-From": "stale",
          "X-Data-Stale": "true",
          "X-Data-As-Of": "2026-11-24",
          "X-Data-Delay-Seconds": "900",
        },
      );
    }) as typeof fetch;

    const ratios = await api.financialRatios("THYAO");
    assert.equal(ratios.length, 1);
    assert.equal(ratios[0].basis, "ttm");
    const ratiosMeta = latestFor("/financials/ratios?ticker=THYAO")?.meta as Record<string, unknown>;
    assert.equal(ratiosMeta?.source, "kap+isyatirim");
    assert.equal(ratiosMeta?.as_of, "2026/06");
    assert.equal(ratiosMeta?.stale, false);

    const prices = await api.prices("THYAO", 30);
    assert.equal(prices.length, 1);
    const pricesMeta = latestFor("/prices?ticker=THYAO&limit=30")?.meta as Record<string, unknown>;
    assert.equal(pricesMeta?.source, "tradingview");
    assert.equal(pricesMeta?.served_from, "stale");
    assert.equal(pricesMeta?.stale, true);
    assert.equal(pricesMeta?.delay_seconds, 900);
    assert.equal(seenUrls.length, 2);
  });

  test("eventsPage routes through request(): X-Total-Count handling, meta recording and error mapping", async () => {
    let mode: "header" | "missingHeader" | "badHeader" | "invalidJson" | "upstreamError" | "http422" = "header";
    globalThis.fetch = (async () => {
      if (mode === "header") {
        return jsonResponse([{ id: "e1", event_type: "KAP_DISCLOSURE", source_code: "kap", severity: "HIGH", is_notifiable: true, created_at: "2026-11-25T07:00:00Z" }], 200, {
          "X-Total-Count": "42",
          "X-Data-Source": "kap",
          "X-Data-Served-From": "store",
          "X-Data-Stale": "false",
        });
      }
      if (mode === "missingHeader") {
        return jsonResponse([{ id: "e1" }, { id: "e2" }], 200);
      }
      if (mode === "badHeader") {
        return jsonResponse([{ id: "e1" }], 200, { "X-Total-Count": "not-a-number" });
      }
      if (mode === "invalidJson") {
        return new Response("not json", { status: 200, headers: { "content-type": "text/plain" } });
      }
      if (mode === "upstreamError") {
        return jsonResponse({ error: "KAP geçici olarak yanıt vermiyor" }, 200);
      }
      return jsonResponse({ detail: [{ msg: "limit must be <= 200" }] }, 422);
    }) as typeof fetch;

    const page1 = await api.eventsPage({ ticker: "THYAO", limit: 10 });
    assert.equal(page1.items.length, 1);
    assert.equal(page1.total, 42);
    assert.equal((latestFor("/events?ticker=THYAO&limit=10")?.meta as { source: string })?.source, "kap");

    // Missing X-Total-Count must fall back to items.length (NOT 0 from Number(null)).
    mode = "missingHeader";
    const page2 = await api.eventsPage({ ticker: "GARAN" });
    assert.equal(page2.total, 2);

    mode = "badHeader";
    const page3 = await api.eventsPage({ ticker: "SISE" });
    assert.equal(page3.total, 1);

    mode = "invalidJson";
    await assert.rejects(
      () => api.eventsPage({ ticker: "THYAO" }),
      (err: unknown) => isApiError(err) && err.code === "invalid_response" && err.status === 200 && serverDetail(err) === undefined,
    );

    mode = "upstreamError";
    await assert.rejects(
      () => api.eventsPage({ ticker: "THYAO" }),
      (err: unknown) => isApiError(err) && err.code === "upstream_error" && err.status === 502,
    );

    mode = "http422";
    await assert.rejects(
      () => api.eventsPage({ limit: 999 }),
      (err: unknown) => isApiError(err) && err.status === 422 && err.isClientError && serverDetail(err)?.includes("limit must be <= 200") === true,
    );
  });

  test("eventsPage and other requests enforce REQUEST_TIMEOUT_MS and preserve caller AbortSignal cancellation", async (t) => {
    t.mock.timers.enable({ apis: ["setTimeout"] });

    globalThis.fetch = ((_input: string | URL | Request, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        const onAbort = () => reject(new DOMException("Aborted", "AbortError"));
        if (init?.signal?.aborted) onAbort();
        else init?.signal?.addEventListener("abort", onAbort, { once: true });
      })) as typeof fetch;

    const pendingTimeout = api.eventsPage({ ticker: "THYAO" });
    t.mock.timers.tick(REQUEST_TIMEOUT_MS + 10);
    await assert.rejects(
      () => pendingTimeout,
      (err: unknown) => err instanceof ApiError && err.code === "timeout" && err.status === null,
    );

    // Caller abort rethrows cancellation error (not wrapped as timeout/network ApiError).
    const caller = new AbortController();
    const pendingCancel = api.eventsPage({ ticker: "THYAO" }, caller.signal);
    caller.abort();
    await assert.rejects(
      () => pendingCancel,
      (err: unknown) => !isApiError(err) && err instanceof Error && err.name === "AbortError",
    );
  });

  test("seg() encodes unsafe path segments and query params across all endpoints", async () => {
    assert.equal(seg(" THY/AO?x=1 "), "THY%2FAO%3Fx%3D1");

    const urls: string[] = [];
    globalThis.fetch = (async (input: string | URL | Request) => {
      urls.push(String(input));
      return jsonResponse({});
    }) as typeof fetch;

    await api.company(" THY/AO ");
    await api.eventDetail("evt/1#2");
    await api.rsi("THY/AO", 14);
    await api.liveRatios("A B");
    await api.tickerNews("A/B", 24);
    await api.fx("US/D");
    await api.tickerHistory("THY/AO", "1mo");
    await api.prices("A&B", 30);
    await api.financialRatios("A&B");
    await api.scanner("rsi&bad");
    await api.dataStatus();
    await api.dataQuality({ status: "fail", check: "freshness.quotes", limit: 25 });

    assert.deepEqual(urls, [
      "/api/companies/THY%2FAO",
      "/api/events/evt%2F1%232",
      "/api/technical/THY%2FAO/rsi?period=14",
      "/api/fundamentals/A%20B/live-ratios",
      "/api/news/A%2FB?hours=24",
      "/api/macro/fx/US%2FD",
      "/api/market/ticker/THY%2FAO/history?period=1mo",
      "/api/prices?ticker=A%26B&limit=30",
      "/api/financials/ratios?ticker=A%26B",
      "/api/market/scanner?condition=rsi%26bad",
      "/api/data/status",
      "/api/data/quality?status=fail&check=freshness.quotes&limit=25",
    ]);
  });
});

describe("incomplete answers", () => {
  test("rows without their key are left out, the rest of the list survives", async () => {
    globalThis.fetch = (async () => jsonResponse({ rows: [{ symbol: "THYAO" }, { symbol: null }, null, { symbol: "" }, { symbol: "ASELS" }] })) as typeof fetch;
    const universe = await api.screenerUniverse();
    assert.deepEqual(universe.rows.map((row) => row.symbol), ["THYAO", "ASELS"]);
    assert.deepEqual(universe.warnings, []);
  });

  test("only the server's own words count as an explanation, not the fallback that names the endpoint", async () => {
    const failure = async (response: Response) => {
      globalThis.fetch = (async () => response) as typeof fetch;
      return api.companies().then(() => assert.fail("must reject"), (error: unknown) => error as ApiError);
    };
    assert.equal((await failure(jsonResponse({ detail: "KAP sayfası yok" }, 404))).explained, true);
    assert.equal((await failure(jsonResponse({ error: "Kaynak yanıt vermedi" }))).explained, true);
    assert.equal((await failure(new Response("<html>Bad gateway</html>", { status: 502 }))).explained, false);
    assert.equal((await failure(new Response("<html></html>", { status: 200 }))).explained, false);
  });

  test("an answer without the list is an error, not an empty market", async () => {
    globalThis.fetch = (async () => jsonResponse({})) as typeof fetch;
    await assert.rejects(api.screenerUniverse(), (error) => isApiError(error) && error.code === "invalid_response");
    await assert.rejects(api.companies(), (error) => isApiError(error) && error.code === "invalid_response");
    assert.deepEqual((await api.snapshot(["THYAO"])).snapshot, {});
  });
});
