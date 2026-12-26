"use client";

import { useState, type ReactNode } from "react";
import { Popover } from "@base-ui/react/popover";
import { ChevronDown } from "lucide-react";
import { POPUP_CLASS } from "@/components/charts/controls";
import { TickerSearch } from "@/components/shared/TickerSearch";
import { normalizeTicker } from "@/components/stock/ticker";
import { cn } from "@/lib/utils";
import { useWidgetI18n } from "./i18n";

/** A button showing a stock symbol that opens the stock search to pick another. */
export function TickerPicker({
  value,
  onChange,
  label,
  children,
  className,
}: {
  value: string;
  onChange: (ticker: string) => void;
  /** Accessible name of the button ("Change the page's stock"). */
  label: string;
  /** Optional text before the symbol. */
  children?: ReactNode;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { t } = useWidgetI18n();

  return (
    <Popover.Root
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setError(null);
      }}
    >
      <Popover.Trigger
        aria-label={`${label}: ${value}`}
        className={cn(
          "inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-card px-2.5 text-[13px] text-foreground transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring data-[popup-open]:bg-muted",
          className,
        )}
      >
        {children}
        <span className="font-mono font-semibold">{value}</span>
        <ChevronDown aria-hidden className="size-3.5 text-muted-foreground" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner side="bottom" align="start" sideOffset={6} collisionPadding={12} className="z-[95]">
          <Popover.Popup aria-label={label} className={cn(POPUP_CLASS, "w-[min(22rem,calc(100vw-2rem))] p-2")}>
            <TickerSearch
              variant="overlay"
              autoFocus
              onSelect={(ticker) => {
                // Only a symbol that can never be a BIST ticker (backend `validate_ticker` rule)
                // is rejected here. The screener universe (`/market/companies/all`) is not used
                // as a gate: it is a snapshot that can miss tickers present in the DB, and it
                // loads lazily, so gating on it either wrongly rejected real stocks or was
                // silently skipped on a fast pick. Unknown-but-valid symbols are accepted and
                // the widget shows its own empty/not-found state.
                const norm = normalizeTicker(ticker);
                if (!norm) {
                  setError(t("ticker.notFound", { ticker: ticker.trim().toUpperCase() }));
                  // TickerSearch invokes onClose before onSelect in overlay mode; keep the popover open so the error is visible.
                  setOpen(true);
                  return;
                }
                setError(null);
                onChange(norm);
                setOpen(false);
              }}
              onClose={() => {
                setError(null);
                setOpen(false);
              }}
            />
            {error ? (
              <p role="alert" className="mt-2 text-center text-xs font-medium text-destructive">
                {error}
              </p>
            ) : null}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
