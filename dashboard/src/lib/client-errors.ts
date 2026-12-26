/**
 * Browser error reports (server side: src/api/routers_client_errors.py).
 *
 * Sends uncaught errors and the crashes shown by app/error.tsx and global-error.tsx,
 * so a visitor's crash does not go unnoticed: the redacted message, the top stack
 * frame inside our own bundle, the page section and the app version. There is no
 * visitor id and nothing is kept in the browser, so unlike the usage counter
 * (usage-beacon.ts) a report cannot be used to count or follow anyone; that is why
 * Global Privacy Control / Do Not Track do not switch it off. Automated browsers, the
 * demo and development send nothing.
 *
 * One page load reports the same error once and at most MAX_REPORTS errors, and
 * nothing in here may throw: a failing reporter must not cause the next error.
 */
import { IS_DEMO } from "./demo.ts";

export type ClientErrorKind = "error" | "unhandledrejection" | "boundary" | "global";

/** Where window "error" says the error happened, for errors that carry no stack. */
export type ErrorPosition = { filename?: string; lineno?: number; colno?: number };

export const MAX_REPORTS = 10;
const ENDPOINT = "/api/client-errors";
const MAX_MESSAGE_LENGTH = 300;

const NOISE = [
  /ResizeObserver loop/i,
  /^(?:\w+: )?Script error\.?$/i, // another origin's script: the browser hides everything about it
  /^AbortError\b/, // cancelled request
  /^TypeError: (?:Failed to fetch|Load failed|NetworkError when attempting to fetch resource\.?)$/, // connection lost
];

// Keep in step with redact_message in src/api/routers_client_errors.py.
export function redactMessage(raw: string): string {
  return raw
    .trim()
    .split("\n", 1)[0]
    .slice(0, 1000)
    .replace(/[\u0000-\u001f\u007f-\u009f\u200e\u200f\u202a-\u202e\u2066-\u2069]+/g, " ")
    .replace(/[a-z-]{2,24}:\/\/\S+/gi, "<url>")
    .replace(/\?[\w%.~[\]-]+=[^\s"'`)]*/g, "")
    .replace(/[^\s@"'<>()]{1,64}@[^\s@"'<>()]{1,255}/g, "<email>")
    .replace(/"[^"]*"|“[^”]*”|«[^»]*»/g, '"…"')
    .replace(/(^|\W)(['`])(.*?)\2(?!\w)/g, (match, before: string, quote: string, inner: string) =>
      /^[\w$.[\]-]{1,40}$/.test(inner) ? match : `${before}${quote}…${quote}`,
    )
    .replace(/\b(bearer\s+|(?:token|api[_-]?key|secret|password|authorization)\s*[=:]\s*)\S+/gi, "$1<token>")
    .replace(/[A-Za-z0-9_+=-]{20,}/g, (run) => (run.length >= 40 || /\d/.test(run) ? "<token>" : run))
    .replace(/\+?\d(?:[\s().:-]?\d){4,}/g, "<n>")
    .slice(0, MAX_MESSAGE_LENGTH)
    .trim();
}

/** Page section only, as the server stores it: `/hisse/THYAO` → `/hisse/*`. */
export function routePattern(pathname: string): string {
  const segments = pathname.split(/[?#]/, 1)[0].split("/").filter(Boolean);
  if (segments.length === 0) return "/";
  return segments.length > 1 ? `/${segments[0]}/*` : `/${segments[0]}`;
}

/** `/_next/static/….js:line:column`; null when the code is not ours (extension, injected script). */
function ownFrame(url: string, line: number | string, column: number | string, origin: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.origin !== origin) return null;
    // An inline script is named after the page, whose address may hold a search or a filter.
    return `${parsed.pathname.startsWith("/_next/") ? parsed.pathname : "inline"}:${line}:${column}`;
  } catch {
    return null;
  }
}

/** Topmost stack line that names a file: "at fn (url:1:2)" in Chrome, "fn@url:1:2" in Firefox and Safari. */
const STACK_POSITION = /(?:^|[\s(@])([a-z-]+:\/\/[^\s()]*):(\d+):(\d+)\)?$/im;

function topFrame(stack: string, position: ErrorPosition | undefined, origin: string): string | null {
  const match = STACK_POSITION.exec(stack);
  if (match) return ownFrame(match[1], match[2], match[3], origin);
  if (position?.filename) return ownFrame(position.filename, position.lineno ?? 0, position.colno ?? 0, origin);
  return ""; // no position at all, e.g. a rejected string
}

const text = (value: unknown) => (typeof value === "string" ? value : "");

/** What to report about a thrown value, or null for noise and other people's code. */
export function describeError(
  error: unknown,
  origin: string,
  position?: ErrorPosition,
): { message: string; frame: string } | null {
  const record = (typeof error === "object" && error !== null ? error : {}) as Record<string, unknown>;
  const detail = text(error) || text(record.message);
  const name = text(record.name);
  const message = redactMessage(name && detail ? `${name}: ${detail}` : detail || name);
  if (!message || NOISE.some((pattern) => pattern.test(message))) return null;
  // Server errors reach the browser with a generic message; the digest is what tells them
  // apart and finds the full error in the server log.
  const digest = text(record.digest);
  if (/^[\w@-]{1,64}$/.test(digest)) return { message, frame: `digest:${digest}` };
  const frame = topFrame(text(record.stack), position, origin);
  return frame === null ? null : { message, frame };
}

type ReporterEnvironment = {
  origin: string;
  version: string;
  path: () => string;
  send: (body: string) => void;
};

export type ErrorReporter = (kind: ClientErrorKind, error: unknown, position?: ErrorPosition) => void;

/** The reporter of one page load. */
export function createErrorReporter({ origin, version, path, send }: ReporterEnvironment): ErrorReporter {
  const reported = new Set<string>();
  return (kind, error, position) => {
    try {
      if (reported.size >= MAX_REPORTS) return;
      const described = describeError(error, origin, position);
      if (!described) return;
      const key = `${described.message}\n${described.frame}`;
      if (reported.has(key)) return;
      reported.add(key);
      send(JSON.stringify({ kind, ...described, path: routePattern(path()), version }));
    } catch {
      // e.g. a thrown object whose getters throw: nothing to report
    }
  };
}

function send(body: string): void {
  try {
    if (navigator.sendBeacon?.(ENDPOINT, new Blob([body], { type: "application/json" }))) return;
  } catch {
    // fall through to fetch
  }
  void fetch(ENDPOINT, { method: "POST", body, keepalive: true, headers: { "content-type": "application/json" } }).catch(() => {});
}

let reporter: ErrorReporter | null = null;

/** Report an error of this page load. Never throws. */
export function reportClientError(kind: ClientErrorKind, error: unknown, position?: ErrorPosition): void {
  if (IS_DEMO || process.env.NODE_ENV !== "production") return;
  if (typeof window === "undefined" || navigator.webdriver) return;
  reporter ??= createErrorReporter({
    origin: window.location.origin,
    version: process.env.NEXT_PUBLIC_APP_VERSION || "0",
    path: () => window.location.pathname,
    send,
  });
  reporter(kind, error, position);
}

/** Listen for errors nothing caught (called once per page load by instrumentation-client.ts). */
export function installClientErrorReporter(): void {
  if (IS_DEMO || process.env.NODE_ENV !== "production") return;
  window.addEventListener("error", (event) => {
    reportClientError("error", event.error ?? event.message, event);
  });
  window.addEventListener("unhandledrejection", (event) => {
    reportClientError("unhandledrejection", event.reason);
  });
}
