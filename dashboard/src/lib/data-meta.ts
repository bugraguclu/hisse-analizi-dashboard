/**
 * Pure parser for the backend's additive `meta` provenance/freshness block
 * and `X-Data-Meta` / `X-Data-*` response headers (see `src/core/meta.py`).
 * Shared between UI components, API client meta tracking, and unit tests.
 */

export type ServedFrom = "live" | "store" | "stale";

export interface DataMetaInfo {
  source: string | null;
  sourceUrl: string | null;
  asOf: string | null;
  fetchedAt: string | null;
  ageSeconds: number | null;
  servedFrom: ServedFrom | null;
  stale: boolean;
  /** The stored copy was sent because the source is slow; the new one is being fetched. */
  refreshing: boolean;
  delaySeconds: number | null;
  notes: string[];
}

export type HeaderBag = Pick<Headers, "get"> | Record<string, string | null | undefined>;

const SERVED_FROM: readonly ServedFrom[] = ["live", "store", "stale"];

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

function finiteNumber(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function readHeader(headers: HeaderBag, name: string): string | null {
  if (typeof headers.get === "function") {
    return headers.get(name);
  }
  const lower = name.toLowerCase();
  const record = headers as Record<string, string | null | undefined>;
  for (const [key, value] of Object.entries(record)) {
    if (key.toLowerCase() === lower) return value ?? null;
  }
  return null;
}

function parseBoolHeader(value: string | null): boolean | null {
  const normalized = text(value)?.toLowerCase();
  if (normalized === "true" || normalized === "1") return true;
  if (normalized === "false" || normalized === "0") return false;
  return null;
}

/** Parses a raw `meta` object (snake_case backend shape) into `DataMetaInfo`. */
function parseMetaObject(raw: unknown): DataMetaInfo | null {
  if (!isPlainRecord(raw)) return null;
  const servedRaw = text(raw.served_from)?.toLowerCase();
  const servedFrom = servedRaw && SERVED_FROM.includes(servedRaw as ServedFrom) ? (servedRaw as ServedFrom) : null;
  const info: DataMetaInfo = {
    source: text(raw.source),
    sourceUrl: text(raw.source_url),
    asOf: text(raw.as_of),
    fetchedAt: text(raw.fetched_at),
    ageSeconds: finiteNumber(raw.age_seconds),
    servedFrom,
    stale: raw.stale === true || servedFrom === "stale",
    refreshing: raw.refreshing === true,
    delaySeconds: finiteNumber(raw.delay_seconds),
    notes: Array.isArray(raw.notes) ? raw.notes.map(text).filter((note): note is string => note !== null) : [],
  };
  return info.source || info.fetchedAt || info.servedFrom || info.asOf ? info : null;
}

/** Reads `payload.meta`; null when the payload carries no usable meta block. */
export function readDataMeta(payload: unknown): DataMetaInfo | null {
  if (!isPlainRecord(payload)) return null;
  return parseMetaObject(payload.meta);
}

/**
 * Extracts a raw backend-shaped `meta` object from `X-Data-Meta` (JSON) and/or
 * individual `X-Data-*` response headers (`src/core/meta.py:apply_meta_headers`).
 */
export function extractRawMetaFromHeaders(headers: HeaderBag | null | undefined): Record<string, unknown> | null {
  if (!headers) return null;

  let fromJson: Record<string, unknown> | null = null;
  const rawJson = text(readHeader(headers, "x-data-meta"));
  if (rawJson) {
    try {
      const parsed: unknown = JSON.parse(rawJson);
      if (isPlainRecord(parsed)) fromJson = parsed;
    } catch {
      // Malformed X-Data-Meta falls back to individual X-Data-* headers.
    }
  }

  const fromFields: Record<string, unknown> = {};
  const source = text(readHeader(headers, "x-data-source"));
  const servedFrom = text(readHeader(headers, "x-data-served-from"))?.toLowerCase() ?? null;
  const stale = parseBoolHeader(readHeader(headers, "x-data-stale"));
  const asOf = text(readHeader(headers, "x-data-as-of"));
  const fetchedAt = text(readHeader(headers, "x-data-fetched-at"));
  const delaySeconds = finiteNumber(readHeader(headers, "x-data-delay-seconds"));

  if (source !== null) fromFields.source = source;
  if (servedFrom !== null && SERVED_FROM.includes(servedFrom as ServedFrom)) fromFields.served_from = servedFrom;
  if (stale !== null) fromFields.stale = stale;
  if (asOf !== null) fromFields.as_of = asOf;
  if (fetchedAt !== null) fromFields.fetched_at = fetchedAt;
  if (delaySeconds !== null) fromFields.delay_seconds = delaySeconds;

  const merged: Record<string, unknown> = { ...fromFields };
  if (fromJson) {
    for (const [key, value] of Object.entries(fromJson)) {
      if (value !== null && value !== undefined) merged[key] = value;
      else if (!(key in merged)) merged[key] = value;
    }
  }
  return parseMetaObject(merged) ? merged : null;
}

/**
 * Extracts raw `meta` from an API response: body `payload.meta` takes precedence
 * when valid; otherwise falls back to `X-Data-Meta` / `X-Data-*` headers (used by
 * list endpoints such as `/prices`, `/financials`, `/financials/ratios`).
 */
export function extractRawMeta(payload: unknown, headers?: HeaderBag | null): Record<string, unknown> | null {
  if (isPlainRecord(payload) && isPlainRecord(payload.meta) && parseMetaObject(payload.meta)) {
    return payload.meta;
  }
  return extractRawMetaFromHeaders(headers);
}

/** Reads `DataMetaInfo` directly from response headers (`X-Data-Meta` / `X-Data-*`). */
export function readDataMetaFromHeaders(headers: HeaderBag | null | undefined): DataMetaInfo | null {
  const raw = extractRawMetaFromHeaders(headers);
  return raw ? parseMetaObject(raw) : null;
}

/** Display names for the source codes the backend uses; unknown values pass through. */
const SOURCE_NAMES: Record<string, string> = {
  tradingview: "TradingView",
  isyatirim: "İş Yatırım",
  kap: "KAP",
  tcmb: "TCMB",
  evds: "TCMB EVDS",
  tuik: "TÜİK",
  bist: "Borsa İstanbul",
  borsaistanbul: "Borsa İstanbul",
  yahoo: "Yahoo Finance",
  yfinance: "Yahoo Finance",
  hedeffiyat: "hedeffiyat.com.tr",
};

/** "kap+isyatirim" → "KAP + İş Yatırım". */
export function sourceName(source: string | null): string | null {
  if (!source) return null;
  return source
    .split("+")
    .map((part) => SOURCE_NAMES[part.trim().toLowerCase()] ?? part.trim())
    .filter(Boolean)
    .join(" + ");
}
