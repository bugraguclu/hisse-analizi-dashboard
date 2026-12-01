import type { NextRequest } from "next/server";
import { clientIpFromForwardedFor, trustedProxyHops } from "../../../lib/client-ip.ts";

/**
 * Same-origin proxy: browser → /api/<path> → FastAPI <API_URL>/<path>.
 *
 * - Only an allowlist of request headers is forwarded (no cookies, no
 *   Authorization / X-Admin-Key, no hop-by-hop or Next-internal headers).
 * - X-Forwarded-For is rebuilt as a single entry — the client address picked
 *   with TRUSTED_PROXY_HOPS (see lib/client-ip.ts) — so the backend limiter
 *   only has to trust this server.
 * - Responses are buffered under an upstream timeout (30 s > backend 20 s
 *   live fundamentals budget, < client 35 s timeout) and failures become
 *   JSON 502/504 errors with a Turkish `detail`. Provenance/idempotency/ops
 *   headers (`X-Data-*`, `X-Idempotent-*`, `X-Request-ID`, `X-Total-Count`,
 *   `Retry-After`) pass through intact. `text/event-stream` responses
 *   (POST /assistant/ask) are streamed through unbuffered instead.
 */

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

type RouteContext = {
  params: Promise<{ path: string[] }>;
};

/** Mount point of this route (app/api/[...path]). */
const PROXY_PREFIX = "/api";
/**
 * Aligned between backend `fundamentals_live_timeout_seconds` (20 s) and
 * dashboard client `REQUEST_TIMEOUT_MS` (35 s) so stale fallback triggers
 * before a proxy 504, and proxy 504 arrives before client timeout.
 */
const UPSTREAM_TIMEOUT_MS = 30_000;
const MAX_BODY_BYTES = 1_000_000;

const FORWARDED_REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "content-type",
  "idempotency-key",
  "if-modified-since",
  "if-none-match",
  "user-agent",
  // Anonymous device identity for /me/* (alerts, push subscriptions, notes).
  "x-device-key",
];

/**
 * Same rule as the backend's `RequestContextMiddleware` (`src/api/middleware.py`). An id
 * outside it is neither forwarded nor echoed in the proxy's own error responses; the
 * backend then generates a fresh one.
 */
const REQUEST_ID_RE = /^[A-Za-z0-9._:-]{1,128}$/;

function validRequestId(raw: string | null): string | null {
  const value = raw?.trim();
  return value && REQUEST_ID_RE.test(value) ? value : null;
}

const DROPPED_RESPONSE_HEADERS = [
  "connection",
  "content-encoding", // fetch() already decompressed the body
  "content-length",
  "date",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "server",
  "set-cookie",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
  "x-powered-by",
];

/** Headers explicitly protected from hop-by-hop stripping via `Connection`. */
const PRESERVED_RESPONSE_HEADERS = new Set([
  "cache-control",
  "content-type",
  "etag",
  "last-modified",
  "location",
  "retry-after",
  "vary",
  "x-data-as-of",
  "x-data-delay-seconds",
  "x-data-meta",
  "x-data-served-from",
  "x-data-source",
  "x-data-stale",
  "x-idempotent-replay",
  "x-idempotent-replayed",
  "x-request-id",
  "x-total-count",
]);

/**
 * Admin-only or personal-data endpoints — and the API docs, which list the admin
 * surface — are not reachable through the public proxy.
 */
const BLOCKED_PATHS: readonly RegExp[] = [
  /^admin(\/|$)/i,
  /^notifications(\/|$)/i,
  /^outbox(\/|$)/i,
  /^(docs|redoc)(\/|$)/i,
  /^openapi\.json$/i,
];

function resolveUpstreamTimeoutMs(): number {
  const configured = Number(process.env.API_PROXY_TIMEOUT_MS);
  return Number.isFinite(configured) && configured > 0 ? configured : UPSTREAM_TIMEOUT_MS;
}

function jsonError(status: number, detail: string, code: string, requestId?: string | null): Response {
  const headers: Record<string, string> = { "cache-control": "no-store" };
  if (requestId) headers["x-request-id"] = requestId;
  return Response.json({ detail, code }, { status, headers });
}

function getApiBaseUrl(): URL {
  const configured = process.env.API_URL?.trim() || process.env.NEXT_PUBLIC_API_URL?.trim() || "http://localhost:8000";
  const url = new URL(configured);
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("API_URL must use the http or https protocol.");
  }
  return url;
}

/**
 * Read the request body, giving up as soon as it exceeds `limit` bytes: a
 * chunked upload has no Content-Length, and request.arrayBuffer() would buffer
 * all of it before the size could be checked. Null when over the limit.
 */
async function readBodyWithin(request: NextRequest, limit: number): Promise<Uint8Array<ArrayBuffer> | null> {
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel().catch(() => {});
      return null;
    }
    chunks.push(value);
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

/** Map a backend redirect (absolute backend URL) back onto the proxy path. */
function rewriteLocation(location: string, apiBase: URL): string {
  try {
    const target = new URL(location, apiBase);
    const basePath = apiBase.pathname.replace(/\/$/, "");
    const underBase = basePath === "" || target.pathname === basePath || target.pathname.startsWith(`${basePath}/`);
    if (target.origin !== apiBase.origin || !underBase) return location;
    return `${PROXY_PREFIX}${target.pathname.slice(basePath.length) || "/"}${target.search}`;
  } catch {
    return location;
  }
}

function isPreservedResponseHeader(name: string): boolean {
  return name.startsWith("x-data-") || name.startsWith("x-idempotent-") || PRESERVED_RESPONSE_HEADERS.has(name);
}

