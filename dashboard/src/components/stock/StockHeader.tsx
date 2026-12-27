"use client";

import { isFeatureEnabled } from "@/lib/demo";
import type { ReactNode } from "react";
import { Info, Minus, TrendingDown, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useSessionStatus } from "@/components/dashboard/queries";
import { useNow } from "@/hooks/use-now";
import {
  TREND_TEXT_CLASS,
  formatChangePercent,
  formatMarketDate,
  formatPrice,
  formatSigned,
  trendTone,
} from "@/lib/format";
import { AlertQuickAction } from "@/components/alerts/AlertQuickAction";
import { ApiDataMeta } from "@/components/shared/DataMeta";
import { sessionQuoteTime } from "@/lib/market-hours";
import { cn } from "@/lib/utils";
import { useCompanySector, useQuote, useSignals, type IdentityState } from "./hooks";
import { useStockI18n } from "./i18n";
import { PriceChangeCue } from "./PriceChangeCue";
import { SectorLink } from "./sector-ui";
import { ShareButton } from "./ShareButton";
import { InfoPopover } from "@/components/ui/info-popover";
import { SignalBadge, VoteBar } from "./ui";
import { WatchlistToggle } from "./WatchlistToggle";

const TREND_ICON = { up: TrendingUp, down: TrendingDown, flat: Minus } as const;

/** " · " whose leading space is non-breaking, so a wrapped line ends with the dot instead of starting with it. */
const SEPARATOR = " · ";

/** Daily technical summary (TradingView), explicitly labelled as a technical signal, with an explainer. */
function TechnicalSignal({ ticker }: { ticker: string }) {
  const { t } = useStockI18n();
  const signalsQ = useSignals(ticker);
  const summary = signalsQ.data?.summary ?? null;
  // Hold the chip's place while loading so the header does not jump when it arrives.
  if (signalsQ.isPending) return <Skeleton className="h-7 w-52" />;
  if (!summary?.level) return null;
  return (
    <InfoPopover
      label={t("header.signalInfo")}
      triggerClassName="h-7 rounded-md border border-border bg-card px-2.5 text-xs pointer-coarse:min-h-11"
      trigger={
        <>
          <span className="text-muted-foreground">{t("header.technicalSignal")}:</span>
          <SignalBadge level={summary.level} raw={summary.raw} />
          <Info aria-hidden className="h-3.5 w-3.5 text-muted-foreground" />
        </>
      }
    >
      <p className="mb-1.5 text-ui font-semibold text-foreground">{t("header.signalInfoTitle")}</p>
      <p className="mb-3 text-muted-foreground">{t("header.signalInfoBody")}</p>
      <VoteBar buy={summary.buy} neutral={summary.neutral} sell={summary.sell} />
    </InfoPopover>
  );
}

/**
 * Stock masthead: exchange line (with the KAP sector, linking to Hisse Tarama),
 * ticker + company name (serif h1 like every page title) and the daily quote.
 * Phones stack identity → quote → technical signal; from md the quote sits on
 * the right, spanning both rows.
 */
