import { useSyncExternalStore } from "react";
import { extractRawMeta, type HeaderBag } from "./data-meta.ts";

/**
 * Last `meta` block (provenance/freshness, see components/shared/DataMeta.tsx) seen per
 * canonical API path+query. The API client records every GET response here (from body
 * `meta` or `X-Data-Meta` / `X-Data-*` response headers), so cards can show live/store/stale
 * provenance without threading `meta` through query parsers.
 */

export interface ParsedApiPath {
  /** Normalized pathname without trailing slash (except "/"). */
  pathname: string;
  /** Canonical sorted query parameter map (key → sorted values). */
  params: ReadonlyMap<string, readonly string[]>;
  /** Canonical storage key: pathname + sorted query string. */
  key: string;
}

interface Entry {
  parsed: ParsedApiPath;
  meta: unknown;
  seq: number;
}

const MAX_ENTRIES = 500;
const entries = new Map<string, Entry>();
const listeners = new Set<() => void>();
let seq = 0;
let version = 0;

/** Parse an API path into normalized pathname + sorted query map + canonical key. */
export function parseApiPath(raw: string): ParsedApiPath {
  const trimmed = raw.trim();
  const normalized = `/${trimmed.replace(/^\/+/, "")}`;
  const url = new URL(normalized, "http://api.local");
  const pathname = url.pathname.length > 1 ? url.pathname.replace(/\/+$/, "") : url.pathname;
  const grouped = new Map<string, string[]>();
  for (const [k, v] of url.searchParams.entries()) {
    const bucket = grouped.get(k);
    if (bucket) bucket.push(v);
    else grouped.set(k, [v]);
  }
  const sortedKeys = Array.from(grouped.keys()).toSorted();
  const params = new Map<string, readonly string[]>();
  const canonicalQuery = new URLSearchParams();
  for (const k of sortedKeys) {
    const values = (grouped.get(k) ?? []).toSorted();
    params.set(k, values);
    for (const v of values) canonicalQuery.append(k, v);
  }
  const qs = canonicalQuery.toString();
  return { pathname, params, key: qs ? `${pathname}?${qs}` : pathname };
}

/**
 * Exact pathname match + query-aware matching:
 * - Pathnames must match exactly (prevents `/market/index/XU10` colliding with
 *   `/market/index/XU100`, or `/market/screener` colliding with `/market/screener/universe`).
 * - When `target` carries no query params, any recorded query under that exact pathname
 *   matches (e.g. `/market/ticker/THYAO/history` matches `?period=3mo&warmup=250`).
 * - When `target` carries query params, every requested key must have the exact same
 *   value(s) in `entry` (prevents `symbols=THY` matching `symbols=THYAO` or `symbols=THY,GARAN`,
 *   and distinguishes `quarterly=true` from `quarterly=false`), AND `entry` must not carry
 *   any extra key the target lacks: an extra param changes what the response describes
 *   (`...&currency=USD` is a different series than the default TRY request), so it is never
 *   a valid stand-in. A query target therefore only matches the same canonical request.
 */
export function matchesApiPath(entry: ParsedApiPath, target: ParsedApiPath): boolean {
  if (entry.pathname !== target.pathname) return false;
  if (target.params.size === 0) return true;
  if (entry.params.size !== target.params.size) return false;
  for (const [key, expectedValues] of target.params) {
    const actualValues = entry.params.get(key);
    if (!actualValues || actualValues.length !== expectedValues.length) return false;
    for (let i = 0; i < expectedValues.length; i += 1) {
      if (actualValues[i] !== expectedValues[i]) return false;
    }
  }
  return true;
}

export function recordApiMeta(path: string, payload: unknown, headers?: HeaderBag | null): void {
  const parsed = parseApiPath(path);
  const meta = extractRawMeta(payload, headers);
  const had = entries.has(parsed.key);
  if (meta) {
    // Refresh Map order so oldest entries are evicted first when capped.
    if (had) entries.delete(parsed.key);
    entries.set(parsed.key, { parsed, meta, seq: ++seq });
    while (entries.size > MAX_ENTRIES) {
      const oldestKey = entries.keys().next().value;
      if (oldestKey === undefined) break;
      entries.delete(oldestKey);
    }
  } else if (had) {
    entries.delete(parsed.key);
  } else {
    return;
  }
  version += 1;
  listeners.forEach((listener) => listener());
}

/** Clear all recorded meta entries (primarily for unit test isolation). */
export function clearApiMeta(): void {
  entries.clear();
  snapshots.clear();
  seq = 0;
  version += 1;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * Newest recorded `{ meta }` matching `target`: exact canonical key first; a query-less
 * target falls back to the newest response on the exact pathname. A target with a query
 * never borrows meta from an entry with extra params (e.g. the default TRY chart
 * `?period=3mo&warmup=250` must not show the `&currency=USD` response's meta).
 */
export function latestFor(target: string): { meta: unknown } | null {
  const parsedTarget = parseApiPath(target);
  const exact = entries.get(parsedTarget.key);
  if (exact) return { meta: exact.meta };
  let best: Entry | null = null;
  for (const entry of entries.values()) {
    if (matchesApiPath(entry.parsed, parsedTarget) && (best === null || entry.seq > best.seq)) {
      best = entry;
    }
  }
  return best ? { meta: best.meta } : null;
}

const snapshots = new Map<string, { version: number; value: { meta: unknown } | null }>();

/** `{ meta }` of the newest response matching `target` (pass it to <DataMeta payload>), or null. */
export function useApiMeta(target: string | null): { meta: unknown } | null {
  return useSyncExternalStore(
    subscribe,
    () => {
      if (target === null) return null;
      const cached = snapshots.get(target);
      if (cached && cached.version === version) return cached.value;
      const next = latestFor(target);
      // Keep the previous object when nothing changed so React does not re-render in a loop.
      const value = cached && cached.value?.meta === next?.meta ? cached.value : next;
      if (!cached && snapshots.size >= MAX_ENTRIES) {
        const oldestKey = snapshots.keys().next().value;
        if (oldestKey !== undefined) snapshots.delete(oldestKey);
      }
      snapshots.set(target, { version, value });
      return value;
    },
    () => null,
  );
}
