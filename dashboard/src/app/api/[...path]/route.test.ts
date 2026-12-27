import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { afterEach, describe, test } from "node:test";
import { fileURLToPath } from "node:url";
import type { NextRequest } from "next/server";
import { REQUEST_TIMEOUT_MS } from "../../../lib/api.ts";
import { DELETE, GET, HEAD, POST } from "./route.ts";

const originalFetch = globalThis.fetch;
const originalApiUrl = process.env.API_URL;
const originalProxyTimeout = process.env.API_PROXY_TIMEOUT_MS;
const originalTrustedHops = process.env.TRUSTED_PROXY_HOPS;

afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalApiUrl === undefined) delete process.env.API_URL;
  else process.env.API_URL = originalApiUrl;
  if (originalProxyTimeout === undefined) delete process.env.API_PROXY_TIMEOUT_MS;
  else process.env.API_PROXY_TIMEOUT_MS = originalProxyTimeout;
  if (originalTrustedHops === undefined) delete process.env.TRUSTED_PROXY_HOPS;
  else process.env.TRUSTED_PROXY_HOPS = originalTrustedHops;
});

function makeRequest(
  urlPath: string,
  {
    method = "GET",
    headers = {},
    body,
    signal,
  }: { method?: string; headers?: Record<string, string>; body?: BodyInit | null; signal?: AbortSignal } = {},
): NextRequest {
  const fullUrl = new URL(urlPath, "https://dashboard.example.com");
  const req = new Request(fullUrl, { method, headers, body, signal });
  return Object.assign(req, { nextUrl: fullUrl }) as unknown as NextRequest;
}

function makeContext(segments: string[]) {
  return { params: Promise.resolve({ path: segments }) };
}

