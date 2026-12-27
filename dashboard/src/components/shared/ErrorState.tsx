"use client";

import { useCallback, type ReactNode } from "react";
import { AlertCircle, Inbox, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { isApiError } from "@/lib/api";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";

function RetryButton({ onRetry }: { onRetry: () => void }) {
  const { t } = useLocale();
  return (
    <Button variant="outline" size="sm" onClick={onRetry} className="mt-1">
      <RefreshCw aria-hidden="true" />
      {t("common.retry")}
    </Button>
  );
}

/**
 * Why a request failed, in the user's language. ApiError messages are technical (they hold the
 * API path) and Turkish only, so nothing but this should reach the screen.
 */
export function useErrorText(): (error: unknown, fallback?: string) => string {
  const { t } = useLocale();
  return useCallback(
    (error, fallback) => {
      if (isApiError(error)) {
        if (error.code === "network") return t("common.errorNetwork");
        if (error.code === "timeout") return t("common.errorTimeout");
        if (error.status === 429) return t("common.errorBusy");
      }
      return fallback ?? t("common.dataLoadError");
    },
    [t],
  );
}

/** One line over data that is still on screen but could not be refreshed. */
export function StaleNotice({
  error,
  message,
  onRetry,
  className,
}: {
  error: unknown;
  /** Replaces "showing the last data received" when there is none to show. */
  message?: string;
  onRetry: () => void;
  className?: string;
}) {
  const { t } = useLocale();
  const errorText = useErrorText();
  return (
    <p role="status" className={cn("flex flex-wrap items-center gap-x-1.5 text-xs text-warn", className)}>
      <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
      {message ?? `${errorText(error, t("common.refreshFailed"))} ${t("common.showingLast")}`}
      <Button variant="text" touch="area" onClick={onRetry}>
        {t("common.retry")}
      </Button>
    </p>
  );
}

/** Failed request. `message` defaults to a localized "could not load data". */
export function ErrorState({
  message,
  error,
  detail,
  onRetry,
  compact = false,
  className,
}: {
  message?: string;
  /** A second line, e.g. the server's own explanation. */
  detail?: string | null;
  /** The failed request; says "no connection" or "too slow" instead of the general message. */
  error?: unknown;
  onRetry?: () => void;
  /** Smaller padding for use inside cards/rows. */
  compact?: boolean;
  className?: string;
}) {
  const errorText = useErrorText();
  return (
    <div
      role="alert"
      // Stands in for the content: a card in a layout slot keeps its size while it shows.
      data-transient=""
      className={cn("flex flex-col items-center justify-center gap-2 px-4 text-center", compact ? "py-6" : "py-10", className)}
    >
      <span className="inline-flex max-w-full items-start gap-1.5 text-ui leading-5 text-foreground">
        <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
        <span className="min-w-0 [overflow-wrap:anywhere]">{errorText(error, message)}</span>
      </span>
      {detail ? <p className="max-w-md break-words text-xs text-muted-foreground">{detail}</p> : null}
      {onRetry && <RetryButton onRetry={onRetry} />}
    </div>
  );
}

/** Successful request without data. `message` defaults to a localized "no data found". */
export function EmptyState({
  message,
  hint,
  onRetry,
  compact = false,
  className,
}: {
  message?: string;
  /** What to do about it, on a second line. */
  hint?: ReactNode;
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
      <span className="inline-flex items-start gap-1.5 text-ui leading-5">
        <Inbox className="mt-0.5 size-4 shrink-0 opacity-70" aria-hidden="true" />
        {message ?? t("common.noData")}
      </span>
      {hint ? <div className="max-w-sm text-xs">{hint}</div> : null}
      {onRetry && <RetryButton onRetry={onRetry} />}
    </div>
  );
}
