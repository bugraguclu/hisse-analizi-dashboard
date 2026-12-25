"use client";

import { useId, useMemo, useState } from "react";
import { CARD_CHART_HEIGHT, useCardChartHeight } from "@/components/charts/chart-height";
import { ChartAttribution, ChartWorkspace } from "@/components/charts/ChartWorkspace";
import {
  CHART_PERIODS,
  CHART_WARMUP_BARS,
  quoteInSeriesCurrency,
  rangeStats,
  useChartHistory,
  useLiveSeries,
  usePrefetchChartPeriods,
  windowView,
} from "@/components/charts/data";
import { chartPriceFormatter, formatChartChange } from "@/components/charts/format";
import { useChartI18n } from "@/components/charts/i18n";
import { LiveBadge } from "@/components/charts/LiveBadge";
import { ApiDataMeta } from "@/components/shared/DataMeta";
import { useChartPrefs, type ChartPrefs } from "@/components/charts/prefs";
import { formatBarTime } from "@/components/charts/time";
import { requestCurrency, seriesUnit } from "@/components/charts/units";
import { useUnitConversion } from "@/components/charts/use-unit";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { useMarketStatus } from "@/hooks/use-market-status";
import { useIsDisconnected, useOfflineSummary } from "@/hooks/use-network-status";
import { useNow } from "@/hooks/use-now";
import { chartHistoryPath } from "@/lib/api";
import { formatChangePercent, formatMarketDate, formatNumber, formatSigned } from "@/lib/format";
import type { TranslationKey } from "@/lib/i18n";
import { Skeleton } from "@/components/ui/skeleton";
import { useSectionHeadingLevel } from "@/components/stock/heading-level";
import { useLocale } from "@/lib/locale-context";
import { istanbulClock, sessionQuoteTime } from "@/lib/market-hours";
import { cn } from "@/lib/utils";
import { usePanel } from "@/components/workspace/panel";
import type { ChartPeriod, IndexQuote } from "@/types";
import { findQuote, quoteTimeMs, useIndexQuotes } from "./queries";
import { ChangeLine, DashboardCard, StatItem } from "./ui";

const SYMBOL = "XU100";

const PERIOD_LABEL: Record<ChartPeriod, TranslationKey> = {
  "1d": "period.1d",
  "5d": "period.5d",
  "1mo": "period.1mo",
  "3mo": "period.3mo",
  "6mo": "period.6mo",
  ytd: "period.ytd",
  "1y": "period.1y",
  "5y": "period.5y",
  max: "period.max",
};

const PERIOD_DESCRIPTION: Record<ChartPeriod, TranslationKey> = {
  "1d": "index.today",
  "5d": "index.5days",
  "1mo": "index.1month",
  "3mo": "index.3months",
  "6mo": "index.6months",
  ytd: "index.ytd",
  "1y": "index.1year",
  "5y": "index.5years",
  max: "index.allTime",
};

const INDEX_DEFAULTS: ChartPrefs = {
  type: "area",
  volume: false,
  indicators: [],
  scale: "normal",
  events: false,
  extremes: true,
  targets: false,
  watermark: true,
  grid: true,
  magnet: true,
  drawingsHidden: false,
  unit: "TRY",
};
/** The home card stays compact; full screen brings indicators, comparison and drawings along. */
const CARD_FEATURES = { indicators: false, compare: false, drawings: false, events: false };
const FULLSCREEN_FEATURES = { indicators: true, compare: true, drawings: true, events: false };

type LiveQuote = Pick<IndexQuote, "last" | "change" | "change_percent" | "open" | "high" | "low" | "prev_close" | "timestamp">;

/** The indices list is refreshed on its own cadence; the history response embeds a quote too. */
function mergeQuote(primary: IndexQuote | null, embedded: Partial<IndexQuote> | undefined): LiveQuote {
  const pick = <K extends keyof LiveQuote>(key: K): LiveQuote[K] => (primary?.[key] ?? embedded?.[key] ?? null) as LiveQuote[K];
  return {
    last: pick("last"),
    change: pick("change"),
    change_percent: pick("change_percent"),
    open: pick("open"),
    high: pick("high"),
    low: pick("low"),
    prev_close: pick("prev_close"),
    timestamp: pick("timestamp"),
  };
}

