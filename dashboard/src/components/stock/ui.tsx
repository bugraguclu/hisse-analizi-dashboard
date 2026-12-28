"use client";

import { useId, type ReactNode } from "react";
import { SegmentBar } from "@/components/charts/mini";
import { PANEL_CONTENT, TRANSIENT, usePanel, usePanelBody } from "@/components/workspace/panel";
import { EmptyState, ErrorState } from "@/components/shared/ErrorState";
import { Button } from "@/components/ui/button";
import { CARD_NOTE, CardHeader } from "@/components/ui/card";
import { SegmentedControl, type SegmentedOption } from "@/components/ui/segmented-control";
import { Skeleton } from "@/components/ui/skeleton";
import { WaitNote } from "@/components/ui/wait-note";
import { isApiError } from "@/lib/api";
import { TREND_PILL_CLASS } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SectionHeadingLevel, useSectionHeadingLevel } from "./heading-level";
import { useStockI18n, type StockKey } from "./i18n";
import { signalTone } from "./parsers";
import type { SignalLevel } from "./types";

// ---------------------------------------------------------------------------
// Section chrome
// ---------------------------------------------------------------------------

export { SectionHeadingLevel };

/**
 * The flat panel every stock-page section uses: a text-only title row (actions
 * sit on the right and wrap under the title when the card is narrow), a body that
 * is a size container (children can use `@sm:` / `@md:` / `@lg:` …) and an
 * optional footnote. The body grows, so cards stretched to a shared row height
 * keep their footers on the same line.
 *
 * In a layout slot (see Workspace) the card is as tall as the slot. Its content
 * scrolls with the footnote after it, so a short card shows content rather than
 * small print, and the slot stops growing where the content ends. `stretch` is
 * for content that takes whatever height there is (a chart) instead.
 */
export function SectionCard({
  title,
  actions,
  footer,
  children,
  className,
  bodyClassName,
  stretch = false,
}: {
  title: ReactNode;
  /** @deprecated Section titles are text-only; the icon is no longer rendered. */
  icon?: ReactNode;
  actions?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  stretch?: boolean;
}) {
  const headingId = useId();
  const headingLevel = useSectionHeadingLevel();
  const { fill } = usePanel();
  const bodyRef = usePanelBody();
  const scrolls = fill && !stretch;
  const note = footer ? (
    <footer
      className={cn(
        CARD_NOTE,
        scrolls && "mt-auto",
        // A short chart card gives the small print's room to the plot.
        fill && stretch && "slot-short:hidden",
      )}
    >
      {footer}
    </footer>
  ) : null;
  return (
    <section aria-labelledby={headingId} className={cn("card-surface flex min-w-0 flex-col overflow-hidden", fill && "min-h-0", className)}>
      <CardHeader id={headingId} title={title} actions={actions} level={headingLevel} />
      <div
        ref={stretch ? undefined : bodyRef}
        className={cn("flex min-w-0 grow flex-col", fill && "min-h-0 basis-0", scrolls && "scroll-edge overflow-x-hidden overflow-y-auto scrollbar-thin")}
      >
        <div {...PANEL_CONTENT} className={cn("flex min-w-0 flex-col", scrolls ? "min-h-full shrink-0" : "min-h-0 grow")}>
          <div className={cn("@container min-w-0 p-4", scrolls ? "shrink-0" : "min-h-0 grow", bodyClassName)}>{children}</div>
          {scrolls ? note : null}
        </div>
      </div>
      {scrolls ? null : note}
    </section>
  );
}

/**
 * For a list of ruled rows in a layout slot: a wide card sets the rows in two
 * columns, without rules, instead of stretching each row across the card.
 */
export const SPLIT_ROWS = "@3xl:grid @3xl:grid-cols-2 @3xl:gap-x-10 @3xl:[&>li]:border-t-0 @3xl:[&>li]:py-2!";

/**
 * Single-choice picker for card headers: the design-system SegmentedControl
 * (radiogroup with arrow-key navigation).
 */
