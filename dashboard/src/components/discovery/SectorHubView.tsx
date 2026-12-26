"use client";

import { useMemo, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Search, X } from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Breadcrumbs } from "@/components/shared/Breadcrumbs";
import { ErrorState } from "@/components/shared/ErrorState";
import { foldText, sectorStats } from "@/components/tarama/model";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { allCanonicalSectorKeys, sectorPageHref } from "@/lib/discovery";
import { EMPTY_VALUE, formatCompact, formatNumber, formatPercent } from "@/lib/format";
import type { Locale } from "@/lib/i18n";
import { useViewMemory } from "@/hooks/use-view-memory";
import { useLocale } from "@/lib/locale-context";
import { STALE_TIME } from "@/lib/queryClient";
import { sectorLabel } from "@/lib/sectors";
import { cn } from "@/lib/utils";
import { HUB_CELL, HUB_HEAD, HUB_ROW_HEAD, HubLinks, HubRowLink } from "./hub-ui";
import { nextSort, sortSectors, type SectorSort, type SectorSortKey } from "./sector-sort";

const COPY: Record<
  Locale,
  {
    sortBy: string;
    asc: string;
    desc: string;
    companyCount: (n: number) => string;
    title: string;
    lead: string;
    searchPlaceholder: string;
    searchLabel: string;
    clear: string;
    pe: string;
    pb: string;
    roe: string;
    browseIndices: string;
    empty: string;
    sector: string;
    companies: string;
    marketCap: string;
    medianNote: string;
  }
> = {
  tr: {
    sortBy: "Sırala",
    asc: "artan",
    desc: "azalan",
    companyCount: (n) => `${n} şirket`,
    title: "KAP Sektörleri",
    lead: "Borsadaki şirketler KAP sektörlerine göre. Sütun başlığına tıklayarak sıralayabilirsiniz.",
    searchPlaceholder: "Sektör ara",
    searchLabel: "Sektör ara",
    clear: "Temizle",
    pe: "F/K",
    pb: "PD/DD",
    roe: "ROE",
    browseIndices: "BIST Endeksleri",
    empty: "Aramanızla eşleşen sektör bulunamadı.",
    sector: "Sektör",
    companies: "Şirket",
    marketCap: "Piyasa değeri (TL)",
    medianNote: "F/K, PD/DD ve ROE sektör medyanıdır; en az 3 şirketin verisi yoksa gösterilmez.",
  },
  en: {
    sortBy: "Sort by",
    asc: "ascending",
    desc: "descending",
    companyCount: (n) => (n === 1 ? "1 company" : `${n} companies`),
    title: "KAP Sectors",
    lead: "Listed companies grouped by KAP sector. Select a column heading to sort.",
    searchPlaceholder: "Search sectors",
    searchLabel: "Search sectors",
    clear: "Clear",
    pe: "P/E",
    pb: "P/B",
    roe: "ROE",
    browseIndices: "BIST Indices",
    empty: "No sectors match your search.",
    sector: "Sector",
    companies: "Companies",
    marketCap: "Market cap (TRY)",
    medianNote: "P/E, P/B and ROE are sector medians; hidden when fewer than 3 companies have data.",
  },
  fr: {
    sortBy: "Trier par",
    asc: "croissant",
    desc: "décroissant",
    companyCount: (n) => (n === 1 ? "1 société" : `${n} sociétés`),
    title: "Secteurs KAP",
    lead: "Les sociétés cotées par secteur KAP. Cliquez sur un en-tête pour trier.",
    searchPlaceholder: "Rechercher un secteur",
    searchLabel: "Rechercher un secteur",
    clear: "Effacer",
    pe: "PER",
    pb: "C/VC",
    roe: "ROE",
    browseIndices: "Indices BIST",
    empty: "Aucun secteur ne correspond.",
    sector: "Secteur",
    companies: "Sociétés",
    marketCap: "Capitalisation (TRY)",
    medianNote: "PER, C/VC et ROE sont des médianes sectorielles, masquées sous 3 sociétés avec données.",
  },
};

