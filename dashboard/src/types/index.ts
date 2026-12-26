/**
 * Frontend types aligned with backend Pydantic schemas.
 *
 * Source of truth: src/schemas/events.py, src/schemas/data.py, src/core/meta.py
 * Keep in sync when backend schemas change.
 */

export type ServedFrom = "live" | "store" | "stale";

/** Additive provenance/freshness block attached to store-first API responses (`src/core/meta.py`). */
export type DataMetaOut = {
  source: string;
  source_url?: string | null;
  as_of?: string | null;
  fetched_at: string;
  age_seconds?: number | null;
  served_from: ServedFrom;
  stale: boolean;
  delay_seconds?: number | null;
  notes?: string[];
};

export interface Company {
  id: string;
  ticker: string;
  legal_name: string;
  display_name: string;
  isin?: string | null;
  exchange?: string | null;
  is_active: boolean;
  // Data-platform reference fields (additive, optional for older payloads).
  tracking_tier?: "core" | "universe" | (string & {}) | null;
  listing_status?: "listed" | "suspended" | "delisted" | (string & {}) | null;
  security_type?: string | null;
  sector?: string | null;
  industry?: string | null;
  market_segment?: string | null;
  website?: string | null;
  kap_member_oid?: string | null;
  free_float_pct?: number | null;
  foreign_ratio_pct?: number | null;
  last_seen_at?: string | null;
  reference_updated_at?: string | null;
}

export interface EventOut {
  id: string;
  event_type: "KAP_DISCLOSURE" | "OFFICIAL_NEWS" | "OFFICIAL_IR_UPDATE";
  title?: string | null;
  excerpt?: string | null;
  published_at?: string | null;
  event_url?: string | null;
  source_code: string;
  severity: "INFO" | "WATCH" | "HIGH";
  is_notifiable: boolean;
  ticker?: string | null;
  category?: string | null;
  created_at: string;
  // KAP overhaul fields — optional because older backends omit them.
  /** EventCategory enum name (DIVIDEND, CAPITAL_INCREASE, …); prefer it over the legacy `category` slug. */
  category_code?: string | null;
  /** KAP "Özet" headline, only when it adds information beyond `title` (the form name). */
  summary?: string | null;
  /** All tracked tickers of this disclosure, sorted (`ticker` is the first one). */
  tickers?: string[];
  /** Display name of `ticker`'s company. */
  company_name?: string | null;
  /** KAP publisher title, e.g. "İSTANBUL TAKAS VE SAKLAMA BANKASI A.Ş.". */
  publisher?: string | null;
  /** Corrected ("düzeltme") disclosure. */
  is_correction?: boolean;
  attachment_count?: number | null;
  /** Who set `severity`: ai (the model read the whole disclosure, PDFs included), form (a fixed KAP form) or rules. */
  severity_source?: "ai" | "form" | "rules";
  /** The model's one-sentence account of the disclosure (its numbers are checked against the text). */
  ai_summary?: string | null;
}

export interface EventDetailOut extends EventOut {
  body_text?: string | null;
  metadata_json?: Record<string, unknown> | null;
  raw_event_id: string;
}

/** GET /events `sort` values. */
export type EventSort = "newest" | "oldest" | "severity" | "ticker";

/** GET /events/facets — counts for the filter chips (standard faceted-search semantics). */
export interface EventFacetsOut {
  /** Matches with every filter applied. */
  total: number;
  /** Keyed by category code; ignores the `category` filter. */
  categories: Record<string, number>;
  /** Ignores the `severity` filter. */
  severities: Partial<Record<"HIGH" | "WATCH" | "INFO", number>>;
  /** Only the codes asked for with `ticker_facet`; ignores the `ticker` filter. */
  tickers?: Record<string, number>;
}

/** One block of a disclosure body (GET /events/{id}/content). */
export type EventContentBlock =
  | { type: "heading"; text: string }
  | { type: "field"; label: string; value: string }
  /** Paragraphs separated by "\n\n", line breaks "\n". */
  | { type: "text"; text: string }
  /** First row is the header row. */
  | { type: "table"; rows: string[][] };