describe("API proxy route (app/api/[...path]/route.ts)", () => {
  test("maintains timeout ordering invariant: 30s <= UPSTREAM_TIMEOUT_MS < REQUEST_TIMEOUT_MS", () => {
    const routePath = path.join(path.dirname(fileURLToPath(import.meta.url)), "route.ts");
    const source = fs.readFileSync(routePath, "utf8");
    const match = source.match(/const\s+UPSTREAM_TIMEOUT_MS\s*=\s*([0-9_]+)\s*;/);
    assert.ok(match, "UPSTREAM_TIMEOUT_MS constant must be defined");
    const proxyTimeoutMs = Number(match[1].replace(/_/g, ""));
    assert.ok(proxyTimeoutMs >= 30_000, `expected UPSTREAM_TIMEOUT_MS >= 30000, got ${proxyTimeoutMs}`);
    assert.ok(proxyTimeoutMs < REQUEST_TIMEOUT_MS, `expected proxy timeout (${proxyTimeoutMs}) < client timeout (${REQUEST_TIMEOUT_MS})`);
  });

  test("forwards X-Data-*, X-Idempotent-*, X-Request-ID, X-Total-Count and Retry-After while dropping sensitive headers", async () => {
    process.env.API_URL = "http://backend.internal:8000";
    let capturedUrl = "";
    let capturedHeaders: Headers | null = null;

    globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
      capturedUrl = String(input);
      capturedHeaders = new Headers(init?.headers);
      return new Response(JSON.stringify([{ id: "1" }]), {
        status: 200,
        headers: {
          "content-type": "application/json",
          "x-data-meta": JSON.stringify({ source: "kap+isyatirim", served_from: "store", stale: false }),
          "x-data-source": "kap+isyatirim",
          "x-data-served-from": "store",
          "x-data-stale": "false",
          "x-data-as-of": "2026/06",
          "x-data-delay-seconds": "900",
          "x-idempotent-replayed": "true",
          "x-idempotent-replay": "true",
          "x-request-id": "req-123",
          "x-total-count": "77",
          "retry-after": "15",
          // Attempted hop-by-hop + sensitive headers
          connection: "keep-alive, x-custom-hop, x-data-meta, x-data-source, x-idempotent-replayed",
          "x-custom-hop": "drop-me",
          "set-cookie": "session=secret",
          server: "uvicorn",
          "x-powered-by": "FastAPI",
          "content-encoding": "gzip",
        },
      });
    }) as typeof fetch;

    const res = await GET(
      makeRequest("/api/financials/ratios?ticker=THYAO", {
        headers: {
          accept: "application/json",
          "idempotency-key": "idem-1",
          "x-device-key": "dev-abc",
          "x-request-id": "req-123",
          authorization: "Bearer should-strip",
          cookie: "secret=1",
          "x-admin-key": "admin-secret",
          "x-forwarded-for": "198.51.100.24",
        },
      }),
      makeContext(["financials", "ratios"]),
    );

    assert.equal(capturedUrl, "http://backend.internal:8000/financials/ratios?ticker=THYAO");
    assert.equal(capturedHeaders!.get("idempotency-key"), "idem-1");
    assert.equal(capturedHeaders!.get("x-device-key"), "dev-abc");
    assert.equal(capturedHeaders!.get("x-request-id"), "req-123");
    assert.equal(capturedHeaders!.get("x-forwarded-for"), "198.51.100.24");
    assert.equal(capturedHeaders!.get("authorization"), null);
    assert.equal(capturedHeaders!.get("cookie"), null);
    assert.equal(capturedHeaders!.get("x-admin-key"), null);

    assert.equal(res.status, 200);
    assert.ok(res.headers.get("x-data-meta")?.includes("kap+isyatirim"));
    assert.equal(res.headers.get("x-data-source"), "kap+isyatirim");
    assert.equal(res.headers.get("x-data-served-from"), "store");
    assert.equal(res.headers.get("x-data-stale"), "false");
    assert.equal(res.headers.get("x-data-as-of"), "2026/06");
    assert.equal(res.headers.get("x-data-delay-seconds"), "900");
    assert.equal(res.headers.get("x-idempotent-replayed"), "true");
    assert.equal(res.headers.get("x-idempotent-replay"), "true");
    assert.equal(res.headers.get("x-request-id"), "req-123");
    assert.equal(res.headers.get("x-total-count"), "77");
    assert.equal(res.headers.get("retry-after"), "15");

    // Dropped headers
    assert.equal(res.headers.get("set-cookie"), null);
    assert.equal(res.headers.get("server"), null);
    assert.equal(res.headers.get("x-powered-by"), null);
    assert.equal(res.headers.get("content-encoding"), null);
    assert.equal(res.headers.get("x-custom-hop"), null);
  });

  test("only forwards/echoes X-Request-ID values matching the backend rule", async () => {
    process.env.API_URL = "http://backend.internal:8000";
    const forwarded: Array<string | null> = [];
    globalThis.fetch = (async (_input: string | URL | Request, init?: RequestInit) => {
      forwarded.push(new Headers(init?.headers).get("x-request-id"));
      return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
    }) as typeof fetch;

    // Valid id: forwarded upstream and echoed on the proxy's own 404.
    await GET(makeRequest("/api/health", { headers: { "x-request-id": "trace.01:a-b_c" } }), makeContext(["health"]));
    assert.equal(forwarded.at(-1), "trace.01:a-b_c");
    const ok404 = await GET(makeRequest("/api/admin/x", { headers: { "x-request-id": "trace-1" } }), makeContext(["admin", "x"]));
    assert.equal(ok404.status, 404);
    assert.equal(ok404.headers.get("x-request-id"), "trace-1");

    // Invalid ids (bad characters, too long): neither forwarded nor echoed.
    for (const bad of ["evil id", "<script>", "a/b", "x".repeat(129)]) {
      await GET(makeRequest("/api/health", { headers: { "x-request-id": bad } }), makeContext(["health"]));
      assert.equal(forwarded.at(-1), null, `should not forward ${JSON.stringify(bad)}`);
      const res = await GET(makeRequest("/api/admin/x", { headers: { "x-request-id": bad } }), makeContext(["admin", "x"]));
      assert.equal(res.status, 404);
      assert.equal(res.headers.get("x-request-id"), null, `should not echo ${JSON.stringify(bad)}`);
    }
  });

  test("blocks admin/sensitive/doc/traversal paths (case-insensitively) and allows /data/status & /data/quality", async () => {
    let fetchCount = 0;
    globalThis.fetch = (async () => {
      fetchCount += 1;
      return Response.json({ ok: true });
    }) as typeof fetch;

    const blocked: string[][] = [
      [],
      ["admin", "data", "refresh"],
      ["ADMIN", "stats"],
      ["notifications"],
      ["outbox", "1"],
      ["docs"],
      ["redoc"],
      ["openapi.json"],
      ["companies", ".."],
      ["companies", "a/b"],
    ];
    for (const segs of blocked) {
      const res = await GET(makeRequest(`/api/${segs.join("/")}`), makeContext(segs));
      assert.equal(res.status, 404, `expected 404 for /${segs.join("/")}`);
    }
    assert.equal(fetchCount, 0);

    const statusRes = await GET(makeRequest("/api/data/status"), makeContext(["data", "status"]));
    const qualityRes = await GET(makeRequest("/api/data/quality?status=warn"), makeContext(["data", "quality"]));
    assert.equal(statusRes.status, 200);
    assert.equal(qualityRes.status, 200);
    assert.equal(fetchCount, 2);
  });

  test("returns 504 on upstream timeout, 502 on network error, 499 on client abort, and 413 on oversized body", async () => {
    process.env.API_PROXY_TIMEOUT_MS = "25";

    globalThis.fetch = ((_input: string | URL | Request, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        const onAbort = () => reject(new DOMException("Aborted", "AbortError"));
        if (init?.signal?.aborted) onAbort();
        else init?.signal?.addEventListener("abort", onAbort, { once: true });
      })) as typeof fetch;

    const timeoutRes = await GET(
      makeRequest("/api/fundamentals/THYAO/live-ratios", { headers: { "x-request-id": "req-timeout" } }),
      makeContext(["fundamentals", "THYAO", "live-ratios"]),
    );
    assert.equal(timeoutRes.status, 504);
    assert.equal(timeoutRes.headers.get("x-request-id"), "req-timeout");
    const timeoutBody = (await timeoutRes.json()) as { code: string };
    assert.equal(timeoutBody.code, "upstream_timeout");

    // Pre-aborted client signal -> immediate 499
    process.env.API_PROXY_TIMEOUT_MS = "5000";
    const clientAbort = new AbortController();
    clientAbort.abort();
    const abortRes = await GET(
      makeRequest("/api/health", { signal: clientAbort.signal }),
      makeContext(["health"]),
    );
    assert.equal(abortRes.status, 499);

    // Mid-flight client abort -> 499
    const midAbort = new AbortController();
    const midPromise = GET(makeRequest("/api/health", { signal: midAbort.signal }), makeContext(["health"]));
    midAbort.abort();
    const midRes = await midPromise;
    assert.equal(midRes.status, 499);

    // Network failure -> 502
    globalThis.fetch = (async () => {
      throw new TypeError("fetch failed");
    }) as typeof fetch;
    const errRes = await GET(makeRequest("/api/health"), makeContext(["health"]));
    assert.equal(errRes.status, 502);
    assert.equal(((await errRes.json()) as { code: string }).code, "upstream_unavailable");

    // Oversized body -> 413 (declared header & actual streamed body)
    const bigRes = await POST(
      makeRequest("/api/market/screener", {
        method: "POST",
        body: new Uint8Array(1_000_005),
        headers: { "content-type": "application/octet-stream" },
      }),
      makeContext(["market", "screener"]),
    );
    assert.equal(bigRes.status, 413);
    assert.equal(((await bigRes.json()) as { code: string }).code, "payload_too_large");
  });

  test("rewrites same-origin redirects, avoids basePath prefix collisions, passes SSE case-insensitively, and handles HEAD/204 responses", async () => {
    process.env.API_URL = "http://backend.internal:8000/v1";
    let scenario: "redirect" | "siblingRedirect" | "sse" | "noContent" = "redirect";
    globalThis.fetch = (async () => {
      if (scenario === "redirect") {
        return new Response(null, {
          status: 307,
          headers: { location: "http://backend.internal:8000/v1/companies/THYAO?x=1" },
        });
      }
      if (scenario === "siblingRedirect") {
        return new Response(null, {
          status: 307,
          headers: { location: "http://backend.internal:8000/v1-other/companies/THYAO" },
        });
      }
      if (scenario === "sse") {
        const stream = new ReadableStream({
          start(controller) {
            controller.enqueue(new TextEncoder().encode("data: hello\n\n"));
            controller.close();
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { "content-type": "Text/Event-Stream; charset=utf-8", "x-request-id": "sse-1" },
        });
      }
      return new Response(null, { status: 204, headers: { "x-request-id": "del-1" } });
    }) as typeof fetch;

    const redirectRes = await GET(makeRequest("/api/companies/thyao"), makeContext(["companies", "thyao"]));
    assert.equal(redirectRes.status, 307);
    assert.equal(redirectRes.headers.get("location"), "/api/companies/THYAO?x=1");

    scenario = "siblingRedirect";
    const siblingRes = await GET(makeRequest("/api/companies/thyao"), makeContext(["companies", "thyao"]));
    assert.equal(siblingRes.status, 307);
    assert.equal(siblingRes.headers.get("location"), "http://backend.internal:8000/v1-other/companies/THYAO");

    scenario = "sse";
    const sseRes = await POST(
      makeRequest("/api/assistant/ask", { method: "POST", body: JSON.stringify({ question: "test" }) }),
      makeContext(["assistant", "ask"]),
    );
    assert.equal(sseRes.status, 200);
    assert.equal(sseRes.headers.get("cache-control"), "no-cache, no-transform");
    assert.equal(sseRes.headers.get("x-accel-buffering"), "no");
    assert.equal(sseRes.headers.get("x-request-id"), "sse-1");
    assert.equal(await sseRes.text(), "data: hello\n\n");

    scenario = "noContent";
    const delRes = await DELETE(makeRequest("/api/me/notes/THYAO", { method: "DELETE" }), makeContext(["me", "notes", "THYAO"]));
    assert.equal(delRes.status, 204);
    assert.equal(delRes.headers.get("x-request-id"), "del-1");

    const headRes = await HEAD(makeRequest("/api/health", { method: "HEAD" }), makeContext(["health"]));
    assert.equal(headRes.status, 204);
  });
});
