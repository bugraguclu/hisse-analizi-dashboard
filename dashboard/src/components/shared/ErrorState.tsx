"use client";

import { AlertCircle, Inbox, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";

function RetryButton({ onRetry }: { onRetry: () => void }) {
  const { t } = useLocale();
  return (
    <Button variant="outline" size="sm" onClick={onRetry} className="mt-1">
      <RefreshCw className="size-3" aria-hidden="true" />
      {t("common.retry")}
    </Button>
  );
}

/** Failed request. `message` defaults to a localized "could not load data". */
export function ErrorState({
  message,
  onRetry,
  compact = false,
  className,
}: {
  message?: string;
  onRetry?: () => void;
  /** Smaller padding for use inside cards/rows. */
  compact?: boolean;
  className?: string;
}) {
  const { t } = useLocale();
  return (
    <div
      role="alert"
      // Stands in for the content: a card in a layout slot keeps its size while it shows.
      data-transient=""
      className={cn("flex flex-col items-center justify-center gap-2 px-4 text-center", compact ? "py-6" : "py-10", className)}
    >
      <span className="inline-flex items-center gap-1.5 text-ui text-foreground">
        <AlertCircle className="h-4 w-4 shrink-0 text-destructive" aria-hidden="true" />
        {message ?? t("common.dataLoadError")}
      </span>
      {onRetry && <RetryButton onRetry={onRetry} />}
    </div>
  );
}

/** Successful request without data. `message` defaults to a localized "no data found". */
export function EmptyState({
  message,
  onRetry,
  compact = false,
  className,
}: {
  message?: string;
  onRetry?: () => void;
  compact?: boolean;
  className?: string;
}) {
  const { t } = useLocale();
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 px-4 text-center text-muted-foreground",
        compact ? "py-6" : "py-10",
        className,
      )}
    >
      <span className="inline-flex items-center gap-1.5 text-ui">
        <Inbox className="h-4 w-4 shrink-0 opacity-70" aria-hidden="true" />
        {message ?? t("common.noData")}
      </span>
      {onRetry && <RetryButton onRetry={onRetry} />}
    </div>
  );
}
