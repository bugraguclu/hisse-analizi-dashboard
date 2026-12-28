import type {
  Company,
  EventOut,
  EventDetailOut,
  PriceOut,
  PriceLatestOut,
  FinancialStatementOut,
  FinancialRatioOut,
  TechnicalSignals,
  MovingAveragesOut,
  PivotsOut,
  CompanyInfo,
  StatsOut,
  HealthResponse,
  SourceOut,
  IndicesOut,
  IndexHistoryOut,
  ChartHistoryOut,
  ChartPeriod,
  SnapshotOut,
  ScreenerOut,
  ScreenerUniverseOut,
  SymbolSearchOut,
  AllCompaniesOut,
  PollingStateOut,
  EventFacetsOut,
  EventContentOut,
  CompanySectorOut,
  CompanyPeersOut,
  DataStatusOut,
  QualityCheckOut,
  QualityCheckStatus,
} from "@/types";
import { recordApiMeta } from "./api-meta.ts";
import { DEMO_BASE_PATH } from "./demo.ts";
import type { MarketSessionOut } from "./market-calendar.ts";
import { WAIT } from "./timing.ts";

/**
 * Single source of truth for browser requests.
 *
 * Same-origin `/api` is the safe production default: the browser never needs
 * to know a Docker-internal hostname and Next.js can proxy to the backend.
 * A public URL remains supported for deployments that intentionally expose
 * the API on a separate origin.
 */
const configuredApiBase = process.env.NEXT_PUBLIC_API_URL?.trim();
export const API_BASE = (configuredApiBase || "/api").replace(/\/$/, "");

/**
 * The one place requests leave the browser. The static demo (lib/demo.ts)
 * answers them from its recorded responses instead. The flag is read inline
 * (not via IS_DEMO) so the bundler sees a build-time constant and drops the
 * demo branch, and its chunk, from the normal build.
 */
async function apiFetch(path: string, init: RequestInit): Promise<Response> {
  if (process.env.NEXT_PUBLIC_DEMO === "1") {
    const { demoFetch } = await import("./demo-fetch.ts");
    return demoFetch(DEMO_BASE_PATH, path, init);
  }
  return fetch(`${API_BASE}${path}`, init);
}

/**
 * Machine-readable failure reason: the backend's `code` field when it sends
 * one, otherwise a client-side reason for requests that never produced a
 * usable response.
 */
export type ApiErrorCode = "timeout" | "network" | "invalid_response" | "upstream_error" | (string & {});

/**
 * Every failed request rejects with an ApiError:
 * - `status`: HTTP status, or null when no response arrived (network/timeout)
 * - `detail`: human-readable reason (FastAPI `detail`; Turkish fallback)
 * - `code`:   optional machine-readable reason (see ApiErrorCode)
 */
export class ApiError extends Error {
  status: number | null;
  path: string;
  detail: string;
  code?: ApiErrorCode;
  /** True when `detail` is the backend's own explanation rather than our technical fallback. */
  explained = false;

  constructor(message: string, path: string, status: number | null = null, code?: ApiErrorCode) {
    super(message);
    this.name = "ApiError";
    this.path = path;
    this.status = status;
    this.detail = message;
    this.code = code;
  }

