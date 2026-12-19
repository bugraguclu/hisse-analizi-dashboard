"use client";

import { Star } from "lucide-react";
import { toast } from "sonner";
import { buttonVariants } from "@/components/ui/button";
import { DEFAULT_WATCHLIST_ID, useWatchlists } from "@/hooks/use-watchlists";
import { cn } from "@/lib/utils";
import { useStockI18n } from "./i18n";

/**
 * "Favorilere ekle" on the stock page: the same favorites list the screener's
 * stars and the home Takip Listesi card use, so a stock can be followed from
 * its own page. Removing offers an undo in the toast.
 */
export function WatchlistToggle({ ticker }: { ticker: string }) {
  const { t } = useStockI18n();
  const { lists, addTicker, removeTicker, undoChange } = useWatchlists();
  const favorites = lists.find((list) => list.id === DEFAULT_WATCHLIST_ID) ?? lists[0];
  if (!favorites) return null;
  const inList = favorites.tickers.includes(ticker);

  const toggle = () => {
    if (inList) {
      const receipt = removeTicker(favorites.id, ticker);
      toast(t("watch.removed", { ticker }), receipt ? { action: { label: t("watch.undo"), onClick: () => undoChange(receipt) } } : undefined);
      return;
    }
    const result = addTicker(favorites.id, ticker);
    if (result === "added") toast.success(t("watch.added", { ticker }));
    else if (result === "full") toast.error(t("watch.full"));
  };

  return (
    <button
      type="button"
      onClick={toggle}
      aria-pressed={inList}
      aria-label={t(inList ? "watch.removeLabel" : "watch.addLabel", { ticker })}
      title={t(inList ? "watch.removeLabel" : "watch.addLabel", { ticker })}
      className={cn(buttonVariants({ variant: "outline", size: "sm" }), "pointer-coarse:min-h-11")}
    >
      <Star aria-hidden="true" className={cn(inList && "fill-current")} />
      {t(inList ? "watch.inList" : "watch.add")}
    </button>
  );
}
