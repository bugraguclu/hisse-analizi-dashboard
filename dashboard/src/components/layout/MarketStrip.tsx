"use client";

import { Fragment, type Ref } from "react";
import Link from "next/link";
import { Pause, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatChangePercent, formatMarketDate, formatNumber, TREND_TEXT_CLASS, trendTone } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import type { MarketPhase } from "@/lib/market-hours";
import type { TranslationKey } from "@/lib/i18n";
import { useMarketStatus } from "@/hooks/use-market-status";
import { useIsDisconnected, useOfflineSummary } from "@/hooks/use-network-status";
import { findQuote, quoteTimeMs, useIndexQuotes } from "@/components/dashboard/queries";
import { formatBp, formatMarketValue } from "@/components/makro/format";
import { marketHref } from "@/components/makro/links";
import { useMarkets } from "@/components/makro/queries";
import type { MarketQuote } from "@/components/makro/types";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { indexByCode, indexPageHref } from "@/lib/discovery";
import { useMarquee, useMarqueePause } from "./use-marquee";

/**
 * Headline BIST indices, in tape order. The home page opens with
 * the BIST 100 chart; the others link to their permanent canonical discovery pages.
 */
const STRIP_INDICES = [
  { symbol: "XU100", opens: "home" },
  { symbol: "XU030", opens: "index" },
  { symbol: "XBANK", opens: "index" },
  { symbol: "XUSIN", opens: "index" },
] as const;

interface TapeInstrument {
  key: string;
  label?: string;
  labelKey?: TranslationKey;
}

/** Live FX and commodities from the macro page's TradingView feed (same query, no extra requests). */
const STRIP_MARKETS: readonly TapeInstrument[] = [
  { key: "usdtry", label: "USD/TRY" },
  { key: "eurtry", label: "EUR/TRY" },
  { key: "gram_gold", labelKey: "shell.tapeGramGold" },
  { key: "xauusd", labelKey: "shell.tapeOunceGold" },
  { key: "brent", labelKey: "shell.tapeBrent" },
];

/** Benchmark Turkish government bond yields from the same feed. */
const STRIP_BONDS: readonly TapeInstrument[] = [
  { key: "tr02y", labelKey: "shell.tapeTr2y" },
  { key: "tr10y", labelKey: "shell.tapeTr10y" },
];

const PAUSE_STORAGE_KEY = "hisse.marketStrip.paused";

const PHASE_HINT: Partial<Record<MarketPhase, TranslationKey>> = {
  preOpen: "market.preOpen",
  afterClose: "market.afterClose",
  weekend: "market.weekend",
  holiday: "market.holiday",
  closure: "market.closure",
  halted: "market.halted",
  noTrading: "market.noTrading",
};

interface TapeEntry {
  id: string;
  label: string;
  pending?: boolean;
  value?: string;
  /** Drives the colour of `changeText`; omitted for yields, whose move is shown neutral. */
  change?: number | null;
  changeText?: string;
  neutral?: boolean;
  /** Where the site shows this figure. */
  href?: string;
  /** The destination brings its target into view itself (the macro page's chart). */
  keepScroll?: boolean;
  title?: string;
}

interface TapeGroup {
  id: string;
  label: string;
  entries: TapeEntry[];
}

function TapeItem({ entry, clone }: { entry: TapeEntry; clone: boolean }) {
  const content = entry.pending ? (
    <>
      <span className="text-muted-foreground">{entry.label}</span>
      <Skeleton as="span" className="inline-block h-3 w-24 translate-y-0.5" />
    </>
  ) : (
    <>
      <span className="text-muted-foreground transition-colors group-hover:text-foreground group-focus-visible:text-foreground">
        {entry.label}
      </span>
      <span className="font-mono font-medium tabular-nums text-foreground">{entry.value}</span>
      <span
        className={cn(
          "font-mono tabular-nums",
          entry.neutral ? "text-muted-foreground" : TREND_TEXT_CLASS[trendTone(entry.change)],
        )}
      >
        {entry.changeText}
      </span>
    </>
  );

  return (
    <li className="flex shrink-0">
      {entry.href && !entry.pending ? (
        <Link
          href={entry.href}
          // A moving tape would otherwise prefetch the link every time it scrolls into view.
          prefetch={false}
          scroll={entry.keepScroll ? false : undefined}
          draggable={false}
          tabIndex={clone ? -1 : undefined}
          title={entry.title}
          // The tape stops under the pointer; the item lights up. The negative margin keeps the
          // padded highlight from moving the tape.
          className="group -mx-1.5 flex items-baseline gap-2 whitespace-nowrap rounded-sm px-1.5 py-1 pointer-coarse:py-2 transition-colors hover:bg-muted focus-visible:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          {content}
        </Link>
      ) : (
        <span className="flex items-baseline gap-2 whitespace-nowrap" title={entry.title}>
          {content}
        </span>
      )}
    </li>
  );
}

