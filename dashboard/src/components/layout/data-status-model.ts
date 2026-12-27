import { formatRelativeTime, parseDate } from "../../lib/format.ts";
import type { TranslationKey, TranslationVars } from "../../lib/i18n.ts";
import { isPollerStale } from "../../lib/market-hours.ts";
import type {
  DataStatusOut,
  DomainFreshness,
  DomainStatus,
  DomainStatusOut,
  PollingStateOut,
  QualityCheckOut,
  SourceOut,
} from "@/types";

export type Translator = (key: TranslationKey, vars?: TranslationVars) => string;

export type DataHealth = "loading" | "fresh" | "stale" | "down" | "unknown";

export interface FeedStatus {
  code: string;
  label: string;
  lastSuccess: Date | null;
  stale: boolean;
  down: boolean;
  empty: boolean;
  failures: number;
  status?: DomainStatus;
  freshness?: DomainFreshness;
  rowCount?: number;
}

export interface QualityIssue {
  checkName: string;
  subject: string | null;
  status: "warn" | "fail";
  checkedAt: Date | null;
}

export interface QualitySummary {
  total: number;
  pass: number;
  warn: number;
  fail: number;
  latestCheckedAt: Date | null;
  issues: QualityIssue[];
}

export interface DataStatusModel {
  source: "platform" | "legacy" | "none";
  health: DataHealth;
  feeds: FeedStatus[];
  primary: FeedStatus | null;
  quality: QualitySummary | null;
  generatedAt: Date | null;
}

const DOMAIN_ORDER = ["market", "fundamentals", "macro", "universe", "quality"] as const;

const DOMAIN_LABELS: Record<string, TranslationKey> = {
  universe: "status.domain.universe",
  market: "status.domain.market",
  fundamentals: "status.domain.fundamentals",
  macro: "status.domain.macro",
  quality: "status.domain.quality",
};

const SOURCE_LABELS: Record<string, TranslationKey> = {
  kap: "status.source.kap",
  price: "status.source.price",
  financials: "status.source.financials",
};

/** KAP drives "latest developments" on legacy `/polling-state`. */
const LEGACY_PRIMARY_SOURCE = "kap";
/** Preferred primary domain for the concise inline footer detail. */
const PLATFORM_PRIMARY_DOMAIN = "market";

const OK_JOB_STATUSES = new Set(["ok", "success", "partial"]);
const FAILED_JOB_STATUSES = new Set(["failed", "error"]);

/**
 * Parse a timestamp or calendar date from `/data/status` while ignoring bare fiscal
 * period labels like `"2025/12"` (which `financial_statements.latest` uses).
 */
function parseStatusMoment(raw: string | null | undefined): { date: Date; exact: boolean } | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  // Fiscal periods such as "2025/12" or "2026-06" are not ingestion timestamps.
  if (/^\d{4}[/-]\d{1,2}$/.test(trimmed) || /^\d{1,2}[/-]\d{4}$/.test(trimmed)) return null;
  const exact = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(trimmed);
  const parsed = parseDate(trimmed);
  return parsed ? { date: parsed, exact } : null;
}

function newestDate(dates: readonly Date[]): Date | null {
  let best: Date | null = null;
  for (const d of dates) {
    if (best === null || d.getTime() > best.getTime()) best = d;
  }
  return best;
}

function domainLastSuccess(domain: DomainStatusOut): Date | null {
  const exactDates: Date[] = [];
  const dayDates: Date[] = [];

  for (const job of domain.jobs ?? []) {
    const status = (job.status ?? "").toLowerCase();
    if (!OK_JOB_STATUSES.has(status)) continue;
    const moment = parseStatusMoment(job.finished_at ?? job.started_at);
    if (!moment) continue;
    if (moment.exact) exactDates.push(moment.date);
    else dayDates.push(moment.date);
  }

  for (const table of domain.tables ?? []) {
    const moment = parseStatusMoment(table.latest);
    if (!moment) continue;
    if (moment.exact) exactDates.push(moment.date);
    else dayDates.push(moment.date);
  }

  // Prefer exact timestamps over calendar-day-only dates so "2026-11-25T10:15:00Z" wins cleanly.
  return newestDate(exactDates) ?? newestDate(dayDates);
}

