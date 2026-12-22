"use client";

import { useMemo, useState, type ReactNode } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { useNow } from "@/hooks/use-now";
import { NewsList, type NewsListLabels } from "@/components/news/NewsList";
import { isNotFoundError, useTickerNews } from "./hooks";
import { useStockI18n, type StockKey } from "./i18n";
import { useShellIdentity } from "./identity-context";
import { usePanel } from "@/components/workspace/panel";
import { SectionCard, SectionEmpty, SectionError, Segmented } from "./ui";

const WINDOWS: Array<{ hours: number; label: StockKey }> = [
  { hours: 48, label: "news.window48h" },
  { hours: 168, label: "news.window7d" },
  { hours: 720, label: "news.window30d" },
];

/** A week by default: 48 hours is often empty (weekends, mid caps), which left a blank card beside the KAP list. */
const DEFAULT_HOURS = 168;
/** Same length as the KAP card beside it; the rest opens on request. */
const VISIBLE_ITEMS = 10;

/** Row-shaped placeholder: two title lines and a meta line per article. */
function NewsSkeleton() {
  const { t } = useStockI18n();
  return (
    <div role="status" className="divide-y divide-border skeleton-rows">
      <span className="sr-only">{t("state.loading")}</span>
      {[88, 70, 80, 64, 76].map((width, i) => (
        <div key={i} aria-hidden className="space-y-2 px-4 py-3.5">
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3" style={{ width: `${width}%` }} />
          <Skeleton className="h-2.5 w-36" />
        </div>
      ))}
    </div>
  );
}

/** The list's wording in the stock page's dictionary. */
export function useNewsLabels(): NewsListLabels {
  const { t } = useStockI18n();
  return useMemo(
    () => ({
      today: t("news.today"),
      yesterday: t("news.yesterday"),
      opensInNewTab: t("common.opensInNewTab"),
      moreSources: (count) => t("news.moreSources", { count }),
      moreSourcesLabel: (count) => t("news.moreSourcesLabel", { count }),
    }),
    [t],
  );
}

/** Google News stories about the company, grouped by day. */
export function NewsCard({ ticker }: { ticker: string }) {
  const { t } = useStockI18n();
  const now = useNow();
  const labels = useNewsLabels();
  const identity = useShellIdentity();
  const [hours, setHours] = useState(DEFAULT_HOURS);
  const [expanded, setExpanded] = useState(false);
  // In a layout slot the whole list is there to scroll, so a taller card simply shows more of it.
  const { fill } = usePanel();
  const tracked = identity.status === "found" ? identity.identity.tracked : identity.status === "unknown";
  const newsQ = useTickerNews(ticker, hours, tracked);
  const windowLabel = t(WINDOWS.find((w) => w.hours === hours)?.label ?? "news.window48h");

  let body: ReactNode;
  if (!tracked && identity.status !== "loading") {
    body = <SectionEmpty message={t("news.notTracked")} />;
  } else if (newsQ.isPending) {
    body = <NewsSkeleton />;
  } else if (newsQ.isError) {
    body = isNotFoundError(newsQ.error) ? (
      <SectionEmpty message={t("news.notTracked")} />
    ) : (
      <SectionError error={newsQ.error} onRetry={() => void newsQ.refetch()} />
    );
  } else if (newsQ.data.length === 0) {
    body = (
      <SectionEmpty
        message={t("news.empty", { window: windowLabel })}
        hint={hours < 720 ? t("news.emptyHint") : undefined}
      />
    );
  } else {
    const items = expanded || fill ? newsQ.data : newsQ.data.slice(0, VISIBLE_ITEMS);
    body = (
      <>
        <NewsList items={items} now={now} labels={labels} hideTicker={ticker} />
        {!fill && newsQ.data.length > VISIBLE_ITEMS ? (
          <div className="border-t border-border px-4 py-2.5">
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setExpanded((v) => !v)}
              className="inline-flex items-center rounded-sm text-[11px] font-semibold text-primary motion-press-subtle hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring pointer-coarse:min-h-11"
            >
              {expanded ? t("common.showLess") : t("common.showAllCount", { count: newsQ.data.length })}
            </button>
          </div>
        ) : null}
      </>
    );
  }

  return (
    <SectionCard
      title={t("news.title")}
      actions={
        tracked || identity.status === "loading" ? (
          <Segmented
            label={t("news.windowLabel")}
            value={hours}
            onChange={(value) => {
              setHours(value);
              setExpanded(false);
            }}
            size="xs"
            options={WINDOWS.map((w) => ({ value: w.hours, label: t(w.label) }))}
          />
        ) : null
      }
      footer={t("news.footer")}
      bodyClassName="p-0"
    >
      {body}
    </SectionCard>
  );
}
