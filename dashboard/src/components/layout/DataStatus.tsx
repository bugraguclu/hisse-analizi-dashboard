"use client";

import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, isApiError } from "@/lib/api";
import { STALE_TIME } from "@/lib/queryClient";
import { formatMarketDate } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import type { TranslationKey } from "@/lib/i18n";
import { useIsDisconnected, useOfflineSummary } from "@/hooks/use-network-status";
import { useNow } from "@/hooks/use-now";
import { cn } from "@/lib/utils";
import {
  buildLegacyStatusModel,
  buildPlatformStatusModel,
  formatFeedLine,
  formatQualityLine,
  formatStatusTooltip,
  type DataHealth,
  type DataStatusModel,
  type FeedStatus,
  type QualitySummary,
} from "./data-status-model";

export type { DataHealth, DataStatusModel, FeedStatus, QualitySummary };

const STATUS_POLL_MS = 5 * 60_000;
const MAX_VISIBLE_QUALITY_ISSUES = 3;

/**
 * Platform ingestion & quality health from `GET /data/status` + `GET /data/quality`.
 * Falls back gracefully to `/polling-state` + `/sources` only when `/data/status`
 * returns 404 (e.g. static demo captures or older backends).
 */
export function useDataStatus(): DataStatusModel {
  const { t } = useLocale();
  const now = useNow();

  const statusQ = useQuery({
    queryKey: ["data-status"],
    queryFn: ({ signal }) => api.dataStatus(signal),
    staleTime: STATUS_POLL_MS,
    refetchInterval: STATUS_POLL_MS,
  });

  // React Query 5 keeps the last successful `data` when a background refetch fails
  // (status flips to "error"), so "has data" is the signal, not `isSuccess`. Legacy mode is
  // only chosen when `/data/status` never answered: a later 404 mid-session must not flip
  // an already-working platform footer over to `/polling-state`.
  const hasStatusData = statusQ.data !== undefined;
  const useLegacyFallback =
    !hasStatusData && statusQ.isError && isApiError(statusQ.error) && statusQ.error.status === 404;

  const qualityQ = useQuery({
    queryKey: ["data-quality"],
    // Backend default is the newest 200 rows; ask for its max (500, `le=500` in
    // routers_data.py) so pass/warn/fail counts are not silently truncated.
    queryFn: ({ signal }) => api.dataQuality({ limit: 500 }, signal),
    staleTime: STATUS_POLL_MS,
    refetchInterval: STATUS_POLL_MS,
    enabled: !useLegacyFallback,
    // Quality is an additive overlay; never block or hammer if absent on legacy backends.
    retry: (failureCount, error) => !(isApiError(error) && error.isClientError) && failureCount < 1,
  });

  const pollingQ = useQuery({
    queryKey: ["polling-state"],
    queryFn: ({ signal }) => api.pollingState(signal),
    staleTime: STATUS_POLL_MS,
    refetchInterval: STATUS_POLL_MS,
    enabled: useLegacyFallback,
  });

  const sourcesQ = useQuery({
    queryKey: ["sources"],
    queryFn: () => api.sources(),
    staleTime: STALE_TIME.reference,
    enabled: useLegacyFallback,
  });

  return useMemo<DataStatusModel>(() => {
    if (statusQ.isPending || now === null) {
      return { source: "none", health: "loading", feeds: [], primary: null, quality: null, generatedAt: null };
    }
    if (hasStatusData) {
      // Same for quality: keep showing the last known checks if a refetch failed.
      const checks = qualityQ.data ?? null;
      return buildPlatformStatusModel(statusQ.data, checks, t);
    }
    if (useLegacyFallback) {
      if (pollingQ.isPending || sourcesQ.isPending) {
        return { source: "none", health: "loading", feeds: [], primary: null, quality: null, generatedAt: null };
      }
      if (pollingQ.isError || sourcesQ.isError) {
        return { source: "none", health: "unknown", feeds: [], primary: null, quality: null, generatedAt: null };
      }
      return buildLegacyStatusModel(pollingQ.data, sourcesQ.data, now, t);
    }
    return { source: "none", health: "unknown", feeds: [], primary: null, quality: null, generatedAt: null };
  }, [
    statusQ.isPending,
    hasStatusData,
    statusQ.data,
    qualityQ.data,
    useLegacyFallback,
    pollingQ.isPending,
    pollingQ.isError,
    pollingQ.data,
    sourcesQ.isPending,
    sourcesQ.isError,
    sourcesQ.data,
    now,
    t,
  ]);
}

