"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useTaramaI18n } from "./i18n";
import { pageList, type PageSlice } from "./model";

/** Rows per page are picked in the filter bar's SIRALA menu. */
export function Pagination({ slice, onPage }: { slice: PageSlice<unknown>; onPage: (page: number) => void }) {
  const { t } = useTaramaI18n();
  const { page, pageCount, from, to, total } = slice;

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <span className="text-xs tabular-nums text-muted-foreground">{t("results.range", { from, to, total })}</span>

      {pageCount > 1 && (
        <nav aria-label={t("results.pagination")} className="flex items-center gap-1">
          <Button variant="outline" size="icon-sm" onClick={() => onPage(page - 1)} disabled={page <= 1} aria-label={t("results.prev")}>
            <ChevronLeft aria-hidden="true" />
          </Button>
          {pageList(page, pageCount).map((item, index) =>
            item === "gap" ? (
              <span key={`gap-${index}`} aria-hidden="true" className="px-1 text-xs text-muted-foreground max-sm:hidden">
                …
              </span>
            ) : (
              <Button
                key={item}
                variant="toggle"
                onClick={() => onPage(item)}
                aria-current={item === page ? "page" : undefined}
                aria-label={t("results.goToPage", { page: item })}
                className={cn("min-w-7 px-2 font-mono tabular-nums", item !== page && "max-sm:hidden")}
              >
                {item}
              </Button>
            ),
          )}
          <Button variant="outline" size="icon-sm" onClick={() => onPage(page + 1)} disabled={page >= pageCount} aria-label={t("results.next")}>
            <ChevronRight aria-hidden="true" />
          </Button>
        </nav>
      )}
    </div>
  );
}
