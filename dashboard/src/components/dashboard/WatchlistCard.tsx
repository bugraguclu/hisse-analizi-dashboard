"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Archive, Plus, Trash2, WifiOff, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useLocale } from "@/lib/locale-context";
import { formatMarketDate, formatNumber } from "@/lib/format";
import { buildOfflineWatchlistSnapshot } from "@/lib/local-store/offline-cache";
import { STALE_TIME } from "@/lib/queryClient";
import { cn } from "@/lib/utils";
import { useShell } from "@/components/layout/shell-context";
import { TickerSearch } from "@/components/shared/TickerSearch";
import { ErrorState } from "@/components/shared/ErrorState";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useLiveRefetchInterval } from "@/hooks/use-market-status";
import { useIsDisconnected, useOfflineSummary } from "@/hooks/use-network-status";
import { DEFAULT_WATCHLIST_ID, MAX_LISTS, MAX_TICKERS, useWatchlists, useWatchlistsUnsaved, type Watchlist, type WatchlistUndoReceipt } from "@/hooks/use-watchlists";
import { useCompanies } from "./queries";
import { CardBody, CardHeading, ChangePill, DashboardCard } from "./ui";

const NAME_INPUT =
  "h-8 w-full min-w-0 rounded-md border border-input bg-card px-2.5 text-base text-foreground outline-none placeholder:text-muted-foreground focus:border-foreground/40 focus:ring-2 focus:ring-ring/25 md:text-xs pointer-coarse:min-h-11";