const DOT_CLASS: Record<DataHealth, string> = {
  loading: "bg-muted-foreground/60 skeleton-pulse",
  fresh: "bg-up",
  stale: "bg-warn",
  down: "bg-destructive",
  unknown: "bg-muted-foreground/60",
};

const LABEL_KEY: Record<DataHealth, TranslationKey> = {
  loading: "common.loading",
  fresh: "status.fresh",
  stale: "status.stale",
  down: "status.down",
  unknown: "status.unknown",
};

function healthTextClass(health: DataHealth, offlineFallback: boolean): string | undefined {
  if (offlineFallback || health === "stale") return "text-warn";
  if (health === "down") return "text-destructive";
  return undefined;
}

/**
 * Low-prominence data-platform & quality indicator.
 * - `inline`: dot + label + primary domain/feed age (plus quality alert count if any), for the site footer
 * - `panel`: full per-domain breakdown and quality check summary for the mobile drawer
 */
export function DataStatus({ variant, className }: { variant: "inline" | "panel"; className?: string }) {
  const { t } = useLocale();
  const now = useNow();
  const disconnected = useIsDisconnected();
  const offlineSummary = useOfflineSummary();
  const model = useDataStatus();
  const { health, feeds, primary, quality, source } = model;

  const offlineFallback = disconnected && (health === "unknown" || health === "loading");
  const label = offlineFallback ? t("status.offline") : t(LABEL_KEY[health]);
  const qualityLine = !offlineFallback ? formatQualityLine(quality, t) : null;
  const hasQualityIssues = quality !== null && (quality.fail > 0 || quality.warn > 0);

  const inlineParts: string[] = [];
  if (offlineFallback) {
    if (offlineSummary?.updatedAt) {
      inlineParts.push(t("offline.lastSaved", { time: formatMarketDate(offlineSummary.updatedAt, "dayMonthTime") }));
    }
  } else {
    if (now !== null && primary) inlineParts.push(formatFeedLine(primary, source, t, now));
    if (hasQualityIssues && qualityLine) inlineParts.push(qualityLine);
  }
  const detail = inlineParts.length > 0 ? inlineParts.join(" · ") : null;
  const tooltip = offlineFallback ? undefined : formatStatusTooltip(model, t, now);
  const dotClass = offlineFallback ? "bg-warn" : DOT_CLASS[health];
  // Avoid noisy live-region announcements during interstitial loading states.
  const liveRole = !offlineFallback && health === "loading" ? undefined : "status";

  if (variant === "inline") {
    return (
      <p className={cn("flex min-w-0 items-center gap-2", className)} title={tooltip}>
        <span aria-hidden="true" className={cn("h-1.5 w-1.5 shrink-0 rounded-full", dotClass)} />
        <span role={liveRole} className={healthTextClass(health, offlineFallback)}>
          {label}
        </span>
        {detail && <span className="truncate">· {detail}</span>}
      </p>
    );
  }

  const visibleIssues = quality?.issues.slice(0, MAX_VISIBLE_QUALITY_ISSUES) ?? [];

  return (
    <section aria-label={t("status.title")} className={cn("text-xs", className)}>
      <p className="mb-1.5 text-[11px] font-medium text-muted-foreground">{t("status.title")}</p>
      <p className={cn("flex items-center gap-2 text-foreground", healthTextClass(health, offlineFallback))} role={liveRole}>
        <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", dotClass)} aria-hidden="true" />
        {label}
      </p>
      {offlineFallback && detail && (
        <p className="mt-1.5 text-[11px] text-muted-foreground">{detail}</p>
      )}
      {!offlineFallback && now !== null && feeds.length > 0 && (
        <ul className="mt-2 space-y-1 text-[11px] text-muted-foreground">
          {feeds.map((feed) => (
            <li key={feed.code} className={cn(feed.down ? "text-destructive" : feed.stale && "text-warn")}>
              <span title={feed.lastSuccess ? formatMarketDate(feed.lastSuccess, "dateTime") : undefined}>
                {formatFeedLine(feed, source, t, now)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {!offlineFallback && qualityLine && (
        <div className="mt-2 border-t border-border/50 pt-1.5 text-[11px] text-muted-foreground">
          <p className={cn(quality?.fail ? "text-destructive" : quality?.warn ? "text-warn" : undefined)}>{qualityLine}</p>
          {visibleIssues.length > 0 && (
            <ul className="mt-1 space-y-0.5 text-[10px]">
              {visibleIssues.map((issue) => (
                <li
                  key={`${issue.checkName}:${issue.subject ?? ""}`}
                  className={cn("truncate", issue.status === "fail" ? "text-destructive" : "text-warn")}
                >
                  {issue.subject ? `${issue.checkName} (${issue.subject})` : issue.checkName}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