export function Segmented<T extends string | number>({
  label,
  value,
  options,
  onChange,
  size = "sm",
  variant = "pill",
  className,
}: {
  label: string;
  value: T;
  options: ReadonlyArray<SegmentedOption<T>>;
  onChange: (value: T) => void;
  size?: "xs" | "sm" | "md";
  variant?: "pill" | "underline";
  className?: string;
}) {
  return (
    <SegmentedControl
      label={label}
      value={value}
      options={options}
      onChange={onChange}
      size={size}
      variant={variant}
      className={className}
    />
  );
}

// ---------------------------------------------------------------------------
// Loading / error / empty states
// ---------------------------------------------------------------------------

/** Label widths (%) of the skeleton rows — varied so the placeholder reads like a list, not a block. */
const SKELETON_LABEL_WIDTHS = [46, 62, 38, 56, 42, 58, 50];

/** Loading placeholder shaped like the label / value rows most sections render. */
export function SectionSkeleton({ rows = 4, className }: { rows?: number; className?: string }) {
  const { t } = useStockI18n();
  return (
    <div {...TRANSIENT} className={cn("relative space-y-3.5 py-1 skeleton-rows", className)} role="status" aria-live="polite">
      {/* First, so it does not add a gap under the last row. */}
      <WaitNote />
      <span className="sr-only">{t("state.loading")}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} aria-hidden className="flex items-center justify-between gap-6">
          <Skeleton className="h-3" style={{ width: `${SKELETON_LABEL_WIDTHS[i % SKELETON_LABEL_WIDTHS.length]}%` }} />
          <Skeleton className="h-3 w-14 shrink-0" />
        </div>
      ))}
    </div>
  );
}

function errorKey(error: unknown): StockKey {
  if (isApiError(error)) {
    if (error.code === "timeout") return "error.timeout";
    if (error.status === null) return "error.network";
    if (error.status === 429) return "error.rateLimited";
    if (error.status === 503) return "error.unavailable";
    if (error.status >= 500) return "error.upstream";
  }
  return "error.generic";
}

export function SectionError({
  error,
  message,
  onRetry,
  compact = false,
  showDetail = false,
}: {
  error?: unknown;
  message?: string;
  onRetry?: () => void;
  compact?: boolean;
  /** Also show the backend's explanation (e.g. "no KAP page for this company"). */
  showDetail?: boolean;
}) {
  const { t, locale } = useStockI18n();
  // The server's explanation is written in Turkish only.
  const detail = locale === "tr" && showDetail && isApiError(error) && error.explained ? error.detail : null;
  return (
    <ErrorState compact={compact} message={message ?? t(errorKey(error))} detail={detail} onRetry={onRetry} />
  );
}

export function SectionEmpty({ message, hint, compact = false }: { message: string; hint?: ReactNode; compact?: boolean }) {
  return <EmptyState compact={compact} message={message} hint={hint} />;
}

// ---------------------------------------------------------------------------
// Small building blocks
// ---------------------------------------------------------------------------

const SIGNAL_LABEL: Record<SignalLevel, StockKey> = {
  strongBuy: "signal.strongBuy",
  buy: "signal.buy",
  neutral: "signal.neutral",
  sell: "signal.sell",
  strongSell: "signal.strongSell",
};

/** Sideways-scrolling table in a card: edge to edge, and the right edge fades while columns are hidden there. */
export const TABLE_FRAME = "-mx-4";
export const TABLE_SCROLLER = "relative overflow-x-auto overflow-y-hidden scrollbar-thin fb-fade-x";

/** "Tümünü göster (12)" / "Daha az göster" under a shortened list. */
export function ShowAllButton({ expanded, count, onToggle, className }: { expanded: boolean; count: number; onToggle: () => void; className?: string }) {
  const { t } = useStockI18n();
  return (
    <Button variant="link" aria-expanded={expanded} onClick={onToggle} className={cn("text-xs", className)}>
      {expanded ? t("common.showLess") : t("common.showAllCount", { count })}
    </Button>
  );
}