/**
 * text: `text` holds the PDF's extracted text · ocr: a scan whose `text` was read by a vision
 * model · no_text: scanned PDF that could not be read · too_large /
 * unreadable: not readable here · failed: KAP did not answer, a later view retries ·
 * skipped / unsupported (or null in older caches): listed by name only.
 */
export type EventAttachmentStatus = "text" | "ocr" | "no_text" | "too_large" | "unreadable" | "failed" | "skipped" | "unsupported";

export interface EventContentAttachment {
  name: string;
  type?: "pdf" | "other" | null;
  status?: EventAttachmentStatus | null;
  /** Monospace plain text (layout kept: table columns are aligned with spaces). */
  text?: string | null;
  pages?: number | null;
  /** Only the first pages / characters were read. */
  truncated?: boolean;
}

/** GET /events/{id}/content — full disclosure text fetched from KAP on first view, then cached. */
export interface EventContentOut {
  event_id: string;
  /** KAP page of the disclosure. */
  source_url: string | null;
  blocks: EventContentBlock[];
  /** Attachments; PDFs carry their extracted text (downloads happen on KAP). */
  attachments: EventContentAttachment[];
  /** Very large disclosures (financial reports) are cut. */
  truncated: boolean;
  fetched_at: string;
}

export interface PriceOut {
  id: string;
  ticker: string;
  source: string;
  // Decimal columns arrive as strings ("330.2500"); use toFiniteNumber().
  open?: string | null;
  high?: string | null;
  low?: string | null;
  close?: string | null;
  adjusted_close?: string | null;
  volume?: number | null;
  trading_date: string;
  interval: "1d" | "1h" | "15m";
  fetched_at: string;
  // Market store additive fields (src/schemas/events.py).
  turnover?: string | number | null;
  vwap?: string | number | null;
  adjusted?: boolean | null;
  is_final?: boolean | null;
}

export interface PriceLatestOut extends PriceOut {
  meta?: DataMetaOut | null;
}

export interface FinancialStatementOut {
  id: string;
  period: string;
  statement_type: string;
  period_type?: string | null;
  currency: string;
  data_json: Record<string, number | string | null>;
  fetched_at: string;
  // Fundamentals store additive fields (src/schemas/events.py).
  source?: string | null;
  months?: number | null;
  template?: string | null;
  restated?: boolean | null;
  restatement_factor?: number | null;
  fiscal_year_end_month?: number | null;
  consolidation?: string | null;
  presentation_unit?: string | null;
  published_at?: string | null;
  source_url?: string | null;
}

export interface FinancialRatioOut {
  id: string;
  period: string;
  basis?: "ttm" | "annual" | (string & {}) | null;
  operating_margin?: number | null;
  ev_ebitda?: number | null;
  revenue_growth_yoy?: number | null;
  net_income_growth_yoy?: number | null;
  market_cap?: number | null;
  roe?: number | null;
  roa?: number | null;
  net_margin?: number | null;
  gross_margin?: number | null;
  ebitda_margin?: number | null;
  pe_ratio?: number | null;
  pb_ratio?: number | null;
  ps_ratio?: number | null;
  debt_to_equity?: number | null;
  current_ratio?: number | null;
  net_debt_ebitda?: number | null;
  calculated_at: string;
  price?: number | null;
  shares_outstanding?: number | null;
  shares_source?: string | null;
  ttm_quarters?: string[] | null;
}

export interface TechnicalSignals {
  ticker?: string;
  summary?: {
    signal: "AL" | "SAT" | "NOTR";
    buy_count: number;
    sell_count: number;
    neutral_count: number;
  };
  signals?: Record<string, string>;
  rsi?: number;
  macd?: { macd: number; signal: number; histogram: number };
  bollinger?: { upper: number; middle: number; lower: number };
  meta?: DataMetaOut | null;
}