export function IndexChartCard({ className }: { className?: string }) {
  const headingId = useId();
  const Heading = useSectionHeadingLevel() === 3 ? "h3" : "h2";
  const plotHeight = useCardChartHeight(CARD_CHART_HEIGHT.index);
  const { t } = useLocale();
  const { fill } = usePanel();
  const { t: tc } = useChartI18n();
  const [period, setPeriod] = useState<ChartPeriod>("1d");
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const [prefs, setPrefs] = useChartPrefs("hisse.chart.index.v2", INDEX_DEFAULTS);
  const { unit: chosenUnit, pending: conversionPending, error: conversionError, retry: retryConversion, convert } = useUnitConversion(prefs.unit, period);
  const currency = requestCurrency(chosenUnit);
  const historyQ = useChartHistory("index", SYMBOL, period, { currency });
  const prefetchPeriods = usePrefetchChartPeriods("index", SYMBOL, currency);
  const quotesQ = useIndexQuotes();
  const disconnected = useIsDisconnected();
  const offlineSummary = useOfflineSummary();
  const now = useNow();

  const history = historyQ.data;
  const cachedIndexQuote = (quotesQ.isError || disconnected) ? findQuote(offlineSummary?.indices?.quotes, SYMBOL) : null;
  const primaryQuote = findQuote(quotesQ.data?.quotes, SYMBOL) ?? cachedIndexQuote;
  const usingCachedIndexQuote = !quotesQ.data && primaryQuote !== null;
  const quote = mergeQuote(primaryQuote, (history?.info ?? undefined) as Partial<IndexQuote> | undefined);
  const quoteTime = quoteTimeMs(quote);
  // The last bar follows the live level, so the chart ends where the header does (in dollars:
  // the level over the latest USD/TRY close; euros, gold and real lira convert after the merge).
  // The quote's other fields stay in lira.
  const liveLevel = quoteInSeriesCurrency(history, quote.last) ?? null;
  const liveSeries = useLiveSeries(history, liveLevel, quoteTime, true);
  const series = useMemo(() => convert(liveSeries), [convert, liveSeries]);
  const shownPeriod = series?.period ?? period;
  const intraday = shownPeriod === "1d";
  const market = useMarketStatus(quoteTime);
  const live = intraday && market?.isOpen === true && !usingCachedIndexQuote;
  // What is on screen decides the unit: a lira stand-in stays lira while the euro rates load.
  const unit = series ? seriesUnit(series) : chosenUnit;
  const lira = unit === "TRY";
  const formatLevel = lira ? formatNumber : chartPriceFormatter(unit);

  // In other units 1D's reference is the previous session's close from the series, not the lira quote's.
  const prevClose = !lira
    ? intraday
      ? (series?.referenceClose ?? null)
      : null
    : typeof quote.prev_close === "number" && quote.prev_close > 0
      ? quote.prev_close
      : null;
  const periodWindow = series && series.bars.length > 0 ? windowView(series) : null;
  const stats = series && periodWindow ? rangeStats(series, periodWindow, intraday ? prevClose : null) : null;
  const baselinePrice = intraday ? (prevClose ?? stats?.base ?? null) : (stats?.base ?? null);
  const baseline =
    baselinePrice !== null ? { price: baselinePrice, label: intraday ? tc("baseline.prevClose") : tc("baseline.periodStart") } : null;

  // Header: live level and daily/period move, or the hovered bar when scrubbing the chart.
  const hovered = hoverIndex !== null && series ? series.bars[hoverIndex] : undefined;
  const level = hovered?.close ?? (lira || unit === "USD" ? liveLevel : null) ?? stats?.last.close ?? null;
  const levelPending = level === null && (quotesQ.isPending || historyQ.isPending);
  // Changes keep the level's decimals (1,877 gr → −0,253).
  const formatChange = (change: number | null | undefined) => (lira || change == null || level === null ? formatSigned(change) : formatChartChange(change, level, unit));
  const headerChange = hovered
    ? baselinePrice !== null
      ? hovered.close - baselinePrice
      : null
    : intraday && lira
      ? (quote.change ?? stats?.change ?? null)
      : (stats?.change ?? null);
  const headerPercent = hovered
    ? baselinePrice
      ? ((hovered.close - baselinePrice) / baselinePrice) * 100
      : null
    : intraday && lira
      ? (quote.change_percent ?? stats?.changePercent ?? null)
      : (stats?.changePercent ?? null);

  // The feed keeps stamping quotes after the close; the displayed time stops at the closing auction.
  const updatedAt = sessionQuoteTime(quoteTime) ?? stats?.last.time ?? null;
  const todayKey = now !== null ? istanbulClock(now).dateKey : null;
  const showsPastSession = intraday && stats !== null && todayKey !== null && istanbulClock(stats.last.time).dateKey !== todayKey;
  const hoverLabel = hovered ? formatBarTime(hovered.time, series?.interval === "intraday" ? "dayMonthTime" : "date") : null;

  const statsPending = historyQ.isPending || (intraday && lira && quotesQ.isPending);
  const statPlaceholder = <Skeleton as="span" className="inline-block h-3 w-16 max-w-full origin-left align-middle" />;
  const statItems: Array<[string, number | null | undefined]> = intraday
    ? [
        [t("index.open"), (lira ? quote.open : null) ?? stats?.first.open],
        [t("index.high"), (lira ? quote.high : null) ?? stats?.high],
        [t("index.low"), (lira ? quote.low : null) ?? stats?.low],
        [t("index.prevClose"), prevClose],
      ]
    : [
        [t("index.periodStart"), stats?.base],
        [shownPeriod === "1y" ? t("index.52wHigh") : t("index.periodHigh"), stats?.high],
        [shownPeriod === "1y" ? t("index.52wLow") : t("index.periodLow"), stats?.low],
      ];

  const periodOptions = CHART_PERIODS.map((value) => ({ value, label: t(PERIOD_LABEL[value]), title: t(PERIOD_DESCRIPTION[value]) }));
  const ariaLabel =
    stats && level !== null
      ? `${t("chart.ariaLabel")}${lira ? "" : ` · ${tc(`unit.long.${unit}`)}`} · ${t(PERIOD_DESCRIPTION[shownPeriod])}: ${formatLevel(stats.first.close)} → ${formatLevel(stats.last.close)} (${formatChangePercent(stats.changePercent)})`
      : t("chart.ariaLabel");
  const unitTag = lira ? null : (
    <span className="text-xs font-medium text-muted-foreground" title={tc(`unit.long.${unit}`)}>
      {tc(`unit.suffix.${unit}`)}
    </span>
  );

  return (
    <DashboardCard labelledBy={headingId} className={className} entranceOrder={0}>
      <div className="shrink-0 px-4 pt-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0" aria-busy={levelPending || undefined}>
            <Heading id={headingId} className="text-[13px] font-semibold text-foreground">
              BIST 100
            </Heading>
            {levelPending ? (
              <div className="mt-1 flex h-9 items-center gap-3" aria-hidden="true">
                <Skeleton className="h-7 w-32 origin-left" />
                <Skeleton className="h-3.5 w-20 origin-left bg-skeleton/70" />
              </div>
            ) : (
              <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1 motion-data-in">
                <span className="font-mono text-3xl font-semibold tracking-tight tabular-nums text-foreground">{level === null ? formatNumber(null) : formatLevel(level)}</span>
                {unitTag}
                <ChangeLine change={headerChange} percent={headerPercent} formatChange={formatChange} />
                <span className="text-xs text-muted-foreground">
                  {hoverLabel ?? (showsPastSession && stats ? formatMarketDate(stats.last.time, "dayMonth") : t(PERIOD_DESCRIPTION[shownPeriod]))}
                </span>
                {live && !hovered ? <LiveBadge label={tc("chart.live")} /> : null}
              </div>
            )}
            {updatedAt !== null && (
              <p className="mt-0.5 text-[11px] text-muted-foreground slot-short:hidden">
                {usingCachedIndexQuote && offlineSummary?.indices?.savedAt
                  ? t("offline.cachedBadge", { time: formatMarketDate(offlineSummary.indices.savedAt, "dayMonthTime") })
                  : t("dashboard.updatedAt", { time: formatMarketDate(updatedAt, "dayMonthTime") })}
              </p>
            )}
          </div>
          {showsPastSession && stats && (
            <span className="rounded-md border border-border px-2 py-0.5 text-[11px] font-medium tabular-nums text-muted-foreground">
              {t("chart.lastSession")} · {formatMarketDate(stats.last.time, "dayMonth")}
            </span>
          )}
        </div>
        <div className="contents" onPointerEnter={prefetchPeriods} onFocusCapture={prefetchPeriods}>
          <SegmentedControl
            label={t("chart.periodSelect")}
            variant="underline"
            size="sm"
            value={period}
            onChange={setPeriod}
            options={periodOptions}
            className="-mx-1 mt-3"
          />
        </div>
      </div>

      <div className={cn("px-4 pt-3", fill && "flex min-h-0 flex-1 flex-col")}>
        <ChartWorkspace
          title="BIST 100"
          symbol={SYMBOL}
          name="BIST 100"
          kind="index"
          ariaLabel={ariaLabel}
          series={series}
          status={{
            pending: historyQ.isPending,
            error: historyQ.isError || conversionError,
            placeholder: historyQ.isPlaceholderData || conversionPending,
            onRetry: () => {
              void historyQ.refetch();
              retryConversion();
            },
          }}
          period={period}
          periodOptions={periodOptions}
          periodLabel={t("chart.periodSelect")}
          onPeriodChange={setPeriod}
          prefs={prefs}
          onPrefsChange={setPrefs}
          defaults={INDEX_DEFAULTS}
          features={CARD_FEATURES}
          fullscreenFeatures={FULLSCREEN_FEATURES}
          baseline={baseline}
          padToSessionEnd={live}
          height={plotHeight}
          fillCardHeight={fill}
          onHoverChange={setHoverIndex}
          headline={
            level !== null ? (
              <span className="inline-flex items-baseline gap-2 font-mono tabular-nums">
                <span className="text-[15px] font-semibold text-foreground">{formatLevel(level)}</span>
                {unitTag}
                <ChangeLine change={headerChange} percent={headerPercent} formatChange={formatChange} />
                {live && !hovered ? <LiveBadge label={tc("chart.live")} /> : null}
              </span>
            ) : null
          }
          emptyMessage={t("dashboard.chartNoData")}
          errorMessage={t("chart.loadError")}
          downloadName={`BIST100-${shownPeriod}`}
          onIntent={prefetchPeriods}
          convertSeries={convert}
        />
      </div>

      {/* A short card keeps its height for the plot: the figures and the credits go. */}
      <dl className="mx-4 mt-3 grid shrink-0 grid-cols-2 gap-x-4 gap-y-2 border-t border-border py-3 skeleton-rows sm:grid-cols-4 slot-short:hidden">
        {statItems.map(([label, value]) => {
          const formattedValue = value == null ? formatNumber(null) : formatLevel(value);
          return <StatItem key={label} label={label} value={statsPending && value == null ? statPlaceholder : formattedValue} />;
        })}
        {!intraday && (
          <StatItem
            label={t("index.periodReturn")}
            value={historyQ.isPending ? statPlaceholder : formatChangePercent(stats?.changePercent)}
          />
        )}
      </dl>
      <div className="shrink-0 border-t border-border px-4 py-2 text-[10px] text-muted-foreground slot-short:hidden">
        <ChartAttribution />
        <ApiDataMeta
          path={chartHistoryPath("index", SYMBOL, shownPeriod, CHART_WARMUP_BARS, history?.currency ?? currency)}
          className="mt-1"
        />
      </div>
    </DashboardCard>
  );
}