export function useSignalLabel() {
  const { t } = useStockI18n();
  return (level: SignalLevel | null, raw?: string | null) => (level ? t(SIGNAL_LABEL[level]) : raw || t("signal.unknown"));
}

/**
 * Buy/sell badge. Bullish/bearish use the up/down price tokens, a neutral vote the
 * warn tone and an unrecognised upstream value stays muted.
 */
export function SignalBadge({
  level,
  raw,
  size = "sm",
  className,
}: {
  level: SignalLevel | null;
  raw?: string | null;
  size?: "sm" | "md";
  className?: string;
}) {
  const label = useSignalLabel();
  const tone = signalTone(level);
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center whitespace-nowrap rounded-sm font-semibold leading-none",
        size === "sm" ? "h-5 px-1.5 text-2xs" : "h-6 px-2 text-xs",
        level === null ? TREND_PILL_CLASS.flat : tone === "flat" ? "bg-warn/10 text-warn" : TREND_PILL_CLASS[tone],
        className,
      )}
    >
      {label(level, raw)}
    </span>
  );
}

/** Stacked buy / neutral / sell vote bar with counts. */
export function VoteBar({
  buy,
  neutral,
  sell,
  className,
}: {
  buy: number | null;
  neutral: number | null;
  sell: number | null;
  className?: string;
}) {
  const { t } = useStockI18n();
  const b = buy ?? 0;
  const n = neutral ?? 0;
  const s = sell ?? 0;
  const total = b + n + s;
  if (total <= 0) return null;
  return (
    <div className={cn("flex min-w-0 items-center gap-2", className)}>
      <SegmentBar
        segments={[
          { key: "buy", label: t("signal.buy"), value: b, tone: "up" },
          { key: "neutral", label: t("signal.neutral"), value: n, tone: "warn" },
          { key: "sell", label: t("signal.sell"), value: s, tone: "down" },
        ]}
        ariaLabel={t("signal.votes", { buy: b, neutral: n, sell: s })}
        height={6}
        className="min-w-12 flex-1"
      />
      {/* Two digits' room per count, so the bars of a list end on the same line. */}
      <span aria-hidden className="grid shrink-0 grid-cols-[2ch_2ch_2ch] gap-x-1.5 text-right font-mono text-2xs tabular-nums">
        <span className="text-up">{b}</span>
        <span className="text-warn">{n}</span>
        <span className="text-down">{s}</span>
      </span>
    </div>
  );
}

/**
 * Label/value pair for use inside a <dl>. The value sits on the bottom line, so
 * a grid row of stats stays aligned when one label wraps.
 */
export function Stat({
  label,
  value,
  sub,
  pending = false,
  valueClassName,
  wrapLabel = false,
}: {
  label: ReactNode;
  value: ReactNode;
  sub?: ReactNode;
  pending?: boolean;
  valueClassName?: string;
  /** Let a long label wrap onto a second line (between words) instead of truncating. The value
   *  then sits at the bottom of the cell, so a grid row's values stay level when only some labels
   *  wrap. Without it values sit right under their label (a wrapping value never pushes its
   *  neighbours' values away from their labels). */
  wrapLabel?: boolean;
}) {
  return (
    <div className="flex min-w-0 flex-col">
      <dt
        title={typeof label === "string" ? label : undefined}
        className={cn(
          "text-2xs font-medium leading-4 text-muted-foreground",
          wrapLabel ? "line-clamp-2" : "truncate",
        )}
      >
        {label}
      </dt>
      <dd className={cn("truncate pt-1 font-mono text-sm font-medium leading-5 tabular-nums text-foreground", wrapLabel && "mt-auto", valueClassName)}>
        {pending ? <Skeleton className="my-1 h-3 w-16" /> : value}
      </dd>
      {sub ? <dd className="mt-0.5 truncate text-2xs text-muted-foreground">{sub}</dd> : null}
    </div>
  );
}
