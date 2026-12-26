"use client";

import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { PageHeader } from "@/components/layout/PageHeader";
import { Breadcrumbs } from "@/components/shared/Breadcrumbs";
import { ErrorState } from "@/components/shared/ErrorState";
import { Skeleton } from "@/components/ui/skeleton";
import { useLiveRefetchInterval } from "@/hooks/use-market-status";
import { api } from "@/lib/api";
import {
  computeGroupMetrics,
  DISCOVERY_INDICES,
  INDEX_GROUP_LABELS,
  indexPageHref,
  type DiscoveryGroupMetrics,
  type IndexGroup,
} from "@/lib/discovery";
import { EMPTY_VALUE, formatChangePercent, formatNumber, TREND_TEXT_CLASS, trendTone } from "@/lib/format";
import type { Locale } from "@/lib/i18n";
import { useLocale } from "@/lib/locale-context";
import { STALE_TIME } from "@/lib/queryClient";
import { cn } from "@/lib/utils";
import { HUB_CELL, HUB_HEAD, HUB_ROW_HEAD, HubLinks, HubRowLink } from "./hub-ui";

const GROUPS: readonly IndexGroup[] = ["headline", "sector", "thematic"];
const CODES = DISCOVERY_INDICES.map((item) => item.code);

const COPY: Record<
  Locale,
  {
    companyDataError: string;
    breadthShort: (up: number, down: number) => string;
    title: string;
    lead: string;
    index: string;
    last: string;
    change: string;
    breadth: string;
    medianPe: string;
    companies: string;
    browseSectors: string;
    openScreener: string;
  }
> = {
  tr: {
    companyDataError: "Endekslerdeki şirketlerin verileri yüklenemedi",
    breadthShort: (up, down) => `${up} yükselen, ${down} düşen`,
    title: "BIST Endeksleri",
    lead: "Endekslerin son değeri, günlük değişimi ve içindeki şirketlerin durumu.",
    index: "Endeks",
    last: "Son",
    change: "Günlük",
    breadth: "Yükselen / düşen",
    medianPe: "Medyan F/K",
    companies: "Şirket",
    browseSectors: "KAP Sektörleri",
    openScreener: "Hisse Tarama",
  },
  en: {
    companyDataError: "Could not load the data of the companies in the indices",
    breadthShort: (up, down) => `${up} up, ${down} down`,
    title: "BIST Indices",
    lead: "Latest level, daily change and how the companies in each index are doing.",
    index: "Index",
    last: "Last",
    change: "Day",
    breadth: "Up / down",
    medianPe: "Median P/E",
    companies: "Companies",
    browseSectors: "KAP Sectors",
    openScreener: "Stock Screener",
  },
  fr: {
    companyDataError: "Impossible de charger les données des sociétés des indices",
    breadthShort: (up, down) => `${up} en hausse, ${down} en baisse`,
    title: "Indices BIST",
    lead: "Dernier niveau, variation du jour et situation des sociétés de chaque indice.",
    index: "Indice",
    last: "Dernier",
    change: "Jour",
    breadth: "Hausses / baisses",
    medianPe: "PER médian",
    companies: "Sociétés",
    browseSectors: "Secteurs KAP",
    openScreener: "Filtrage",
  },
};