export function SectorHubView() {
  const { locale, t } = useLocale();
  const copy = COPY[locale];
  const [query, setQuery] = useViewMemory("sektor:query", "");
  const [sort, setSort] = useViewMemory<SectorSort>("sektor:sort", { key: "cap", dir: "desc" });
  const searchRef = useRef<HTMLInputElement>(null);

  const universeQ = useQuery({
    queryKey: ["screenerUniverse"],
    queryFn: ({ signal }) => api.screenerUniverse(signal),
    staleTime: STALE_TIME.market,
  });

  const rows = universeQ.data?.rows;

  const statsMap = useMemo(() => (rows ? sectorStats(rows) : null), [rows]);

  const capBySector = useMemo(() => {
    const sums = new Map<string, number>();
    for (const row of rows ?? []) {
      if (!row.kap_sector || !row.market_cap || !Number.isFinite(row.market_cap)) continue;
      sums.set(row.kap_sector, (sums.get(row.kap_sector) ?? 0) + row.market_cap);
    }
    return sums;
  }, [rows]);

  const sectors = useMemo(() => {
    const needle = foldText(query.trim());
    const matching = allCanonicalSectorKeys().filter(
      (key) =>
        !needle ||
        foldText(sectorLabel(key, locale)).includes(needle) ||
        foldText(sectorLabel(key, "tr")).includes(needle) ||
        key.includes(needle),
    );
    const list = matching.map((key) => {
      const stat = statsMap?.get(key);
      return {
        key,
        label: sectorLabel(key, locale),
        size: stat?.size ?? null,
        cap: capBySector.get(key) ?? null,
        pe: stat?.medians.pe ?? null,
        pb: stat?.medians.pb ?? null,
        roe: stat?.medians.roe ?? null,
      };
    });
    return sortSectors(list, sort, locale);
  }, [capBySector, locale, query, sort, statsMap]);

  const columns: ReadonlyArray<{ key: SectorSortKey; label: string; className?: string }> = [
    { key: "label", label: copy.sector },
    { key: "size", label: copy.companies, className: "hidden sm:table-cell" },
    { key: "cap", label: copy.marketCap, className: "hidden md:table-cell" },
    { key: "pe", label: copy.pe },
    { key: "pb", label: copy.pb },
    { key: "roe", label: copy.roe, className: "pr-4" },
  ];
  const cell = (value: string) => (universeQ.isPending ? <Skeleton as="span" className="inline-block h-3 w-12" /> : value);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="space-y-4">
        <Breadcrumbs
          items={[
            { label: t("nav.dashboard"), href: "/" },
            { label: t("nav.sectors"), href: "/sektor" },
          ]}
        />
        <PageHeader
          title={copy.title}
          description={copy.lead}
          className="[&_h1]:font-display [&_h1]:font-normal"
          actions={<HubLinks links={[{ href: "/endeks", label: copy.browseIndices }]} />}
        />
      </div>

      <div className="relative w-full sm:w-72">
        <Search aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
        <input
          ref={searchRef}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={copy.searchPlaceholder}
          aria-label={copy.searchLabel}
          className="h-9 w-full rounded-md border border-input bg-card pl-8 pr-8 text-base text-foreground outline-none transition-colors placeholder:text-muted-foreground focus:border-ring sm:text-ui pointer-coarse:h-11 pointer-coarse:pr-11 [&::-webkit-search-cancel-button]:hidden"
        />
        {query && (
          <Button
            variant="ghost"
            size="icon-xs"
            touch="area"
            onClick={() => {
              setQuery("");
              searchRef.current?.focus();
            }}
            aria-label={copy.clear}
            className="absolute right-1.5 top-1/2 -translate-y-1/2"
          >
            <X aria-hidden="true" />
          </Button>
        )}
      </div>

      {universeQ.isError && !rows ? <ErrorState compact error={universeQ.error} onRetry={() => void universeQ.refetch()} /> : null}

      {sectors.length === 0 ? (
        <div className="card-surface p-8 text-center text-sm text-muted-foreground">{copy.empty}</div>
      ) : (
        <div className="space-y-2">
          {/* Phones hide the company and market value columns, so their order is picked here. */}
          <label className="flex items-center gap-2 text-xs text-muted-foreground md:hidden">
            <span className="shrink-0">{copy.sortBy}</span>
            <select
              value={`${sort.key}:${sort.dir}`}
              onChange={(event) => {
                const [key, dir] = event.target.value.split(":") as [SectorSort["key"], SectorSort["dir"]];
                setSort({ key, dir });
              }}
              className="h-9 min-w-0 flex-1 rounded-md border border-input bg-card px-2 text-base text-foreground outline-none focus:border-ring sm:text-ui pointer-coarse:h-11"
            >
              {columns.flatMap((column) =>
                (column.key === "label" ? (["asc", "desc"] as const) : (["desc", "asc"] as const)).map((dir) => (
                  <option key={`${column.key}:${dir}`} value={`${column.key}:${dir}`}>
                    {column.label} ({dir === "asc" ? copy.asc : copy.desc})
                  </option>
                )),
              )}
            </select>
          </label>
          <div className="card-surface overflow-x-auto overflow-y-hidden scrollbar-thin">
            <table className="w-full text-xs">
              <caption className="sr-only">{copy.title}</caption>
              <thead>
                <tr>
                  {columns.map((column) => {
                    const active = sort.key === column.key;
                    const Arrow = sort.dir === "asc" ? ArrowUp : ArrowDown;
                    return (
                      <th
                        key={column.key}
                        scope="col"
                        aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}
                        className={cn(HUB_HEAD, column.key === "label" && "pl-4 text-left", column.className)}
                      >
                        <Button
                          variant="sort"
                          onClick={() => setSort((current) => nextSort(current, column.key))}
                          // Phones: a 44px wide "F/K" would push the sector names onto more lines.
                          className={cn("pointer-coarse:min-w-0", column.key !== "label" && "justify-end")}
                        >
                          {column.label}
                          {active ? <Arrow aria-hidden="true" /> : null}
                        </Button>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {sectors.map((sector) => (
                  <tr key={sector.key} className="group relative border-b border-border/60 transition-colors last:border-b-0 hover:bg-muted/40">
                    <th scope="row" className={HUB_ROW_HEAD}>
                      <HubRowLink href={sectorPageHref(sector.key)}>{sector.label}</HubRowLink>
                      {sector.size !== null ? (
                        <span className="mt-0.5 block text-2xs text-muted-foreground md:hidden">
                          <span className="sm:hidden">{copy.companyCount(sector.size)} · </span>
                          {sector.cap ? `${formatCompact(sector.cap)} ₺` : EMPTY_VALUE}
                        </span>
                      ) : null}
                    </th>
                    <td className={cn(HUB_CELL, "hidden sm:table-cell")}>{cell(sector.size === null ? EMPTY_VALUE : String(sector.size))}</td>
                    <td className={cn(HUB_CELL, "hidden md:table-cell")}>{cell(formatCompact(sector.cap))}</td>
                    <td className={HUB_CELL}>{cell(formatNumber(sector.pe))}</td>
                    <td className={HUB_CELL}>{cell(formatNumber(sector.pb))}</td>
                    <td className={cn(HUB_CELL, "pr-4")}>{cell(formatPercent(sector.roe, 1))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-2xs text-muted-foreground">{copy.medianNote}</p>
        </div>
      )}
    </div>
  );
}