function domainRank(domain: string): number {
  const idx = (DOMAIN_ORDER as readonly string[]).indexOf(domain);
  return idx === -1 ? DOMAIN_ORDER.length : idx;
}

/** Summarizes `GET /data/quality` checks; null when unavailable, empty object when `[]`. */
export function summarizeQuality(checks: readonly QualityCheckOut[] | null | undefined): QualitySummary | null {
  if (!Array.isArray(checks)) return null;
  let pass = 0;
  let warn = 0;
  let fail = 0;
  const checkedDates: Date[] = [];
  const issues: QualityIssue[] = [];

  for (const check of checks) {
    if (!check || typeof check !== "object" || typeof check.check_name !== "string") continue;
    const checkedAt = parseDate(check.checked_at);
    if (checkedAt) checkedDates.push(checkedAt);

    if (check.status === "pass") {
      pass += 1;
    } else if (check.status === "warn") {
      warn += 1;
      issues.push({
        checkName: check.check_name,
        subject: check.subject ?? null,
        status: "warn",
        checkedAt,
      });
    } else if (check.status === "fail") {
      fail += 1;
      issues.push({
        checkName: check.check_name,
        subject: check.subject ?? null,
        status: "fail",
        checkedAt,
      });
    }
  }

  const sortedIssues = issues.toSorted((a, b) => {
    const sev = Number(b.status === "fail") - Number(a.status === "fail");
    if (sev !== 0) return sev;
    return a.checkName.localeCompare(b.checkName) || (a.subject ?? "").localeCompare(b.subject ?? "");
  });

  return {
    total: pass + warn + fail,
    pass,
    warn,
    fail,
    latestCheckedAt: newestDate(checkedDates),
    issues: sortedIssues,
  };
}

/** Builds the UI status model from `GET /data/status` + optional `GET /data/quality`. */
export function buildPlatformStatusModel(
  dataStatus: DataStatusOut | null | undefined,
  qualityChecks: readonly QualityCheckOut[] | null | undefined,
  t: Translator,
): DataStatusModel {
  const quality = summarizeQuality(qualityChecks);
  if (!dataStatus || !Array.isArray(dataStatus.domains) || dataStatus.domains.length === 0) {
    return {
      source: "none",
      health: "unknown",
      feeds: [],
      primary: null,
      quality,
      generatedAt: parseDate(dataStatus?.generated_at),
    };
  }

  const feeds: FeedStatus[] = dataStatus.domains
    // The footer sits on every page: a row without a name must not take the whole site down.
    .filter((domain) => typeof domain?.domain === "string")
    .map((domain) => {
      const labelKey = DOMAIN_LABELS[domain.domain];
      const failures = (domain.jobs ?? []).filter((job) => FAILED_JOB_STATUSES.has((job.status ?? "").toLowerCase())).length;
      const rowCount = (domain.tables ?? []).reduce(
        (sum, tbl) => sum + (typeof tbl.row_count === "number" && Number.isFinite(tbl.row_count) && tbl.row_count > 0 ? tbl.row_count : 0),
        0,
      );
      const down = domain.status === "down";
      const empty = domain.freshness === "empty";
      const stale = domain.status === "degraded" || domain.freshness === "stale";
      return {
        code: domain.domain,
        label: labelKey ? t(labelKey) : domain.domain,
        lastSuccess: domainLastSuccess(domain),
        stale,
        down,
        empty,
        failures,
        status: domain.status,
        freshness: domain.freshness,
        rowCount,
      };
    })
    .toSorted((a, b) => domainRank(a.code) - domainRank(b.code) || a.label.localeCompare(b.label));

  const primary =
    feeds.find((f) => f.code === PLATFORM_PRIMARY_DOMAIN) ??
    feeds.find((f) => f.lastSuccess !== null) ??
    feeds[0] ??
    null;

  let health: DataHealth;
  // Quality checks are per check+subject (e.g. one ticker's cross-check), so a single
  // failing check must not paint the whole platform as down: quality issues degrade to
  // "stale" at most. Only the ingestion status itself can report "down".
  const qualityIssues = quality !== null && (quality.fail > 0 || quality.warn > 0);
  if (dataStatus.status === "down") {
    health = "down";
  } else if (dataStatus.status === "degraded" || qualityIssues) {
    health = "stale";
  } else if (dataStatus.status === "ok") {
    health = "fresh";
  } else {
    health = "unknown";
  }

  return {
    source: "platform",
    health,
    feeds,
    primary,
    quality,
    generatedAt: parseDate(dataStatus.generated_at),
  };
}