export function WatchlistCard({ className }: { className?: string }) {
  const headingId = useId();
  const { t } = useLocale();
  const { openWorkspaceManager } = useShell();
  const { lists, createList, renameList, deleteList, addTicker, removeTicker, undoChange } = useWatchlists();
  const unsaved = useWatchlistsUnsaved();
  const disconnected = useIsDisconnected();
  const offlineSummary = useOfflineSummary();
  const [selectedId, setSelectedId] = useState<string>(DEFAULT_WATCHLIST_ID);
  const [editing, setEditing] = useState(false);
  const [newListName, setNewListName] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const tabsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = tabsRef.current;
    if (!el) return;
    if (typeof CSS !== "undefined" && CSS.supports("animation-timeline", "scroll()")) {
      el.removeAttribute("data-fade-start");
      el.removeAttribute("data-fade-end");
      return;
    }
    const update = () => {
      const maxScroll = el.scrollWidth - el.clientWidth;
      if (maxScroll <= 2) {
        el.dataset.fadeStart = "false";
        el.dataset.fadeEnd = "false";
        return;
      }
      const left = Math.abs(el.scrollLeft);
      el.dataset.fadeStart = left > 4 ? "true" : "false";
      el.dataset.fadeEnd = maxScroll - left > 4 ? "true" : "false";
    };
    update();
    el.addEventListener("scroll", update, { passive: true });
    if (typeof ResizeObserver === "undefined") {
      return () => el.removeEventListener("scroll", update);
    }
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => {
      el.removeEventListener("scroll", update);
      observer.disconnect();
    };
  }, [lists.length]);

  const activeList: Watchlist = lists.find((l) => l.id === selectedId) ?? lists[0];
  const tickers = activeList.tickers;
  const listLabel = (list: Watchlist) => list.name || t("watchlist.favorites");

  const refetchInterval = useLiveRefetchInterval(60_000);
  const snapshotQ = useQuery({
    queryKey: ["snapshot", [...tickers].sort().join(",")],
    queryFn: ({ signal }) => api.snapshot(tickers, signal),
    enabled: tickers.length > 0,
    staleTime: STALE_TIME.live,
    refetchInterval,
    placeholderData: (previous) => previous,
  });
  const companiesQ = useCompanies();
  const offlineWatchlist = useMemo(
    () => buildOfflineWatchlistSnapshot(offlineSummary, tickers),
    [offlineSummary, tickers],
  );
  const usingOfflineCache = !snapshotQ.data && (snapshotQ.isError || disconnected) && offlineWatchlist !== null;
  const effectiveSnapshot = snapshotQ.data ?? (usingOfflineCache ? offlineWatchlist.snapshot : undefined);
  const names = useMemo(() => {
    const live = companiesQ.data;
    if (live && live.length > 0) return new Map(live.map((c) => [c.ticker, c.display_name]));
    return new Map((offlineSummary?.companies?.items ?? []).map((c) => [c.ticker, c.display_name]));
  }, [companiesQ.data, offlineSummary]);

  function handleCreate() {
    const id = createList(newListName);
    if (!id && lists.length >= MAX_LISTS) setNotice(t("watchlist.tooManyLists", { max: MAX_LISTS }));
    if (id) {
      setNotice(null);
      setSelectedId(id);
      setNewListName("");
    }
  }

  function handleAdd(ticker: string) {
    const result = addTicker(activeList.id, ticker);
    setNotice(
      result === "duplicate"
        ? t("watchlist.alreadyInList", { ticker })
        : result === "full"
          ? t("watchlist.full", { max: MAX_TICKERS })
          : result === "added"
            ? t("watchlist.added", { ticker })
            : null,
    );
  }

  function offerUndo(message: string, receipt: WatchlistUndoReceipt | null, onRestored?: () => void) {
    if (!receipt) return;
    toast(message, {
      action: {
        label: t("watchlist.undo"),
        onClick: () => {
          const outcome = undoChange(receipt);
          if (outcome === "undone") {
            onRestored?.();
            toast.success(t("watchlist.undone"));
          } else if (outcome === "expired") {
            toast.warning(t("watchlist.undoExpired"));
          } else {
            toast.warning(t("watchlist.undoConflict"));
          }
        },
      },
    });
  }

  function handleRemoveTicker(listId: string, ticker: string) {
    const receipt = removeTicker(listId, ticker);
    offerUndo(t("watchlist.tickerRemoved", { ticker }), receipt);
  }

  function handleDelete() {
    if (lists.length <= 1) return;
    const deletedId = activeList.id;
    const deletedName = listLabel(activeList);
    const receipt = deleteList(deletedId);
    if (!receipt) return;
    setSelectedId(lists.find((l) => l.id !== deletedId)?.id ?? DEFAULT_WATCHLIST_ID);
    offerUndo(t("watchlist.listDeleted", { name: deletedName }), receipt, () => setSelectedId(deletedId));
  }

  return (
    // overflow-visible: the add-stock search dropdown must not be clipped by the card.
    <DashboardCard labelledBy={headingId} className={cn("overflow-visible", className)} entranceOrder={1}>
      <CardHeading
        id={headingId}
        title={t("dashboard.watchlist")}
        action={
          <div className="flex items-center gap-3">
            <Button
              variant="link"
              size="sm"
              onClick={() => {
                setEditing((value) => !value);
                setNotice(null);
              }}
              aria-expanded={editing}
            >
              {editing ? t("watchlist.done") : t("watchlist.editLists")}
            </Button>
          </div>
        }
      />

      {lists.length > 1 && (
        <div ref={tabsRef} role="group" aria-label={t("watchlist.lists")} className="flex shrink-0 items-center gap-4 overflow-x-auto overflow-y-hidden border-b border-border px-4 scrollbar-none scroll-fade-x">
          {lists.map((list) => (
            <Button
              key={list.id}
              variant="tab"
              onClick={() => setSelectedId(list.id)}
              aria-pressed={list.id === activeList.id}
              className="px-0"
            >
              {listLabel(list)}
            </Button>
          ))}
        </div>
      )}

      {editing && (
        <div className="shrink-0 space-y-3 border-b border-border bg-surface/60 px-4 py-3">
          <div>
            <p className="mb-1.5 text-2xs text-muted-foreground">{t("watchlist.addHint")}</p>
            <TickerSearch onSelect={handleAdd} />
            {notice && (
              <p role="status" className="mt-1.5 text-2xs text-foreground">
                {notice}
              </p>
            )}
          </div>
          <div>
            <label htmlFor={`${headingId}-name`} className="mb-1.5 block text-2xs text-muted-foreground">
              {t("watchlist.renameLabel")}
            </label>
            <input
              // Remount per list: the field shows the picked list's own name.
              key={activeList.id}
              id={`${headingId}-name`}
              type="text"
              defaultValue={activeList.name}
              placeholder={listLabel(activeList)}
              maxLength={40}
              autoComplete="off"
              onBlur={(event) => {
                renameList(activeList.id, event.target.value);
                if (!event.target.value.trim()) event.target.value = activeList.name;
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") event.currentTarget.blur();
              }}
              className={NAME_INPUT}
            />
          </div>
          <form
            className="flex gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              handleCreate();
            }}
          >
            <input
              type="text"
              value={newListName}
              onChange={(event) => setNewListName(event.target.value)}
              placeholder={t("watchlist.listName")}
              aria-label={t("watchlist.listName")}
              maxLength={40}
              className={cn(NAME_INPUT, "flex-1")}
            />
            <Button type="submit" disabled={!newListName.trim()}>
              <Plus aria-hidden="true" />
              {t("watchlist.newList")}
            </Button>
          </form>
          <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
            {lists.length > 1 ? (
              <Button variant="danger" size="xs" onClick={handleDelete} className="-ml-1 max-w-full">
                <Trash2 aria-hidden="true" />
                <span className="truncate">
                  {t("watchlist.deleteList")}: {listLabel(activeList)}
                </span>
              </Button>
            ) : (
              <span />
            )}
            <Button variant="ghost" size="xs" aria-haspopup="dialog" onClick={() => openWorkspaceManager("backup")}>
              <Archive aria-hidden="true" />
              {t("offline.backupShortcut")}
            </Button>
          </div>
        </div>
      )}

      {unsaved && (
        <p role="alert" className="border-b border-border px-4 py-2 text-2xs text-warn">
          {t("watchlist.unsaved")}
        </p>
      )}

      <CardBody>
        {tickers.length === 0 ? (
          <div className="flex flex-col items-center gap-3 px-4 py-8 text-center text-xs text-muted-foreground">
            <p>{t("watchlist.emptyList")}</p>
            {!editing && (
              <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
                <Plus aria-hidden="true" />
                {t("watchlist.addStock")}
              </Button>
            )}
          </div>
        ) : (
          <>
            {usingOfflineCache && offlineWatchlist && (
              <div role="status" className="flex items-center justify-between gap-2 border-b border-border bg-warn/10 px-4 py-1.5 text-2xs text-warn">
                <span className="inline-flex items-center gap-1.5">
                  <WifiOff className="h-3 w-3 shrink-0" aria-hidden="true" />
                  {t("offline.cachedBadge", { time: formatMarketDate(offlineWatchlist.newestSavedAt, "dayMonthTime") })}
                </span>
                <span className="hidden text-2xs text-muted-foreground sm:inline">{t("offline.delayNote")}</span>
              </div>
            )}
            {snapshotQ.isError && !effectiveSnapshot && (
              <ErrorState compact message={t("watchlist.quoteError")} onRetry={() => void snapshotQ.refetch()} />
            )}
            {/* A wide card lists the stocks in two columns instead of stretching each row. */}
            <ul className="slot-wide:grid slot-wide:grid-cols-2 slot-wide:gap-x-6 skeleton-rows" aria-busy={snapshotQ.isFetching && !usingOfflineCache}>
              {tickers.map((ticker) => {
                const quote = effectiveSnapshot?.snapshot[ticker];
                const loading = !quote && !usingOfflineCache && (snapshotQ.isPending || snapshotQ.isPlaceholderData);
                return (
                  <li
                    key={ticker}
                    className="flex items-center gap-3 border-b border-border px-4 py-2.5 transition-colors last:border-b-0 hover:bg-muted/40 slot-wide:last:border-b"
                  >
                    <Link
                      href={`/hisse/${ticker}`}
                      className="min-w-0 flex-1 rounded-md focus-visible:outline-2 focus-visible:outline-ring pointer-coarse:flex pointer-coarse:min-h-11 pointer-coarse:flex-col pointer-coarse:justify-center"
                    >
                      <span className="block font-mono text-ui font-semibold text-foreground">{ticker}</span>
                      {names.get(ticker) && <span className="block truncate text-2xs text-muted-foreground">{names.get(ticker)}</span>}
                    </Link>
                    {loading ? (
                      <span className="flex h-8 w-28 shrink-0 flex-col items-end justify-center gap-1" aria-hidden="true">
                        <span className="flex items-center gap-2">
                          <Skeleton as="span" className="h-3.5 w-12 origin-right" />
                          <Skeleton as="span" className="h-4 w-12 origin-right" />
                        </span>
                        <Skeleton as="span" className="h-2.5 w-20 origin-right bg-skeleton/70" />
                      </span>
                    ) : (
                      <span className="flex flex-col items-end gap-0.5 text-right">
                        <span className="flex items-center gap-2">
                          <span className="font-mono text-ui font-medium tabular-nums text-foreground">{formatNumber(quote?.last_price)}</span>
                          <ChangePill value={quote?.change_percent} />
                        </span>
                        {quote?.day_low != null && quote?.day_high != null && (
                          <span className="font-mono text-2xs tabular-nums text-muted-foreground" title={t("watchlist.dayRange")}>
                            {formatNumber(quote.day_low)} – {formatNumber(quote.day_high)}
                          </span>
                        )}
                      </span>
                    )}
                    {editing && (
                      <Button
                        variant="ghost"
                        size="icon-xs"
                        onClick={() => handleRemoveTicker(activeList.id, ticker)}
                        aria-label={t("watchlist.remove", { ticker })}
                        className="hover:bg-destructive/10 hover:text-destructive"
                      >
                        <X aria-hidden="true" />
                      </Button>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </CardBody>
    </DashboardCard>
  );
}