/** One full pass of the tape. Clones are hidden from assistive tech and the tab order. */
function TapeCopy({ groups, clone, ref }: { groups: TapeGroup[]; clone: boolean; ref?: Ref<HTMLDivElement> }) {
  return (
    <div
      ref={ref}
      aria-hidden={clone || undefined}
      // Trailing divider + padding: the seam between copies looks like any other group boundary.
      className={cn("flex shrink-0 items-center gap-5", groups.length > 0 && "pr-5")}
    >
      {groups.map((group) => (
        <Fragment key={group.id}>
          <ul aria-label={group.label} className="flex shrink-0 items-center gap-5">
            {group.entries.map((entry) => (
              <TapeItem key={entry.id} entry={entry} clone={clone} />
            ))}
          </ul>
          <span aria-hidden="true" className="h-3.5 w-px shrink-0 bg-border" />
        </Fragment>
      ))}
    </div>
  );
}

/**
 * Market tape under the header: BIST indices, live FX / gold / oil and the
 * benchmark bond yields, scrolling endlessly (drag, swipe, wheel, Tab and a
 * pause button), with the session status fixed on the right. Every item links
 * to where the site shows it.
 */
export function MarketStrip() {
  const { t, locale } = useLocale();
  const quotesQ = useIndexQuotes();
  const marketsQ = useMarkets();
  const disconnected = useIsDisconnected();
  const offlineSummary = useOfflineSummary();
  const [paused, togglePaused] = useMarqueePause(PAUSE_STORAGE_KEY);
  const { viewportRef, trackRef, copyRef, copies } = useMarquee(paused);

  const cachedQuotes = (quotesQ.isError || disconnected) ? offlineSummary?.indices?.quotes : undefined;
  const quotes = quotesQ.data?.quotes ?? cachedQuotes;
  const quotesPending = quotesQ.isPending && !quotes;
  const headline = findQuote(quotes, "XU100");
  const quoteAt = quoteTimeMs(headline);
  const status = useMarketStatus(quoteAt);
  const hintKey = status ? PHASE_HINT[status.phase] : undefined;
  const halted = status?.phase === "halted";
  const resumesAt = status?.halt?.ends_at;
  const statusText = resumesAt
    ? t("market.haltedUntil", { time: formatMarketDate(resumesAt, "time") })
    : t(status?.isOpen ? (status.day?.status === "half" ? "market.openHalfDay" : "dashboard.marketOpen") : (hintKey ?? "dashboard.marketClosed"));

  const groups: TapeGroup[] = [];

  const indexEntries = STRIP_INDICES.flatMap<TapeEntry>(({ symbol, opens }) => {
    const label = indexByCode(symbol)?.name[locale] ?? symbol;
    if (quotesPending) return [{ id: symbol, label, pending: true }];
    const quote = findQuote(quotes, symbol);
    if (!quote) return [];
    return [
      {
        id: symbol,
        label,
        // An index level is never 0 — treat it as missing upstream data.
        value: formatNumber(quote.last !== null && quote.last > 0 ? quote.last : null),
        change: quote.change_percent,
        changeText: formatChangePercent(quote.change_percent),
        href: opens === "home" ? "/" : indexPageHref(symbol),
        title:
          opens === "home"
            ? t("shell.tapeChartAt", { name: label, page: t("nav.dashboard") })
            : t("shell.tapeChartAt", { name: label, page: t("nav.indices") }),
      },
    ];
  });
  if (indexEntries.length > 0) groups.push({ id: "indices", label: t("shell.indices"), entries: indexEntries });

  const cachedInstruments = (marketsQ.isError || disconnected) ? offlineSummary?.macroMarkets?.instruments : undefined;
  const instruments = marketsQ.data?.instruments ?? cachedInstruments;
  const marketsPending = marketsQ.isPending && !instruments;
  const marketEntries = (list: readonly TapeInstrument[], yields: boolean) =>
    list.flatMap<TapeEntry>((instrument) => {
      const label = instrument.labelKey ? t(instrument.labelKey) : (instrument.label ?? instrument.key);
      if (marketsPending) return [{ id: instrument.key, label, pending: true }];
      const quote: MarketQuote | undefined = instruments?.find((item) => item.key === instrument.key);
      if (!quote || typeof quote.last !== "number" || !Number.isFinite(quote.last)) return [];
      const updatedAt = quote.updated_at ?? marketsQ.data?.as_of ?? offlineSummary?.macroMarkets?.asOf;
      const source = t(yields ? "shell.tapeYieldSource" : "shell.tapePriceSource");
      const destination = t("shell.tapeChartAt", { name: label, page: t("nav.macroEconomy") });
      return [
        {
          id: instrument.key,
          label,
          value: formatMarketValue(quote.last, quote.key, quote.unit),
          // Yields move in basis points and carry no good/bad colour (as on /makro).
          change: yields ? quote.change : quote.change_percent,
          changeText: yields ? formatBp(quote.change, locale) : formatChangePercent(quote.change_percent),
          neutral: yields,
          // Opens the markets section with this instrument charted.
          href: marketHref(instrument.key),
          keepScroll: true,
          title: `${destination}\n${
            updatedAt ? `${source}, ${t("shell.tapeUpdated", { time: formatMarketDate(updatedAt, "time") })}` : source
          }`,
        },
      ];
    });
  const fxEntries = marketEntries(STRIP_MARKETS, false);
  if (fxEntries.length > 0) groups.push({ id: "markets", label: t("shell.tapeMarkets"), entries: fxEntries });
  const bondEntries = marketEntries(STRIP_BONDS, true);
  if (bondEntries.length > 0) groups.push({ id: "bonds", label: t("shell.tapeBonds"), entries: bondEntries });

  // Nothing came back and nothing is saved: an empty bar would not say why.
  const failed = groups.length === 0 && (quotesQ.isError || marketsQ.isError);
  const retrying = quotesQ.isFetching || marketsQ.isFetching;

  return (
    <section aria-label={t("shell.tape")} className="border-b border-border bg-card/40 px-4 md:px-6 print:hidden">
      <div className="mx-auto flex h-9 max-w-7xl items-center gap-3.5 text-xs">
        <div
          ref={viewportRef}
          className={cn(
            "relative isolate z-0 min-w-0 flex-1 self-stretch overflow-hidden overscroll-x-contain [contain:layout_paint]",
            "cursor-grab select-none touch-pan-y touch-pinch-zoom [-webkit-touch-callout:none]",
            "data-dragging:cursor-grabbing [&[data-dragging]_*]:cursor-grabbing",
            "[mask-image:linear-gradient(to_right,transparent,#000_2rem,#000_calc(100%-2rem),transparent)]",
          )}
        >
          <div ref={trackRef} className="flex h-full w-max items-center will-change-transform">
            <TapeCopy groups={groups} clone />
            <TapeCopy ref={copyRef} groups={groups} clone={false} />
            {Array.from({ length: copies - 1 }, (_, i) => (
              <TapeCopy key={i} groups={groups} clone />
            ))}
          </div>
        </div>

        {failed ? (
          <p role="status" className="flex min-w-0 items-center gap-2 text-muted-foreground">
            <span className="truncate">{t("shell.tapeFailed")}</span>
            <Button
              variant="text"
              touch="area"
              className="shrink-0"
              disabled={retrying}
              onClick={() => {
                void quotesQ.refetch();
                void marketsQ.refetch();
              }}
            >
              {retrying ? t("common.retrying") : t("common.retry")}
            </Button>
          </p>
        ) : (
          <Button
            variant="ghost"
            size="icon-sm"
            touch="area"
            onClick={togglePaused}
            aria-label={paused ? t("shell.tapePlay") : t("shell.tapePause")}
            title={paused ? t("shell.tapePlay") : t("shell.tapePause")}
            className="z-10"
          >
            {paused ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}
          </Button>
        )}

        {status && (
          <p className="flex shrink-0 items-center gap-2 text-muted-foreground" title={t("dashboard.sessionHours")}>
            <span aria-hidden="true" className={cn("h-1.5 w-1.5 rounded-full", status.isOpen ? "bg-up" : halted ? "bg-warn" : "bg-muted-foreground/60")} />
            {/* A phone has room for one word next to the tape. */}
            <span className={cn("sm:hidden", status.isOpen && "text-foreground")}>{t(status.isOpen ? "shell.openShort" : halted ? "shell.haltedShort" : "shell.closedShort")}</span>
            <span className={cn("hidden sm:inline", (status.isOpen || halted) && "text-foreground")}>{statusText}</span>
          </p>
        )}
      </div>
    </section>
  );
}