export interface MovingAveragesOut {
  ticker: string;
  sma: Record<string, number | null>;
  ema: Record<string, number | null>;
  golden_cross?: boolean | null;
  last_cross?: { type: string; date?: string | null; bars_ago?: number | null } | null;
  meta?: DataMetaOut | null;
}

export interface PivotsOut {
  ticker: string;
  session_date?: string | null;
  pivots?: {
    pivot: number;
    r1: number;
    r2: number;
    r3: number;
    s1: number;
    s2: number;
    s3: number;
  } | null;
  meta?: DataMetaOut | null;
}

export interface CompanyInfo {
  ticker?: string;
  source?: string;
  info?: Record<string, unknown>;
  meta?: DataMetaOut | null;
}

export interface StatsOut {
  total_raw_events: number;
  total_normalized_events: number;
  total_price_records: number;
  total_notifications: number;
  total_financial_records: number;
  pending_outbox: number;
}

export interface HealthResponse {
  status: "ok" | "degraded" | (string & {});
  version: string;
  environment: string;
  /** Database connectivity check ("ok" when reachable). */
  database?: "ok" | "unavailable" | (string & {});
}

export interface SourceOut {
  id: string;
  code: string;
  name: string;
  base_url?: string | null;
  kind: string;
  poll_interval_seconds: number;
  enabled: boolean;
}

// ---------------------------------------------------------------------------
// Polling / market endpoints (shapes verified against the live backend).
// Declared as `type` aliases (not interfaces) so they stay assignable to
// Record<string, unknown> for pages that still index them generically.
// ---------------------------------------------------------------------------

/** GET /polling-state */
export type PollingStateOut = {
  id: string;
  source_id: string;
  last_success_at: string | null;
  last_attempt_at: string | null;
  last_seen_external_id: string | null;
  consecutive_failures: number;
  last_error: string | null;
};

/** Live index quote (TradingView via borsapy). Pre-market fields can be null. */
export type IndexQuote = {
  symbol: string;
  name?: string | null;
  description?: string | null;
  exchange?: string | null;
  currency?: string | null;
  type?: string | null;
  last: number | null;
  change: number | null;
  /** Percent units: -0.78 means -0.78 %. */
  change_percent: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  prev_close: number | null;
  /** Share (lot) volume, not TRY turnover. */
  volume: number | null;
  bid?: number | null;
  ask?: number | null;
  bid_size?: number | null;
  ask_size?: number | null;
  /** Unix epoch seconds of the last update. */
  timestamp: number | null;
};

/** GET /market/indices */
export type IndicesOut = {
  source?: string;
  indices: string[];
  quotes: IndexQuote[];
  meta?: DataMetaOut | null;
};

/** One OHLCV bar from borsapy history (pandas column names). */
export type OhlcvBar = {
  /** ISO timestamp with offset, e.g. "2026-09-22T14:30:00+03:00". */
  Date?: string | null;
  Datetime?: string | null;
  Open?: number | null;
  High?: number | null;
  Low?: number | null;
  Close?: number | null;
  Volume?: number | null;
};

/** GET /market/index/{symbol}?period= */
export type IndexHistoryOut = {
  symbol: string;
  period: string;
  interval?: string;
  source?: string;
  /** Live quote; `{}` when the quote could not be fetched. */
  info?: Partial<IndexQuote>;
  data: OhlcvBar[];
  /** Last close strictly before the chart window (null for "max"). */
  reference_close?: number | null;
  /** Istanbul date (YYYY-MM-DD) of `reference_close`. */
  reference_date?: string | null;
  meta?: DataMetaOut | null;
};

/** Canonical chart periods accepted by /market/index and /market/ticker/.../history. */
export type ChartPeriod = "1d" | "5d" | "1mo" | "3mo" | "6mo" | "ytd" | "1y" | "5y" | "max";