export function StockHeader({ ticker, identity, actions }: { ticker: string; identity: IdentityState; actions?: ReactNode }) {
  const { t } = useStockI18n();
  const { quote, isPending, isError, updatedAt, refetch } = useQuote(ticker);
  const sector = useCompanySector(ticker).data ?? null;
  const market = useSessionStatus();
  const now = useNow();
  const tone = trendTone(quote?.change ?? null);
  const TrendIcon = TREND_ICON[tone];
  // Upstream quote time when available, otherwise when we fetched it; with the date once it is not today.
  // The feed keeps stamping quotes after the session, so the time stops at the closing auction.
  const quoteTime = sessionQuoteTime(quote?.updatedAt ?? (updatedAt || null));
  const quoteIsToday = quoteTime === null || now === null || formatMarketDate(quoteTime, "date") === formatMarketDate(now, "date");
  const quoteTimeLabel = quoteTime !== null ? formatMarketDate(quoteTime, quoteIsToday ? "time" : "dayMonthTime") : null;
  const name = identity.identity?.name;
  const legalName = identity.identity?.legalName;

  return (
    <header className="grid grid-cols-1 gap-x-8 gap-y-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
      <div className="min-w-0 space-y-1">
        <p className="text-xs text-muted-foreground">
          {t("header.exchange")}
          {identity.status === "found" && !identity.identity.tracked ? ` · ${t("header.notTracked")}` : ""}
          {sector ? (
            <>
              {SEPARATOR}
              {t("sector.label")}: <SectorLink sector={sector} />
            </>
          ) : null}
        </p>
        <h1 className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 font-display text-title font-normal leading-tight text-foreground">
          <span>{ticker}</span>
          {name ? (
            <span className="min-w-0 font-sans text-base font-normal leading-snug text-muted-foreground md:text-lg" title={legalName ?? undefined}>
              {name}
            </span>
          ) : identity.status === "loading" ? (
            <Skeleton as="span" className="inline-block h-4 w-36" />
          ) : null}
        </h1>
      </div>

      <div className="min-w-0 md:col-start-2 md:row-span-2 md:row-start-1 md:max-w-[28rem] md:text-right">
        {isPending ? (
          <div role="status" className="flex flex-col gap-2 skeleton-rows md:items-end">
            <span className="sr-only">{t("state.loading")}</span>
            {/* As tall as the quote, so the page below does not move when it arrives. */}
            <Skeleton className="h-7 w-40 md:h-8" />
            <Skeleton className="h-5 w-32" />
            <Skeleton className="mb-1.5 h-3 w-56" />
          </div>
        ) : quote ? (
          <>
            <p className="flex items-baseline gap-1.5 md:justify-end">
              <span className="relative isolate font-mono text-title font-semibold leading-none tabular-nums text-foreground">
                <PriceChangeCue key={ticker} price={quote.last} />
                {formatPrice(quote.last)}
              </span>
              <span className="text-sm text-muted-foreground">TL</span>
            </p>
            <p className={cn("mt-2 flex flex-wrap items-center gap-x-1.5 font-mono text-sm font-medium tabular-nums md:justify-end", TREND_TEXT_CLASS[tone])}>
              <TrendIcon aria-hidden className="h-4 w-4 shrink-0" />
              <span>{formatSigned(quote.change)}</span>
              <span>
                ({formatChangePercent(quote.changePct)})
              </span>
              <span className="font-sans text-xs font-normal text-muted-foreground">{t(quoteIsToday ? "header.today" : "header.lastSession")}</span>
            </p>
            {/* Chunks never break inside; lines break after a "·" (the space before it is non-breaking). */}
            <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
              {/* The market strip shows the session status from sm up. */}
              {market ? (
                <span className="sm:hidden">
                  <span className="whitespace-nowrap">{market.isOpen ? t("header.sessionOpen") : t("header.sessionClosed")}</span>
                  {SEPARATOR}
                </span>
              ) : null}
              <span className="whitespace-nowrap">
                {t("header.prevClose")}: <span className="font-mono tabular-nums text-foreground">{formatPrice(quote.prevClose)}</span>
              </span>
              {quoteTimeLabel ? (
                <>
                  {SEPARATOR}
                  <span className="whitespace-nowrap">{t("header.updatedAt", { time: quoteTimeLabel })}</span>
                </>
              ) : null}
            </p>
            <ApiDataMeta path={`/market/snapshot?symbols=${ticker}`} />
            <p className="sr-only" aria-live="polite" aria-atomic="true">
              {t(quoteIsToday ? "header.liveQuote" : "header.liveQuoteLast", {
                price: formatPrice(quote.last),
                change: formatSigned(quote.change),
                percent: formatChangePercent(quote.changePct),
              })}
            </p>
          </>
        ) : isError ? (
          <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground md:justify-end">
            <span>{t("header.quoteUnavailable")}</span>
            <Button variant="outline" size="sm" onClick={refetch}>
              {t("state.retry")}
            </Button>
          </div>
        ) : null}
      </div>

      <div className="flex min-h-7 flex-wrap items-center gap-2 md:col-start-1 md:row-start-2">
        <TechnicalSignal ticker={ticker} />
        <WatchlistToggle ticker={ticker} />
        {isFeatureEnabled("pushNotifications") ? <AlertQuickAction ticker={ticker} currentPrice={quote?.last ?? null} currentChange={quote?.changePct ?? null} /> : null}
        <ShareButton ticker={ticker} />
        {actions}
      </div>
    </header>
  );
}