  /** 4xx — the request itself is invalid/forbidden/missing; retrying won't help. */
  get isClientError(): boolean {
    return this.status !== null && this.status >= 400 && this.status < 500;
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/**
 * The reason to show a visitor: only what the backend explained. Our own fallbacks name
 * the endpoint and are Turkish in every language; for those the caller shows its
 * translated text (undefined here).
 */
export function serverDetail(error: unknown): string | undefined {
  return isApiError(error) && error.explained ? error.detail : undefined;
}

/**
 * Endpoint-appropriate caching:
 * - "no-store": real-time data that must always be fresh (events, prices, outbox)
 * - "default": let browser/CDN cache with revalidation (companies, macro, fundamentals)
 * React Query handles client-side staleness via staleTime.
 *
 * Errors are THROWN (not swallowed) so React Query can retry and surface
 * error states instead of rendering misleading "no data" screens.
 */
type CacheStrategy = "no-store" | "default";

/** Slightly above the proxy's 30 s upstream budget, so its JSON 504 arrives first. */
export const REQUEST_TIMEOUT_MS = WAIT.requestTimeout;

interface RequestOptions<T = unknown, R = T> {
  cache?: CacheStrategy;
  /** Cancellation (React Query passes `signal` to queryFn for superseded requests). */
  signal?: AbortSignal;
  method?: "GET" | "POST";
  body?: unknown;
  timeoutMs?: number;
  /** Optional mapper that can also inspect response headers (e.g. X-Total-Count). */
  mapResponse?: (payload: T, res: Response) => R;
}

function describeDetail(detail: unknown): string | null {
  if (typeof detail === "string") return detail.trim() || null;
  // FastAPI validation errors: [{ loc: [...], msg: "...", type: "..." }, ...]
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : ""))
      .filter(Boolean);
    return messages.length > 0 ? messages.join("; ") : null;
  }
  return null;
}

async function toApiError(res: Response, path: string): Promise<ApiError> {
  let detail: string | null = null;
  let code: string | undefined;
  try {
    const payload = (await res.json()) as { detail?: unknown; message?: unknown; code?: unknown };
    detail = describeDetail(payload.detail) ?? describeDetail(payload.message);
    if (typeof payload.code === "string" && payload.code) code = payload.code;
  } catch {
    // Non-JSON error responses fall back to a stable, user-safe message.
  }
  const error = new ApiError(detail ?? `API ${res.status}: ${path}`, path, res.status, code);
  error.explained = detail !== null;
  return error;
}

async function request<T, R = T>(
  path: string,
  { cache = "default", signal, method = "GET", body, timeoutMs = REQUEST_TIMEOUT_MS, mapResponse }: RequestOptions<T, R> = {},
): Promise<R> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const forwardAbort = () => controller.abort();
  if (signal?.aborted) controller.abort();
  else signal?.addEventListener("abort", forwardAbort, { once: true });

  // Rethrow caller cancellations untouched so React Query treats them as such.
  const failure = (err: unknown, fallback: ApiError): unknown => {
    if (timedOut) return new ApiError(`İstek zaman aşımına uğradı: ${path}`, path, null, "timeout");
    if (signal?.aborted) return err;
    return fallback;
  };

  try {
    let res: Response;
    try {
      res = await apiFetch(path, {
        method,
        cache: method === "GET" ? cache : "no-store",
        signal: controller.signal,
        headers: body === undefined ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (err) {
      throw failure(err, new ApiError(`API'ye ulaşılamıyor: ${path}`, path, null, "network"));
    }
    if (!res.ok) throw await toApiError(res, path);

    let payload: T;
    try {
      payload = (await res.json()) as T;
    } catch (err) {
      throw failure(err, new ApiError(`Geçersiz API yanıtı: ${path}`, path, res.status, "invalid_response"));
    }
    if (payload && typeof payload === "object" && "error" in payload) {
      const upstreamError = (payload as { error?: unknown }).error;
      if (typeof upstreamError === "string" && upstreamError.trim()) {
        const error = new ApiError(upstreamError, path, 502, "upstream_error");
        error.explained = true;
        throw error;
      }
    }
    if (method === "GET") recordApiMeta(path, payload, res.headers);
    return mapResponse ? mapResponse(payload, res) : (payload as unknown as R);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", forwardAbort);
  }
}

function get<T>(path: string, cache: CacheStrategy = "default", signal?: AbortSignal): Promise<T> {
  return request<T>(path, { cache, signal });
}

function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { method: "POST", body, signal });
}

/** Encode a path parameter (ticker, symbol, id) for safe interpolation. */
export const seg = (value: string) => encodeURIComponent(value.trim());