/** Graceful fallback for legacy backends / demo captures serving `/polling-state` + `/sources`. */
export function buildLegacyStatusModel(
  pollingState: readonly PollingStateOut[] | null | undefined,
  sources: readonly SourceOut[] | null | undefined,
  now: number,
  t: Translator,
): DataStatusModel {
  if (!Array.isArray(pollingState) || !Array.isArray(sources)) {
    return { source: "none", health: "unknown", feeds: [], primary: null, quality: null, generatedAt: null };
  }
  const sourcesById = new Map(sources.map((s) => [s.id, s]));
  const feeds: FeedStatus[] = pollingState
    .map((state): FeedStatus | null => {
      const source = sourcesById.get(state.source_id);
      if (!source || !source.enabled || typeof source.name !== "string") return null;
      const lastSuccess = parseDate(state.last_success_at);
      const labelKey = SOURCE_LABELS[source.code];
      const stale = isPollerStale(lastSuccess, source.poll_interval_seconds, now);
      return {
        code: source.code,
        label: labelKey ? t(labelKey) : source.name,
        lastSuccess,
        stale,
        down: false,
        empty: lastSuccess === null,
        failures: state.consecutive_failures,
      };
    })
    .filter((feed): feed is FeedStatus => feed !== null)
    .toSorted((a, b) =>
      a.code === LEGACY_PRIMARY_SOURCE
        ? -1
        : b.code === LEGACY_PRIMARY_SOURCE
          ? 1
          : a.label.localeCompare(b.label),
    );

  const primary = feeds.find((f) => f.code === LEGACY_PRIMARY_SOURCE) ?? null;
  const health: DataHealth = primary
    ? primary.stale
      ? "stale"
      : "fresh"
    : feeds.some((f) => !f.stale)
      ? "fresh"
      : "unknown";

  return { source: "legacy", health, feeds, primary, quality: null, generatedAt: null };
}

/** Single-line summary for a domain or legacy polling feed. */
export function formatFeedLine(feed: FeedStatus, source: DataStatusModel["source"], t: Translator, now: number): string {
  const when = feed.lastSuccess
    ? formatRelativeTime(feed.lastSuccess, now)
    : feed.empty && source === "platform"
      ? t("status.empty")
      : t("status.never");
  const failureKey: TranslationKey = source === "platform" ? "status.jobFailures" : "status.failures";
  const failures = feed.failures > 0 ? ` · ${t(failureKey, { count: feed.failures })}` : "";
  return `${feed.label}: ${when}${failures}`;
}

/** Concise one-line summary of `/data/quality` checks. */
export function formatQualityLine(quality: QualitySummary | null, t: Translator): string | null {
  if (!quality) return null;
  if (quality.total === 0) return t("status.qualityEmpty");
  if (quality.fail > 0 && quality.warn > 0) {
    return t("status.qualityIssues", { fail: quality.fail, warn: quality.warn, total: quality.total });
  }
  if (quality.fail > 0) {
    return t("status.qualityFail", { fail: quality.fail, total: quality.total });
  }
  if (quality.warn > 0) {
    return t("status.qualityWarn", { warn: quality.warn, total: quality.total });
  }
  return t("status.qualityAllPass", { pass: quality.pass, total: quality.total });
}

/** Multiline tooltip text combining per-domain lines and quality summary. */
export function formatStatusTooltip(model: DataStatusModel, t: Translator, now: number | null): string | undefined {
  if (now === null) return undefined;
  const lines = model.feeds.map((feed) => formatFeedLine(feed, model.source, t, now));
  const qualityLine = formatQualityLine(model.quality, t);
  if (qualityLine) lines.push(qualityLine);
  return lines.length > 0 ? lines.join("\n") : undefined;
}
