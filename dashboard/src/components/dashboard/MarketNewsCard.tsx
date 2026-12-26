"use client";

import { useId, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useLocale } from "@/lib/locale-context";
import { STALE_TIME } from "@/lib/queryClient";
import { EmptyState, ErrorState } from "@/components/shared/ErrorState";
import { NewsList, type NewsListLabels } from "@/components/news/NewsList";
import { parseNews } from "@/components/news/model";
import { useNow } from "@/hooks/use-now";
import { usePanel } from "@/components/workspace/panel";
import { CardBody, CardHeading, DashboardCard, RowSkeleton } from "./ui";

/** Stories shown in the card's default place; in a layout slot the whole day is there to scroll. */
const MAX_ITEMS = 8;
const HOURS = 24;

/** Press coverage of every tracked company over the last day, copies of a story folded together. */
export function MarketNewsCard({ className }: { className?: string }) {
  const headingId = useId();
  const { t } = useLocale();
  const now = useNow();
  const { fill } = usePanel();
  const newsQ = useQuery({
    queryKey: ["news", "latest", HOURS],
    queryFn: () => api.latestNews(HOURS),
    select: parseNews,
    staleTime: STALE_TIME.events,
    refetchInterval: 5 * 60_000,
  });
  const labels = useMemo<NewsListLabels>(
    () => ({
      today: t("news.today"),
      yesterday: t("news.yesterday"),
      opensInNewTab: t("news.opensInNewTab"),
      moreSources: (count) => t(count === 1 ? "news.moreSource" : "news.moreSources", { count }),
      moreSourcesLabel: (count) => t("news.moreSourcesLabel", { count }),
    }),
    [t],
  );
  const items = newsQ.data ?? [];
  const shown = fill ? items : items.slice(0, MAX_ITEMS);

  let body: React.ReactNode;
  if (newsQ.isPending) body = <RowSkeleton rows={4} />;
  else if (newsQ.isLoadingError) body = <ErrorState compact message={t("dashboard.newsLoadError")} onRetry={() => void newsQ.refetch()} />;
  else if (shown.length === 0) body = <EmptyState compact message={t("dashboard.newsEmpty")} />;
  else body = <NewsList items={shown} now={now} labels={labels} />;

  return (
    <DashboardCard labelledBy={headingId} className={className} entranceOrder={4}>
      <CardHeading id={headingId} title={t("dashboard.companyNews")} />
      <CardBody pending={newsQ.isPending} reveal={shown.length > 0}>
        {body}
        {shown.length > 0 ? (
          <p className="border-t border-border px-4 py-2 text-[11px] leading-relaxed text-muted-foreground">{t("dashboard.newsSource")}</p>
        ) : null}
      </CardBody>
    </DashboardCard>
  );
}
