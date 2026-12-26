"use client";

import { AlertTriangle, Download, Inbox } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Skeleton } from "@/components/ui/skeleton";
import { RowSkeleton } from "@/components/dashboard/ui";
import { ErrorState, StaleNotice } from "@/components/shared/ErrorState";
import { useLocale } from "@/lib/locale-context";
import type { ScreenerUniverseOut } from "@/types";
import { columnLabel, ScreenerTable, type PinnedRow, type TableContext } from "./ScreenerTable";
import { Pagination } from "./Pagination";
import { useTaramaI18n, type TaramaKey } from "./i18n";
import { DEFAULT_STATE, VIEWS, VIEW_COLUMNS, type PageSlice, type Row, type ScreenerState, type SortKey, type ViewKey } from "./model";

const HEADING_ID = "screener-results-heading";

export function ScreenerResults({
  state,
  data,
  status,
  error,
  onRetry,
  isRefreshing,
  slice,
  breadth,
  hasFilters,
  favorites,
  context,
  pinned,
  onView,
  onSort,
  onResetSort,
  onPage,
  onToggleFavorite,
  onClearFilters,
  onExport,
}: {
  state: ScreenerState;
  data: ScreenerUniverseOut | undefined;
  status: "loading" | "error" | "ready";
  /** The last failed request; with data on screen it only failed to refresh. */
  error: unknown;
  onRetry: () => void;
  isRefreshing: boolean;
  slice: PageSlice<Row>;
  breadth: { up: number; down: number; flat: number };
  hasFilters: boolean;
  favorites: ReadonlySet<string>;
  context: TableContext;
  /** The picked sector's medians, pinned above the stocks. */
  pinned?: PinnedRow;
  onView: (view: ViewKey) => void;
  onSort: (key: SortKey) => void;
  onResetSort: () => void;
  onPage: (page: number) => void;
  onToggleFavorite: (ticker: string) => void;
  onClearFilters: () => void;
  onExport: () => void;
}) {
  const { t } = useTaramaI18n();
  const { t: common } = useLocale();
  const columns = VIEW_COLUMNS[state.view];
  const sortHidden = state.sort !== "symbol" && !columns.includes(state.sort);
  const sortChanged = state.sort !== DEFAULT_STATE.sort || state.dir !== DEFAULT_STATE.dir;
  const total = data?.count ?? 0;

  let summary: string | null = null;
  if (status === "ready") {
    const count = hasFilters ? t("results.count", { shown: slice.total, total }) : t("results.countAll", { total });
    summary = slice.total > 0 ? `${count} · ${t("results.breadth", breadth)}` : count;
  }

  return (
    <section aria-labelledby={HEADING_ID} className="card-surface min-w-0 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div className="min-w-0">
          <h2 id={HEADING_ID} className="text-ui font-semibold text-foreground">
            {t("results.title")}
          </h2>
          <p className="mt-0.5 min-h-4 text-2xs text-muted-foreground" aria-live="polite">
            {summary}
            {status === "loading" && (
              <>
                <span className="sr-only">{common("common.loading")}</span>
                <Skeleton as="span" className="inline-block h-3 w-40 origin-left align-middle" />
              </>
            )}
            {isRefreshing && status === "ready" && <span className="ml-2">{t("results.refreshing")}</span>}
          </p>
        </div>
        <div className="flex max-w-full flex-wrap items-center gap-2">
          {hasFilters && slice.total > 0 ? (
            <Button variant="ghost" size="sm" onClick={onClearFilters}>
              {t("filters.clearAll")}
            </Button>
          ) : null}
          <SegmentedControl<ViewKey>
            label={t("view.label")}
            value={state.view}
            onChange={onView}
            options={VIEWS.map((view) => ({ value: view, label: t(`view.${view}` as TaramaKey) }))}
          />
          <Button
            variant="outline"
            size="sm"
            onClick={onExport}
            disabled={status !== "ready" || slice.total === 0}
            title={t("results.exportTitle")}
          >
            <Download aria-hidden="true" />
            {t("results.export")}
          </Button>
        </div>
      </div>

      {error && status === "ready" ? <StaleNotice error={error} onRetry={onRetry} className="border-b border-border px-4 py-2" /> : null}

      {data?.warnings.map((warning) =>
        warning === "analyst" || warning === "indices" || warning === "sectors" ? (
          <p key={warning} className="flex items-start gap-2 border-b border-border bg-surface px-4 py-2 text-xs text-warn">
            <AlertTriangle className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            {t(warning === "analyst" ? "warn.analyst" : warning === "indices" ? "warn.indices" : "warn.sectors")}
          </p>
        ) : null,
      )}

      {sortHidden && status === "ready" && (
        <p className="flex flex-wrap items-center gap-x-2 border-b border-border px-4 py-2 text-xs text-muted-foreground">
          {t("results.sortedBy", {
            column: columnLabel(state.sort, t),
            direction: t(state.dir === "asc" ? "results.asc" : "results.desc"),
          })}
          {sortChanged && (
            <Button variant="link" onClick={onResetSort}>
              {t("results.resetSort")}
            </Button>
          )}
        </p>
      )}

      {status === "loading" ? (
        <RowSkeleton rows={10} />
      ) : status === "error" ? (
        <ErrorState message={t("error.load")} error={error} onRetry={onRetry} />
      ) : slice.total === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 px-4 py-12 text-center">
          <Inbox className="h-6 w-6 text-muted-foreground/60" aria-hidden="true" />
          <p className="text-ui font-medium text-foreground">{t("results.empty")}</p>
          <p className="text-xs text-muted-foreground">{t("results.emptyHint")}</p>
          {hasFilters && (
            <Button variant="outline" size="sm" onClick={onClearFilters} className="mt-1">
              {t("filters.clearAll")}
            </Button>
          )}
        </div>
      ) : (
        <>
          <ScreenerTable
            rows={slice.rows}
            columns={columns}
            sort={state.sort}
            dir={state.dir}
            onSort={onSort}
            favorites={favorites}
            onToggleFavorite={onToggleFavorite}
            context={context}
            pinned={pinned}
          />
          <Pagination slice={slice} onPage={onPage} />
        </>
      )}
    </section>
  );
}