/** Per-symbol quote in GET /market/snapshot. */
export type SnapshotQuote = {
  currency?: string | null;
  exchange?: string | null;
  timezone?: string | null;
  name?: string | null;
  last_price: number | null;
  open: number | null;
  day_high: number | null;
  day_low: number | null;
  previous_close: number | null;
  change?: number | null;
  /** Percent units. */
  change_percent: number | null;
  volume: number | null;
  turnover?: number | null;
  market_cap: number | null;
  updated_at?: string | null;
  session_state?: string | null;
  volume_source?: string | null;
  error?: string;
};

/** GET /market/snapshot?symbols=A,B */
export type SnapshotOut = {
  symbols: string[];
  snapshot: Record<string, SnapshotQuote | undefined>;
  source?: string;
  meta?: DataMetaOut | null;
};

/** Row of GET /market/screener (extra criteria_* columns vary by filter). */
export type ScreenerRow = {
  symbol: string;
  name?: string | null;
  close?: number | null;
  /** Percent units. */
  change_pct?: number | null;
  change_percent?: number | null;
  volume?: number | null;
  market_cap?: number | null;
  [criteria: string]: unknown;
};

/** GET /market/screener */
export type ScreenerOut = {
  filters?: Record<string, unknown>;
  source?: string;
  results: ScreenerRow[];
  meta?: DataMetaOut | null;
};

/**
 * Row of GET /market/screener/universe. Missing values are omitted (never null).
 * Units: prices/`target_price` in TL; `turnover`, `avg_turnover` (30-day average
 * share volume × price) and `market_cap` in TL; `pe`/`pb`/`ev_ebitda` multiples;
 * every other number is in percent except `rsi` (0–100), `rel_volume` (×) and
 * `tech_rating` (TradingView Recommend.All, −1…+1).
 */
export type ScreenerUniverseRow = {
  symbol: string;
  name?: string;
  /** TradingView sector/industry keys (English); labels come from the payload. */
  sector?: string;
  industry?: string;
  /** Curated BIST index codes the stock belongs to (e.g. "XU030"). */
  indices?: string[];
  close?: number;
  change_pct?: number;
  turnover?: number;
  avg_turnover?: number;
  market_cap?: number;
  /** Trailing P/E; absent for loss makers (then `loss` is true). */
  pe?: number;
  loss?: true;
  pb?: number;
  ev_ebitda?: number;
  dividend_yield?: number;
  roe?: number;
  net_margin?: number;
  rsi?: number;
  /** Close vs. SMA50 / SMA200, in percent. */
  sma50_dist?: number;
  sma200_dist?: number;
  /** SMA50/SMA200 cross on the latest daily bar. */
  cross?: "golden" | "death";
  tech_rating?: number;
  rel_volume?: number;
  /** Close vs. the 52-week high (≤ 0) / low (≥ 0), in percent. */
  high_52w_dist?: number;
  low_52w_dist?: number;
  perf_1w?: number;
  perf_1m?: number;
  perf_3m?: number;
  perf_ytd?: number;
  perf_1y?: number;
  /** İş Yatırım research rating. */
  recommendation?: "AL" | "TUT" | "SAT";
  target_price?: number;
  upside?: number;
  foreign_ratio?: number;
  /** KAP sector key (e.g. "bankalar", see lib/sectors.ts); absent for the few stocks KAP lists without one. */
  kap_sector?: string;
};

/** GET /market/screener/universe — every BIST stock for client-side screening. */
export type ScreenerUniverseOut = {
  /** ISO timestamp of the market-data fetch. */
  as_of: string;
  source?: string;
  /** The TradingView feed is delayed by this many minutes. */
  delay_minutes?: number;
  count: number;
  priced?: number;
  indices: Array<{ code: string; count: number }>;
  sectors: Array<{ key: string; name_tr: string; count: number }>;
  /** English industry key → Turkish label. */
  industries: Record<string, string>;
  /** Degraded parts: "analyst" (İş Yatırım), "indices" (index membership), "sectors" (KAP sectors). */
  warnings: string[];
  rows: ScreenerUniverseRow[];
  /** KAP sectors of the rows (KAP's name in capitals); absent with the "sectors" warning. */
  kap_sectors?: Array<{ key: string; name: string; count: number }>;
  meta?: DataMetaOut | null;
};