function sanitizeResponseHeaders(upstreamHeaders: Headers, apiBase: URL): Headers {
  const responseHeaders = new Headers(upstreamHeaders);
  const connectionTokens = (upstreamHeaders.get("connection") ?? "")
    .split(",")
    .map((token) => token.trim().toLowerCase())
    .filter(Boolean);
  for (const name of DROPPED_RESPONSE_HEADERS) responseHeaders.delete(name);
  for (const token of connectionTokens) {
    if (!isPreservedResponseHeader(token)) responseHeaders.delete(token);
  }
  const location = upstreamHeaders.get("location");
  if (location) responseHeaders.set("location", rewriteLocation(location, apiBase));
  return responseHeaders;
}

async function proxyRequest(request: NextRequest, context: RouteContext): Promise<Response> {
  const requestId = validRequestId(request.headers.get("x-request-id"));
  const { path = [] } = await context.params;
  if (
    path.length === 0 ||
    path.some((segment) => segment === "" || segment === "." || segment === ".." || segment.includes("/") || segment.includes("\\"))
  ) {
    return jsonError(404, "İstenen kaynak bulunamadı.", "not_found", requestId);
  }
  const relativePath = path.join("/");
  if (BLOCKED_PATHS.some((pattern) => pattern.test(relativePath))) {
    return jsonError(404, "İstenen kaynak bulunamadı.", "not_found", requestId);
  }

  let apiBase: URL;
  try {
    apiBase = getApiBaseUrl();
  } catch (error) {
    console.error("API proxy misconfigured:", error instanceof Error ? error.message : error);
    return jsonError(502, "Backend servisine şu anda ulaşılamıyor.", "proxy_misconfigured", requestId);
  }
  const requestUrl = request.nextUrl ?? new URL(request.url);
  const upstreamUrl = new URL(apiBase);
  upstreamUrl.pathname = `${apiBase.pathname.replace(/\/$/, "")}/${path.map(encodeURIComponent).join("/")}`;
  upstreamUrl.search = requestUrl.search;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  // Trace correlation ID echoed by backend RequestContextMiddleware (only when valid).
  if (requestId) headers.set("x-request-id", requestId);
  const ip = clientIpFromForwardedFor(request.headers.get("x-forwarded-for"), trustedProxyHops());
  if (ip) headers.set("x-forwarded-for", ip);
  const proto = request.headers.get("x-forwarded-proto") === "https" ? "https" : requestUrl.protocol.replace(":", "");
  headers.set("x-forwarded-proto", proto === "https" ? "https" : "http");

  let body: Uint8Array<ArrayBuffer> | undefined;
  if (request.method !== "GET" && request.method !== "HEAD") {
    const declaredTooLarge = Number(request.headers.get("content-length") ?? 0) > MAX_BODY_BYTES;
    const read = declaredTooLarge ? null : await readBodyWithin(request, MAX_BODY_BYTES);
    if (!read) return jsonError(413, "İstek gövdesi çok büyük.", "payload_too_large", requestId);
    body = read;
  }

  if (request.signal.aborted) return new Response(null, { status: 499 });

  // One controller cancels the upstream call on timeout *and* on client disconnect.
  const controller = new AbortController();
  const abortFromClient = () => controller.abort();
  request.signal.addEventListener("abort", abortFromClient, { once: true });
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, resolveUpstreamTimeoutMs());
  const cleanup = () => {
    clearTimeout(timer);
    request.signal.removeEventListener("abort", abortFromClient);
  };

  const failure = (error: unknown): Response => {
    cleanup();
    if (timedOut) {
      return jsonError(504, "Backend servisi zamanında yanıt vermedi. Lütfen tekrar deneyin.", "upstream_timeout", requestId);
    }
    if (request.signal.aborted) return new Response(null, { status: 499 });
    console.error(`API proxy: ${request.method} /${relativePath} failed:`, error instanceof Error ? error.message : error);
    return jsonError(502, "Backend servisine şu anda ulaşılamıyor.", "upstream_unavailable", requestId);
  };

  let upstream: Response;
  try {
    upstream = await fetch(upstreamUrl, {
      method: request.method,
      headers,
      body,
      redirect: "manual",
      cache: "no-store",
      signal: controller.signal,
    });
  } catch (error) {
    return failure(error);
  }

  const responseHeaders = sanitizeResponseHeaders(upstream.headers, apiBase);

  // Server-Sent Events (the assistant's answer) are passed through as they arrive: the
  // upstream timeout covers the wait for the response headers only — the backend bounds
  // the stream itself — and a client disconnect still cancels the upstream request.
  if (upstream.body && (upstream.headers.get("content-type") ?? "").toLowerCase().startsWith("text/event-stream")) {
    clearTimeout(timer);
    responseHeaders.set("cache-control", "no-cache, no-transform");
    responseHeaders.set("x-accel-buffering", "no");
    return new Response(upstream.body, { status: upstream.status, statusText: upstream.statusText, headers: responseHeaders });
  }

  const hasNoBody = request.method === "HEAD" || [101, 204, 205, 304].includes(upstream.status);
  let payload: ArrayBuffer | null = null;
  try {
    if (hasNoBody) {
      await upstream.body?.cancel().catch(() => {});
    } else {
      payload = await upstream.arrayBuffer();
    }
  } catch (error) {
    return failure(error);
  }
  cleanup();
  return new Response(payload, { status: upstream.status, statusText: upstream.statusText, headers: responseHeaders });
}

export const GET = proxyRequest;
export const HEAD = proxyRequest;
export const POST = proxyRequest;
export const PUT = proxyRequest;
export const PATCH = proxyRequest;
export const DELETE = proxyRequest;