/** Canonical API path for chart history requests (shared with ApiDataMeta lookups). */
export function chartHistoryPath(
  kind: "ticker" | "index",
  symbol: string,
  period: ChartPeriod,
  warmup: number,
  currency: "TRY" | "USD" = "TRY",
): string {
  const query = `period=${encodeURIComponent(period)}&warmup=${warmup}${currency === "USD" ? "&currency=USD" : ""}`;
  return kind === "index" ? `/market/index/${seg(symbol)}?${query}` : `/market/ticker/${seg(symbol)}/history?${query}`;
}

/**
 * The rows a page builds its lists from. One row without its key (a symbol, a date) would take the
 * whole page down where it is sorted or looked up, so such rows are left out; an answer without the
 * list at all is an error, and the page says so instead of showing an empty market.
 */
function keyedRows<T>(value: unknown, key: keyof T & string, path: string): T[] {
  if (!Array.isArray(value)) throw new ApiError(`Geçersiz API yanıtı: ${path}`, path, 200, "invalid_response");
  return value.filter((row): row is T => typeof row?.[key] === "string" && row[key] !== "");
}

export const api = {
  // Core
  health: () => get<HealthResponse>("/health"),
  stats: () => get<StatsOut>("/stats", "no-store"),
  companies: () =>
    request<Company[]>("/companies", { mapResponse: (payload) => keyedRows<Company>(payload, "ticker", "/companies") }),
  company: (ticker: string) => get<Company>(`/companies/${seg(ticker)}`),
  sources: () => get<SourceOut[]>("/sources"),

  // Events (real-time, no cache)
  events: (params?: {
    source_code?: string;
    ticker?: string;
    since?: string;
    until?: string;
    limit?: number;
    offset?: number;
  }) => {
    const q = new URLSearchParams();
    if (params?.source_code) q.set("source_code", params.source_code);
    if (params?.ticker) q.set("ticker", params.ticker);
    if (params?.since) q.set("since", params.since);
    if (params?.until) q.set("until", params.until);
    if (params?.limit) q.set("limit", String(params.limit));
    if (params?.offset) q.set("offset", String(params.offset));
    const qs = q.toString();
    return get<EventOut[]>(`/events${qs ? `?${qs}` : ""}`, "no-store");
  },
  latestEvents: () => get<EventOut[]>("/events/latest", "no-store"),
  eventDetail: (eventId: string, signal?: AbortSignal) => get<EventDetailOut>(`/events/${seg(eventId)}`, "no-store", signal),
  /**
   * GET /events with real pagination: reads the `X-Total-Count` header
   * (not carried by the plain `events()` above, which returns just the
   * array) so the UI can page over the server-side filtered count instead
   * of a client-side slice. Supports the full B3 filter set, including the
   * comma-separated `category`/`severity` lists and the free-text `search`.
   */
  eventsPage: (
    params?: {
      source_code?: string;
      event_type?: string;
      ticker?: string;
      category?: string;
      severity?: string;
      since?: string;
      until?: string;
      search?: string;
      /** newest (default) | oldest | severity | ticker — see EventSort. */
      sort?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ): Promise<{ items: EventOut[]; total: number }> => {
    const q = new URLSearchParams();
    for (const [key, value] of Object.entries(params ?? {})) {
      if (value !== undefined && value !== null && value !== "") q.set(key, String(value));
    }
    const qs = q.toString();
    const path = `/events${qs ? `?${qs}` : ""}`;
    return request<EventOut[], { items: EventOut[]; total: number }>(path, {
      cache: "no-store",
      signal,
      mapResponse: (payload, res) => {
        const items = Array.isArray(payload) ? payload : [];
        const rawTotal = res.headers.get("X-Total-Count");
        const parsedTotal = rawTotal !== null && rawTotal.trim() !== "" ? Number(rawTotal) : Number.NaN;
        return {
          items,
          total: Number.isFinite(parsedTotal) && parsedTotal >= 0 ? parsedTotal : items.length,
        };
      },
    });
  },
  /** GET /events/facets — filter-chip counts; same filter params as eventsPage (no sort/limit/offset). */
  eventFacets: (params?: {
    ticker?: string;
    category?: string;
    severity?: string;
    since?: string;
    until?: string;
    search?: string;
    /** Comma-separated codes whose disclosure counts are wanted (a filter panel's choices). */
    ticker_facet?: string;
  }, signal?: AbortSignal) => {
    const q = new URLSearchParams();
    for (const [key, value] of Object.entries(params ?? {})) {
      if (value !== undefined && value !== null && value !== "") q.set(key, String(value));
    }
    const qs = q.toString();
    return get<EventFacetsOut>(`/events/facets${qs ? `?${qs}` : ""}`, "no-store", signal);
  },
  /** GET /events/{id}/content — full disclosure body (fetched from KAP on first view; 503/429 when KAP is unreachable). */
  eventContent: (eventId: string, signal?: AbortSignal) =>
    get<EventContentOut>(`/events/${seg(eventId)}/content`, "no-store", signal),

  // Prices (real-time, no cache)
  prices: (ticker: string, limit = 90) => {
    const q = new URLSearchParams({ ticker: ticker.trim(), limit: String(limit) });
    return get<PriceOut[]>(`/prices?${q}`, "no-store");
  },
  latestPrice: (ticker: string) => {
    const q = new URLSearchParams({ ticker: ticker.trim() });
    return get<PriceLatestOut | null>(`/prices/latest?${q}`, "no-store");
  },

  // Financials (DB, cacheable)
  financials: (ticker: string, statementType?: string) => {
    const q = new URLSearchParams({ ticker: ticker.trim() });
    if (statementType) q.set("statement_type", statementType);
    return get<FinancialStatementOut[]>(`/financials?${q}`);
  },
  financialRatios: (ticker: string) => {
    const q = new URLSearchParams({ ticker: ticker.trim() });
    return get<FinancialRatioOut[]>(`/financials/ratios?${q}`);
  },

  // Technical (backend caches 60s, let fetch cache too)
  rsi: (ticker: string, period?: number) =>
    get(`/technical/${seg(ticker)}/rsi${period ? `?period=${encodeURIComponent(String(period))}` : ""}`),
  macd: (ticker: string) => get(`/technical/${seg(ticker)}/macd`),
  bollinger: (ticker: string) => get(`/technical/${seg(ticker)}/bollinger`),
  signals: (ticker: string) =>
    get<TechnicalSignals>(`/technical/${seg(ticker)}/signals`),
  signalsAllTimeframes: (ticker: string) =>
    get(`/technical/${seg(ticker)}/signals/all-timeframes`),
  supertrend: (ticker: string) => get(`/technical/${seg(ticker)}/supertrend`),
  stochastic: (ticker: string) => get(`/technical/${seg(ticker)}/stochastic`),
  sma: (ticker: string, period?: number) =>
    get(`/technical/${seg(ticker)}/sma${period ? `?period=${encodeURIComponent(String(period))}` : ""}`),
  ema: (ticker: string, period?: number) =>
    get(`/technical/${seg(ticker)}/ema${period ? `?period=${encodeURIComponent(String(period))}` : ""}`),
  movingAverages: (ticker: string) =>
    get<MovingAveragesOut>(`/technical/${seg(ticker)}/moving-averages`),
  pivots: (ticker: string) =>
    get<PivotsOut>(`/technical/${seg(ticker)}/pivots`),

  // Fundamentals (backend caches 300s)
  companyInfo: (ticker: string) =>
    get<CompanyInfo>(`/fundamentals/${seg(ticker)}/info`),
  fastInfo: (ticker: string) => get(`/fundamentals/${seg(ticker)}/fast-info`),
  balanceSheet: (ticker: string, quarterly = false) =>
    get(`/fundamentals/${seg(ticker)}/balance-sheet?quarterly=${quarterly}`),
  incomeStatement: (ticker: string, quarterly = false) =>
    get(`/fundamentals/${seg(ticker)}/income-statement?quarterly=${quarterly}`),
  cashflow: (ticker: string, quarterly = false) =>
    get(`/fundamentals/${seg(ticker)}/cashflow?quarterly=${quarterly}`),
  dividends: (ticker: string) =>
    get(`/fundamentals/${seg(ticker)}/dividends`),
  holders: (ticker: string) =>
    get(`/fundamentals/${seg(ticker)}/holders`),
  recommendations: (ticker: string) =>
    get(`/fundamentals/${seg(ticker)}/recommendations`),
  priceTargets: (ticker: string) =>
    get(`/fundamentals/${seg(ticker)}/price-targets`),
  earningsDates: (ticker: string) =>
    get(`/fundamentals/${seg(ticker)}/earnings-dates`),
  liveRatios: (ticker: string) =>
    get(`/fundamentals/${seg(ticker)}/live-ratios`),
  /** The stock's KAP sector: each metric's sector median next to the stock's value, and the sector's companies. */
  companySector: (ticker: string, signal?: AbortSignal) =>
    get<CompanySectorOut>(`/fundamentals/${seg(ticker)}/sector`, "default", signal),
  /** Companies most similar to the stock (sub-sector, size, profile), each with its score and reasons. */
  companyPeers: (ticker: string, signal?: AbortSignal) =>
    get<CompanyPeersOut>(`/fundamentals/${seg(ticker)}/peers`, "default", signal),
  liveNews: (ticker: string) =>
    get(`/fundamentals/${seg(ticker)}/live-news`),
  tickerNews: (ticker: string, hours = 48) =>
    get(`/news/${seg(ticker)}?hours=${encodeURIComponent(String(hours))}`),
  latestNews: (hours = 24, limit = 60) =>
    get(`/news/latest?hours=${hours}&limit=${limit}`),

  // Macro (backend caches 600s)
  tcmb: () => get("/macro/tcmb"),
  policyRate: () => get("/macro/policy-rate"),
  inflation: () => get("/macro/inflation"),
  fx: (symbol: string) => get(`/macro/fx/${seg(symbol)}`),
  calendar: () => get("/macro/calendar"),
  /**
   * Economic calendar (backend default TR,US, last month → next month); rows carry `tags` /
   * `key_event`, see components/makro/calendar. `start` / `end` ("YYYY-MM-DD") pick another window.
   */
  economicCalendar: (params: { countries?: string[]; start?: string; end?: string } = {}, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    const countries = (params.countries ?? []).filter(Boolean);
    if (countries.length > 0) query.set("countries", countries.join(","));
    if (params.start) query.set("start", params.start);
    if (params.end) query.set("end", params.end);
    const qs = query.toString();
    return get<unknown>(`/macro/calendar${qs ? `?${qs}` : ""}`, "default", signal);
  },
  tcmbCalendar: (signal?: AbortSignal) => get("/macro/tcmb-calendar", "default", signal),
  fxBulletin: (signal?: AbortSignal) => get("/macro/fx-bulletin", "default", signal),
  /** Bond yields, FX, gold/silver, Brent, DXY — one snapshot (backend caches 60 s). */
  macroMarkets: (signal?: AbortSignal) => get("/macro/markets", "no-store", signal),
  macroMarketHistory: (key: string, period: string, signal?: AbortSignal) =>
    request<{ points?: unknown }>(`/macro/markets/${seg(key)}/history?period=${encodeURIComponent(period)}`, {
      signal,
      mapResponse: (payload) => ({ ...payload, points: keyedRows<{ date: string }>(payload?.points ?? [], "date", "/macro/markets/history") }),
    }),
  /** Growth, labour, external, fiscal indicators (backend caches 1 h). */
  macroIndicators: (signal?: AbortSignal) => get("/macro/indicators", "default", signal),

  // Market (backend caches 120s)
  screener: (filters?: Record<string, unknown>, signal?: AbortSignal) =>
    filters
      ? post<ScreenerOut>("/market/screener", filters, signal)
      : get<ScreenerOut>("/market/screener", "default", signal),
  screenerTemplates: () => get("/market/screener/templates"),
  /** Every BIST stock with price, ratio, technical and analyst fields (the /tarama page filters it client-side). */
  screenerUniverse: (signal?: AbortSignal) =>
    request<ScreenerUniverseOut>("/market/screener/universe", {
      signal,
      mapResponse: (payload) => ({
        ...payload,
        rows: keyedRows<ScreenerUniverseOut["rows"][number]>(payload?.rows, "symbol", "/market/screener/universe"),
        warnings: payload.warnings ?? [],
      }),
    }),
  scanner: (condition?: string) =>
    get(`/market/scanner${condition ? `?${new URLSearchParams({ condition })}` : ""}`),
  /** Session state of the exchange: holidays, half days, closures, halts. */
  marketSession: (signal?: AbortSignal) => get<MarketSessionOut>("/market/session", "no-store", signal),
  indices: (signal?: AbortSignal) => get<IndicesOut>("/market/indices", "default", signal),
  /** Canonical yfinance-style periods (1d, 5d, 1mo, 3mo, 6mo, ytd, 1y, 5y, max). */
  indexData: (symbol: string, period: ChartPeriod | (string & {}) = "1mo", signal?: AbortSignal) =>
    get<IndexHistoryOut>(`/market/index/${seg(symbol)}?period=${encodeURIComponent(period)}`, "default", signal),
  search: (q: string, signal?: AbortSignal) =>
    request<SymbolSearchOut>(`/market/search?q=${encodeURIComponent(q)}`, { signal, timeoutMs: WAIT.searchTimeout }),
  allCompanies: (signal?: AbortSignal) => get<AllCompaniesOut>("/market/companies/all", "default", signal),
  snapshot: (symbols: string[], signal?: AbortSignal) =>
    request<SnapshotOut>(`/market/snapshot?symbols=${symbols.map(seg).join(",")}`, {
      cache: "no-store",
      signal,
      mapResponse: (payload) => ({ ...payload, snapshot: payload?.snapshot ?? {} }),
    }),
  tickerHistory: (ticker: string, period = "1ay", signal?: AbortSignal) =>
    get<{ ticker: string; period: string; data: Array<Record<string, unknown>> }>(
      `/market/ticker/${seg(ticker)}/history?period=${encodeURIComponent(period)}`,
      "default",
      signal,
    ),
  /**
   * Chart series for the interactive charts (components/charts): the period's
   * window in `data` plus up to `warmup` earlier bars (same interval) in `warmup`,
   * so indicators are valid from the first visible bar. `currency: "USD"`: prices
   * in dollars (each bar divided by its USD/TRY close).
   */
  chartHistory: (
    kind: "ticker" | "index",
    symbol: string,
    period: ChartPeriod,
    warmup: number,
    currency: "TRY" | "USD",
    signal?: AbortSignal,
  ) => get<ChartHistoryOut>(chartHistoryPath(kind, symbol, period, warmup, currency), "default", signal),

  // Data platform status & quality
  dataStatus: (signal?: AbortSignal) => get<DataStatusOut>("/data/status", "no-store", signal),
  dataQuality: (
    params?: { status?: QualityCheckStatus; check?: string; limit?: number },
    signal?: AbortSignal,
  ) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.check) q.set("check", params.check);
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return get<QualityCheckOut[]>(`/data/quality${qs ? `?${qs}` : ""}`, "no-store", signal);
  },

  // Polling
  pollingState: (signal?: AbortSignal) => get<PollingStateOut[]>("/polling-state", "no-store", signal),

  /** Whether the AI assistant is configured (POST /assistant/ask streams; see components/assistant). */
  assistantStatus: (signal?: AbortSignal) =>
    get<{ enabled: boolean; model: string | null; max_question_chars: number }>("/assistant/status", "no-store", signal),
};