export function IndexHubView() {
  const { locale, t } = useLocale();
  const copy = COPY[locale];
  const refetchInterval = useLiveRefetchInterval(60_000);
  const quotesQ = useQuery({
    queryKey: ["indexHubQuotes"],
    queryFn: ({ signal }) => api.snapshot(CODES, signal),
    staleTime: STALE_TIME.market,
    refetchInterval,
  });
  const universeQ = useQuery({
    queryKey: ["screenerUniverse"],
    queryFn: ({ signal }) => api.screenerUniverse(signal),
    staleTime: STALE_TIME.market,
  });

  const rows = universeQ.data?.rows;
  const metricsByCode = useMemo(() => {
    const map = new Map<string, DiscoveryGroupMetrics>();
    if (rows) for (const code of CODES) map.set(code, computeGroupMetrics(rows.filter((row) => row.indices?.includes(code))));
    return map;
  }, [rows]);

  const pendingCell = <Skeleton as="span" className="inline-block h-3 w-14" />;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="space-y-4">
        <Breadcrumbs
          items={[
            { label: t("nav.dashboard"), href: "/" },
            { label: t("nav.indices"), href: "/endeks" },
          ]}
        />
        <PageHeader
          title={copy.title}
          description={copy.lead}
          className="[&_h1]:font-display [&_h1]:font-normal"
          actions={
            <HubLinks
              links={[
                { href: "/sektor", label: copy.browseSectors },
                { href: "/tarama", label: copy.openScreener },
              ]}
            />
          }
        />
      </div>

      {quotesQ.isError && !quotesQ.data ? (
        <ErrorState compact error={quotesQ.error} onRetry={() => void quotesQ.refetch()} />
      ) : null}

      {universeQ.isError && !universeQ.data ? (
        <ErrorState compact message={copy.companyDataError} onRetry={() => void universeQ.refetch()} />
      ) : null}

      <div className="card-surface overflow-x-auto overflow-y-hidden scrollbar-thin">
        <table className="w-full text-xs">
          <caption className="sr-only">{copy.title}</caption>
          <thead>
            <tr>
              <th scope="col" className={cn(HUB_HEAD, "pl-4 text-left")}>{copy.index}</th>
              <th scope="col" className={HUB_HEAD}>{copy.last}</th>
              <th scope="col" className={cn(HUB_HEAD, "max-sm:pr-4")}>{copy.change}</th>
              <th scope="col" className={cn(HUB_HEAD, "hidden sm:table-cell")}>{copy.breadth}</th>
              <th scope="col" className={cn(HUB_HEAD, "hidden md:table-cell")}>{copy.medianPe}</th>
              <th scope="col" className={cn(HUB_HEAD, "hidden pr-4 sm:table-cell")}>{copy.companies}</th>
            </tr>
          </thead>
          {GROUPS.map((group) => (
            <tbody key={group}>
              <tr>
                <th colSpan={6} scope="rowgroup" className="border-b border-border bg-surface px-4 py-1.5 text-left text-2xs font-semibold text-foreground">
                  {INDEX_GROUP_LABELS[group][locale]}
                </th>
              </tr>
              {DISCOVERY_INDICES.filter((item) => item.group === group).map((item) => {
                const quote = quotesQ.data?.snapshot?.[item.code];
                const last = quote?.last_price ?? null;
                const change = quote?.change_percent ?? null;
                const metrics = metricsByCode.get(item.code);
                const known = metrics && metrics.count > 0 ? metrics : null;
                return (
                  <tr key={item.slug} className="group relative border-b border-border/60 transition-colors last:border-b-0 hover:bg-row-hover">
                    <th scope="row" className={HUB_ROW_HEAD}>
                      <HubRowLink href={indexPageHref(item.slug)}>{item.name[locale]}</HubRowLink>
                      <span className="block font-mono text-2xs text-muted-foreground">
                        {item.code}
                        {known ? (
                          <span className="font-sans sm:hidden">
                            {" · "}
                            {copy.breadthShort(known.breadth.up, known.breadth.down)}
                          </span>
                        ) : null}
                      </span>
                    </th>
                    <td className={HUB_CELL}>{quotesQ.isPending ? pendingCell : last ? formatNumber(last) : EMPTY_VALUE}</td>
                    <td className={cn(HUB_CELL, "max-sm:pr-4", TREND_TEXT_CLASS[trendTone(change)])}>
                      {quotesQ.isPending ? pendingCell : formatChangePercent(change)}
                    </td>
                    <td className={cn(HUB_CELL, "hidden sm:table-cell")}>
                      {universeQ.isPending ? (
                        pendingCell
                      ) : known ? (
                        <>
                          <span className="text-up">{known.breadth.up}</span>
                          <span className="text-muted-foreground"> / </span>
                          <span className="text-down">{known.breadth.down}</span>
                        </>
                      ) : (
                        EMPTY_VALUE
                      )}
                    </td>
                    <td className={cn(HUB_CELL, "hidden md:table-cell")}>{universeQ.isPending ? pendingCell : formatNumber(known?.medians.pe)}</td>
                    <td className={cn(HUB_CELL, "hidden pr-4 sm:table-cell")}>{universeQ.isPending ? pendingCell : (known?.count ?? EMPTY_VALUE)}</td>
                  </tr>
                );
              })}
            </tbody>
          ))}
        </table>
      </div>
    </div>
  );
}