/** Metrics compared within a KAP sector (GET /fundamentals/{ticker}/sector). */
export type SectorMetricKey =
  | "market_cap" | "pe" | "pb" | "dividend_yield" | "change_pct"
  | "perf_1w" | "perf_1m" | "perf_3m" | "perf_ytd" | "perf_1y" | "foreign_ratio"
  | "gross_margin" | "operating_margin" | "ebitda_margin" | "net_margin" | "roe" | "roa"
  | "current_ratio" | "debt_to_equity" | "net_debt_ebitda" | "revenue_growth_yoy" | "net_income_growth_yoy"
  | "ps_ratio" | "ev_ebitda";

/**
 * One metric in the stock's sector: `median`/`p25`/`p75` are null below
 * `min_companies` counted companies; `count` = companies counted (dividend
 * yield: payers only), `reported` = companies with a value; `below`/`above` =
 * other companies with a lower/higher value (only when the stock's value counts).
 */
export type SectorMetricOut = {
  median: number | null;
  p25: number | null;
  p75: number | null;
  count: number;
  reported: number;
  value: number | null;
  below?: number;
  above?: number;
};

/** A company of the sector; metrics it has no value for are omitted. */
export type SectorPeerOut = {
  symbol: string;
  name?: string | null;
  /** Loss-making over the last 12 months (no P/E). */
  loss?: true;
  ratio_period?: string;
} & Partial<Record<SectorMetricKey, number>>;

/** GET /fundamentals/{ticker}/sector — `available: false` when KAP lists no sector for the stock. */
export type CompanySectorOut = {
  ticker: string;
  method: string;
  min_companies: number;
  available: boolean;
  sector: { key: string; name: string; count: number; market_cap: number | null; ratio_period: string | null } | null;
  /** Results period of the stock's own ratios ("2026/06"). */
  ratio_period?: string | null;
  metrics: Partial<Record<SectorMetricKey, SectorMetricOut>>;
  /** Every company of the sector, largest market cap first (the stock included). */
  peers: SectorPeerOut[];
  meta?: DataMetaOut | null;
};

/** Components of the similarity score (GET /fundamentals/{ticker}/peers `weights`). */
export type PeerComponentKey =
  | "industry" | "market_cap" | "revenue" | "ebitda_margin" | "debt_to_equity" | "revenue_growth_yoy" | "net_margin" | "roe";

/** Figures listed next to each similar company. */
export type PeerValueKey =
  | "market_cap" | "revenue" | "pe" | "pb" | "ebitda_margin" | "net_margin" | "roe" | "debt_to_equity" | "revenue_growth_yoy";

/** TradingView industry (sub-sector): English key, Turkish label. */
export type PeerIndustryOut = { key: string; name: string; count?: number };

/** Why a company was picked; every metric reason carries both companies' values. */
export type PeerReasonOut =
  | { type: "same_industry"; industry: PeerIndustryOut }
  | { type: "same_sector"; sector: string; fallback: boolean }
  | { type: "similar_size"; metric: "market_cap" | "revenue"; value: number; peer_value: number; similarity: number; ratio: number }
  | { type: "close_metric"; metric: PeerComponentKey; value: number; peer_value: number; similarity: number; difference: number };

export type PeerOut = {
  symbol: string;
  name?: string | null;
  /** 0–100. */
  score: number;
  /** Share (0–1) of the stock's score weight this company could be compared on. */
  coverage: number;
  sector?: string | null;
  industry?: PeerIndustryOut | null;
  reasons: PeerReasonOut[];
  components: Partial<Record<PeerComponentKey, number>>;
  /** Components the stock has and this company lacks. */
  missing: PeerComponentKey[];
  values: Partial<Record<PeerValueKey, number>>;
  loss?: true;
};

/**
 * GET /fundamentals/{ticker}/peers — the most similar companies, best first.
 * `scope`: "industry" (same KAP sector and sub-sector), "sector" (sub-sector too
 * small, widened to the KAP sector), "industry_wide" (the sector is small too:
 * the sub-sector's companies in other sectors join), null (no candidate).
 */
