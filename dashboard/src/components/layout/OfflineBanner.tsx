"use client";

import { useMemo } from "react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, WifiOff } from "lucide-react";
import { useIsDisconnected, useOfflineSummary } from "@/hooks/use-network-status";
import { useNow } from "@/hooks/use-now";
import { formatMarketDate } from "@/lib/format";
import { evaluateOfflineFreshness } from "@/lib/local-store/offline-cache";
import { useLocale } from "@/lib/locale-context";
import { Button } from "@/components/ui/button";
import { useShell } from "./shell-context";

/**
 * Calm status strip shown only while offline or when the market API is
 * unreachable. Surfaces the cached snapshot date, BIST delay context, and quick
 * actions to inspect the offline summary or retry.
 */
export function OfflineBanner() {
  const disconnected = useIsDisconnected();
  const offlineSummary = useOfflineSummary();
  const now = useNow();
  const { t } = useLocale();
  const { openWorkspaceManager } = useShell();
  const queryClient = useQueryClient();
  const retrying = useIsFetching() > 0;

  const freshness = useMemo(
    () => (now !== null ? evaluateOfflineFreshness(offlineSummary, now, !disconnected) : null),
    [offlineSummary, now, disconnected],
  );

  if (!disconnected) return null;

  return (
    <div role="status" className="border-b border-warn/30 bg-warn/10 px-4 py-2 text-xs md:px-6">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2 text-foreground">
          <WifiOff className="h-3.5 w-3.5 shrink-0 text-warn" aria-hidden="true" />
          {freshness?.hasData && freshness.savedAt ? (
            <p className="min-w-0 text-pretty">
              <span className="font-medium text-warn">{t("offline.bannerTitle")}</span>
              {" · "}
              <span className="font-mono text-2xs tabular-nums">
                {t("offline.lastSaved", { time: formatMarketDate(freshness.savedAt, "dayMonthTime") })}
              </span>
              <span className="hidden text-muted-foreground sm:inline">
                {" · "}
                {freshness.staleDuringSession ? t("offline.sessionOpenStaleHint") : t("offline.delayNote")}
              </span>
            </p>
          ) : (
            <p className="text-pretty text-warn">{t("offline.bannerNoCache")}</p>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <Button variant="link" touch="area" onClick={() => openWorkspaceManager("offline")}>
            {t("offline.openSummary")}
          </Button>
          <Button
            variant="outline"
            size="xs"
            touch="area"
            disabled={retrying}
            aria-busy={retrying}
            onClick={() => void queryClient.invalidateQueries({ refetchType: "active" })}
          >
            <RefreshCw aria-hidden="true" />
            {retrying ? t("common.retrying") : t("common.retry")}
          </Button>
        </div>
      </div>
    </div>
  );
}