export type CompanyPeersOut = {
  ticker: string;
  available: boolean;
  min_peers: number;
  weights: Partial<Record<PeerComponentKey, number>>;
  reason_min_similarity: number;
  scope: "industry" | "sector" | "industry_wide" | null;
  fallback: boolean;
  sector: { key: string; name: string; count: number } | null;
  industry: PeerIndustryOut | null;
  company: { symbol: string; name?: string | null; values: Partial<Record<PeerValueKey, number>>; loss?: true } | null;
  /** Components the stock itself has no value for (compared for nobody). */
  unavailable: PeerComponentKey[];
  candidates: number;
  peers: PeerOut[];
  meta?: DataMetaOut | null;
};

/** Result of GET /market/search */
export type SymbolSearchResult = {
  symbol: string;
  ticker?: string | null;
  name?: string | null;
  full_name?: string | null;
  description?: string | null;
  exchange?: string | null;
  type?: string | null;
  currency?: string | null;
  country?: string | null;
  sector?: string | null;
};

/** GET /market/search?q= */
export type SymbolSearchOut = {
  query: string;
  source?: string;
  results: SymbolSearchResult[];
  meta?: DataMetaOut | null;
};

/** GET /market/companies/all — the BIST equity universe (store-first snapshot / DB fallback). */
export type AllCompaniesOut = {
  count: number;
  source?: string;
  /** `criteria_8` is İş Yatırım's market value column, million TL (omitted on DB fallback). */
  companies: Array<{
    symbol: string;
    name?: string | null;
    criteria_8?: number | null;
    sector?: string | null;
    market?: string | null;
  }>;
  meta?: DataMetaOut | null;
  error?: string;
};

/**
 * GET /market/ticker/{t}/history and /market/index/{s} with `warmup` > 0 (used by
 * components/charts). `data` is the period's window, `warmup` the bars right
 * before it (same interval, ascending, may be empty).
 */
export type ChartHistoryOut = {
  period: string;
  interval?: string;
  info?: Record<string, unknown>;
  data: OhlcvBar[];
  warmup?: OhlcvBar[];
  /** Last close strictly before the window (null for "max"). */
  reference_close?: number | null;
  reference_date?: string | null;
  /** Currency of the bar prices; "USD": every bar divided by its own USD/TRY close. */
  currency?: "TRY" | "USD";
  /** USD only: the newest USD/TRY close (what the latest bar is divided by). */
  fx?: { pair: string; source: string; rate: number | null; bar_time: string };
  meta?: DataMetaOut | null;
  error?: string;
};

// ---------------------------------------------------------------------------
// Data platform status & quality endpoints (src/schemas/data.py)
// ---------------------------------------------------------------------------

export type DomainStatus = "ok" | "degraded" | "down";
export type DomainFreshness = "fresh" | "stale" | "empty";
export type QualityCheckStatus = "pass" | "warn" | "fail";

export type JobRunOut = {
  job: string;
  scope?: string | null;
  status: string;
  started_at?: string | null;
  finished_at?: string | null;
  items_total: number;
  items_ok: number;
  items_failed: number;
  error?: string | null;
};

export type TableStatOut = {
  table: string;
  row_count: number;
  latest?: string | null;
};

export type DomainStatusOut = {
  domain: string;
  status: DomainStatus;
  freshness: DomainFreshness;
  jobs: JobRunOut[];
  tables: TableStatOut[];
};

/** GET /data/status */
export type DataStatusOut = {
  generated_at: string;
  status: DomainStatus;
  domains: DomainStatusOut[];
  polling_state: PollingStateOut[];
};

/** GET /data/quality and GET /data/quality/history */
export type QualityCheckOut = {
  id: string;
  check_name: string;
  subject?: string | null;
  status: QualityCheckStatus;
  expected?: string | number | null;
  actual?: string | number | null;
  deviation?: string | number | null;
  details_json?: Record<string, unknown> | null;
  checked_at: string;
};
