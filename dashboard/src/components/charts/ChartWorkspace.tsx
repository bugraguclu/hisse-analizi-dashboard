"use client";

import { useEffect, useEffectEvent, useMemo, useRef, useState, useSyncExternalStore, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { onlineManager } from "@tanstack/react-query";
import { Hourglass, RotateCcw, WifiOff, X } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, ErrorState } from "@/components/shared/ErrorState";
import { ChartSkeleton } from "@/components/ui/chart-skeleton";
import { SegmentedControl, type SegmentedOption } from "@/components/ui/segmented-control";
import { useMarketStatus } from "@/hooks/use-market-status";
import { useNow } from "@/hooks/use-now";
import { cn } from "@/lib/utils";
import type { ChartPeriod } from "@/types";
import { ChartDataTable } from "./ChartDataTable";
import { ChartToolbar, type ToolbarFeatures } from "./ChartToolbar";
import type { CompareChoice, CompareItem, CompareSuggestion } from "./ComparePicker";
import { ToolButton } from "./controls";
import { useCompareSeries } from "./data";
import { DRAWING_SHORTCUTS, DrawingToolbar, useDrawings } from "./drawings";
import type { DrawingTool } from "./drawings/types";
import { useChartEvents } from "./events";
import { INDICATORS } from "./indicator-catalog";
import { FinancialChart, type FinancialChartHandle, type FinancialChartProps } from "./FinancialChart";
import { chartPriceFormatter, formatChartPrice } from "./format";
import { useChartI18n } from "./i18n";
import type { ChartPrefs } from "./prefs";
import { ShortcutsDialog } from "./ShortcutsDialog";
import { copyPng, downloadBlob } from "./snapshot";
import { formatWallTime, toChartTime } from "./time";
import type { ChartSeries, ChartView, CompareSeries } from "./types";
import { effectiveUnit, isLiraScale, requestCurrency, seriesUnit } from "./units";
import { useMediaQuery } from "./use-coarse-pointer";

export type { ToolbarFeatures } from "./ChartToolbar";

const ALL_FEATURES: ToolbarFeatures = { indicators: true, compare: true, drawings: true, events: true };

export interface WorkspaceStatus {
  /** First load (nothing to show yet). */
  pending: boolean;
  /** Failed with nothing cached. */
  error: boolean;
  /** Showing the previous period while the selected one loads. */
  placeholder: boolean;
  onRetry: () => void;
}

export interface SummaryState {
  series: ChartSeries;
  view: ChartView | null;
  hoverIndex: number | null;
  /** Cards have no date/OHLC legend row: their summary line carries the hovered bar's figures. */
  mode: "card" | "fullscreen";
  /** Full screen on a phone: only what belongs to the chart itself, every line costs height. */
  tight: boolean;
}

export interface ChartWorkspaceProps {
  /** Card title, repeated in the full-screen header. */
  title: string;
  symbol: string;
  /** Company / index name: full-screen header, watermark and snapshot. */
  name?: string;
  /** Stocks get event badges (dividends, KAP); indices don't. */
  kind: "ticker" | "index";
  ariaLabel: string;
  series: ChartSeries | undefined;
  status: WorkspaceStatus;
  period: ChartPeriod;
  periodOptions: ReadonlyArray<SegmentedOption<ChartPeriod>>;
  periodLabel: string;
  onPeriodChange: (period: ChartPeriod) => void;
  prefs: ChartPrefs;
  onPrefsChange: (next: ChartPrefs) => void;
  /** Module-level defaults ("restore default setup"). */
  defaults: ChartPrefs;
  /** Tools offered inside the card; full screen offers `fullscreenFeatures` (default: all). */
  features: ToolbarFeatures;
  fullscreenFeatures?: ToolbarFeatures;
  baseline?: { price: number; label: string } | null;
  padToSessionEnd?: boolean;
  /** Main pane height in px; every indicator pane adds `paneHeight`. */
  height: number;
  /** Fit the embedded plot within a height-constrained flex column. */
  fillCardHeight?: boolean;
  paneHeight?: number;
  /** Line above the toolbar (period change, range...) — follows the crosshair. */
  summary?: (state: SummaryState) => ReactNode;
  /** Live price block of the full-screen header. */
  headline?: ReactNode;
  onHoverChange?: (index: number | null) => void;
  emptyMessage: string;
  errorMessage: string;
  /** File name (without extension) for the PNG export. */
  downloadName: string;
  /** Must be stable (module-level or memoized). */
  valueFormatter?: (value: number) => string;
  /** Pointer or focus entered the chart (e.g. to prefetch the other periods). */
  onIntent?: () => void;
  className?: string;
  /**
   * The host's conversion of lira series into a derived unit (euros, gold, real lira; see
   * use-unit.ts). `series` comes converted already; comparison series go through it here,
   * so every line shares one unit. Must be stable.
   */
  convertSeries?: (series: ChartSeries | undefined) => ChartSeries | undefined;
  /** Price-level layers the host computes: target fan, the viewer's levels, total-return line, expected events. */
  layers?: Pick<FinancialChartProps, "targets" | "levels" | "extraLines" | "upcoming">;
  /** Analyst target fan on/off (display menus). */
  targetsToggle?: { on: boolean; onChange: (on: boolean) => void } | null;
  /** Opens the viewer's average-cost editor (settings menus). */
  onCostEdit?: (() => void) | null;
  /** A row under the toolbar (the cost editor). */
  belowToolbar?: ReactNode;
  /** One-click comparisons above the compare search (BIST 100, the sector index, peers). */
  compareSuggestions?: ReadonlyArray<CompareSuggestion>;
}

/** Keyboard Lock API (Chromium): lets a full-screen page receive Escape. */
function escapeKey(): { lock?: (keys: string[]) => Promise<void>; unlock?: () => void } | undefined {
  return (navigator as Navigator & { keyboard?: { lock?: (keys: string[]) => Promise<void>; unlock?: () => void } }).keyboard;
}

/** Tab goes round inside the full-screen chart instead of into the page it covers. */
function keepTabInside(event: KeyboardEvent, dialog: HTMLElement | null) {
  const active = document.activeElement;
  // Focus in an open menu or popover (outside the dialog in the document) follows that popup's own rules.
  if (!dialog || event.defaultPrevented || (active && active !== document.body && !dialog.contains(active))) return;
  const stops = Array.from(dialog.querySelectorAll<HTMLElement>("a[href], button, input, select, textarea, [tabindex]")).filter(
    (element) => element.tabIndex >= 0 && !element.matches(":disabled") && element.getClientRects().length > 0,
  );
  const first = stops[0];
  const last = stops[stops.length - 1];
  if (!first || !last) return;
  if (active === (event.shiftKey ? first : last) || !dialog.contains(active)) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  }
}

function isTypingTarget(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && target.closest("input, textarea, select, [contenteditable='true']") !== null;
}

/**
 * Card body of an interactive chart — summary line, tool row, the chart (with
 * a placeholder while a new period loads), drawing tools and the data table —
 * and its full-screen twin: a terminal layout with the live price, the period
 * picker, a drawing rail and a status bar, entered through the browser's
 * Fullscreen API when it allows (an in-page overlay otherwise, e.g. iPhone).
 */
export function ChartWorkspace({
  title,
  symbol,
  name,
  kind,
  ariaLabel,
  series,
  status,
  period,
  periodOptions,
  periodLabel,
  onPeriodChange,
  prefs,
  onPrefsChange,
  defaults,
  features,
  fullscreenFeatures = ALL_FEATURES,
  baseline = null,
  padToSessionEnd = false,
  height,
  fillCardHeight = false,
  paneHeight = 110,
  summary,
  headline,
  onHoverChange,
  emptyMessage,
  errorMessage,
  downloadName,
  valueFormatter = formatChartPrice,
  onIntent,
  className,
  convertSeries,
  layers,
  targetsToggle = null,
  onCostEdit = null,
  belowToolbar,
  compareSuggestions,
}: ChartWorkspaceProps) {
  const { t, locale } = useChartI18n();
  const chartRef = useRef<FinancialChartHandle>(null);
  const plotEntranceClaimed = useRef(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const nativeFullscreenRef = useRef(false);
  const [tool, setTool] = useState<DrawingTool>("cursor");
  const [drawOpen, setDrawOpen] = useState(false);
  const [tableOn, setTableOn] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [indicatorsOpen, setIndicatorsOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [view, setView] = useState<ChartView | null>(null);
  // A view is bar positions in one series: with the next period's bars it would name other days until
  // the plot reports again (a frame or two of wrong figures). Until then the whole period counts.
  const viewKey = series ? `${series.symbol}|${series.period}|${series.interval}` : null;
  const [viewOf, setViewOf] = useState(viewKey);
  if (viewOf !== viewKey) {
    setViewOf(viewKey);
    setView(null);
  }
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const [compareItems, setCompareItems] = useState<CompareItem[]>([]);
  const [canUndo, setCanUndo] = useState(false);
  // What is on screen decides the unit: a lira series stays labelled lira while its dollar twin loads.
  const unit = series ? seriesUnit(series) : effectiveUnit(prefs.unit, period);
  const formatter = isLiraScale(unit) ? valueFormatter : chartPriceFormatter(unit);
  const unitLabel = unit === "TRY" ? null : t(`unit.long.${unit}`);
  // Prices of a drawing only mean something in one unit: every unit but lira keeps its own set.
  const [drawings, setDrawings] = useDrawings(unit === "TRY" ? symbol : `${symbol}@${unit}`);
  const [liraDrawings] = useDrawings(symbol);
  // Offline, a request waits for the connection: "updating" would never come true.
  const online = useSyncExternalStore((onChange) => onlineManager.subscribe(onChange), () => onlineManager.isOnline(), () => true);
  const narrow = useMediaQuery("(max-width: 639px)");
  // Landscape phones: every row above the plot costs chart height.
  const short = useMediaQuery("(max-height: 520px)");
  // A phone in full screen, held either way: the card's short toolbar, no drawing rail.
  const phoneScreen = narrow || short;

  const activeFeatures = fullscreen ? fullscreenFeatures : features;
  const compareQ = useCompareSeries(activeFeatures.compare ? compareItems : [], period, requestCurrency(effectiveUnit(prefs.unit, period)));
  const compareSeries = useMemo<CompareSeries[]>(
    () =>
      compareItems.flatMap((item, i) => {
        const data = convertSeries ? convertSeries(compareQ.series[i]) : compareQ.series[i];
        return data ? [{ symbol: item.symbol, label: item.label, series: data, color: item.color }] : [];
      }),
    [compareItems, compareQ.series, convertSeries],
  );
  const failedCompare = activeFeatures.compare ? compareItems.filter((_, i) => compareQ.failed[i]) : [];
  const eventsQ = useChartEvents(symbol, locale, kind === "ticker" && activeFeatures.events && prefs.events);
  const chartEvents = kind === "ticker" && activeFeatures.events && prefs.events ? (eventsQ.data ?? []) : [];

  const handleHover = (index: number | null) => {
    setHoverIndex(index);
    onHoverChange?.(index);
  };

  const claimPlotEntrance = () => {
    if (plotEntranceClaimed.current) return false;
    plotEntranceClaimed.current = true;
    return true;
  };

  /** A tool from the toolbar, a shortcut or the chart. Placing on a chart that hides its drawings would do nothing visible: show them. */
  const chooseTool = (next: DrawingTool) => {
    setTool(next);
    if (prefs.drawingsHidden && next !== "cursor" && next !== "measure") onPrefsChange({ ...prefs, drawingsHidden: false });
  };

  const hideDrawings = (hidden: boolean) => {
    if (hidden) setTool("cursor");
    onPrefsChange({ ...prefs, drawingsHidden: hidden });
  };

  const openFullscreen = () => {
    setFullscreen(true);
    setView(null);
    handleHover(null);
    // Real full screen hides the browser chrome; the whole document goes full screen so the
    // menus (portalled to <body>) stay visible. iPhone Safari refuses: the overlay alone remains.
    const root = document.documentElement;
    if (document.fullscreenEnabled && !document.fullscreenElement && typeof root.requestFullscreen === "function") {
      root
        .requestFullscreen({ navigationUI: "hide" })
        .then(() => {
          nativeFullscreenRef.current = true;
          // The browser takes the first Escape for itself and would close everything; here it first
          // puts down the tool or the open menu. Chromium hands the key over (holding it still exits).
          return escapeKey()?.lock?.(["Escape"]);
        })
        .catch(() => {});
    }
  };

  const closeFullscreen = () => {
    setFullscreen(false);
    // The card shows no sign of a tool picked on the full-screen rail: the next drag would draw.
    setTool("cursor");
    setView(null);
    handleHover(null);
    escapeKey()?.unlock?.();
    if (nativeFullscreenRef.current && document.fullscreenElement) void document.exitFullscreen().catch(() => {});
    nativeFullscreenRef.current = false;
  };

  /** The browser left its full screen by itself: true when that Escape was meant for a tool or a menu. */
  const escapeWasForTool = useEffectEvent(() => {
    if (tool === "cursor" && !document.querySelector("[data-popup-open]")) return false;
    setTool("cursor");
    return true;
  });

  // Leaving the browser's full screen (Esc, system gesture) also leaves the chart's.
  useEffect(() => {
    const onChange = () => {
      if (!document.fullscreenElement && nativeFullscreenRef.current) {
        nativeFullscreenRef.current = false;
        // Browsers that keep Escape to themselves: the chart stays over the page, the tool goes.
        if (escapeWasForTool()) return;
        setFullscreen(false);
        setView(null);
        setHoverIndex(null);
      }
    };
    document.addEventListener("fullscreenchange", onChange);
    const native = nativeFullscreenRef;
    return () => {
      document.removeEventListener("fullscreenchange", onChange);
      // Navigating away mid full screen must not leave the next page in it.
      if (native.current && document.fullscreenElement) void document.exitFullscreen().catch(() => {});
      native.current = false;
      escapeKey()?.unlock?.();
    };
  }, []);

  const onFullscreenEscape = useEffectEvent(() => closeFullscreen());

  // Full screen: lock page scroll, close on Escape, give focus to the chart and back afterwards.
  useEffect(() => {
    if (!fullscreen) return;
    const root = document.documentElement;
    const previousOverflow = root.style.overflow;
    root.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Tab") keepTabInside(event, dialogRef.current);
      if (event.key !== "Escape" || event.defaultPrevented) return;
      // An open menu or popover takes the Escape first.
      if (document.querySelector("[data-popup-open]")) return;
      onFullscreenEscape();
    };
    document.addEventListener("keydown", onKeyDown);
    const frame = requestAnimationFrame(() => chartRef.current?.focus());
    const card = rootRef.current;
    return () => {
      root.style.overflow = previousOverflow;
      document.removeEventListener("keydown", onKeyDown);
      cancelAnimationFrame(frame);
      // The card's toolbar is re-mounted on close: hand focus back to its full-screen button.
      requestAnimationFrame(() => card?.querySelector<HTMLElement>('[data-chart-action="fullscreen"]')?.focus());
    };
  }, [fullscreen]);

  // Closing the row under the toolbar (the cost editor) removes the focused field: hand focus back to the
  // menu that opened it instead of dropping it on the page.
  const hasRow = Boolean(belowToolbar);
  const hadRow = useRef(hasRow);
  useEffect(() => {
    const closed = hadRow.current && !hasRow;
    hadRow.current = hasRow;
    if (!closed || (document.activeElement && document.activeElement !== document.body)) return;
    (dialogRef.current ?? rootRef.current)?.querySelector<HTMLElement>('[data-chart-action="options"]')?.focus({ preventScroll: true });
  }, [hasRow]);

  // Leaving the card's drawing strip drops a half-chosen tool.
  const setDrawStrip = (open: boolean) => {
    setDrawOpen(open);
    if (!open) setTool("cursor");
  };

  const snapshotAction = (action: "download" | "copy") => {
    const handle = chartRef.current;
    if (!handle) return;
    if (action === "copy") {
      void copyPng(handle.snapshot()).then((ok) => (ok ? toast.success(t("snapshot.copied")) : toast.error(t("snapshot.copyFailed"))));
    } else {
      void handle.snapshot().then((blob) => {
        if (blob) downloadBlob(blob, `${downloadName}${unit === "TRY" ? "" : `-${unit}`}.png`);
      });
    }
  };

  const addCompare = (choice: CompareChoice) =>
    setCompareItems((items) => {
      if (items.some((item) => item.symbol === choice.symbol)) return items;
      const used = new Set(items.map((item) => item.color));
      const color = [0, 1, 2, 3, 4].find((slot) => !used.has(slot)) ?? 0;
      return [...items, { symbol: choice.symbol, kind: choice.kind, label: choice.label, color }];
    });
  const removeCompare = (symbol: string) => setCompareItems((items) => items.filter((item) => item.symbol !== symbol));

  // Workspace shortcuts; the chart handles its own keys first (arrows, zoom, Escape…).
  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.defaultPrevented || isTypingTarget(event.target)) return;
    // React events also bubble out of portalled menus: only keys from the chart itself count.
    const target = event.target as Node;
    if (!rootRef.current?.contains(target) && !dialogRef.current?.contains(target)) return;
    if (event.metaKey || event.ctrlKey) return;
    if (event.altKey) {
      if (event.code === "KeyS") {
        snapshotAction("download");
      } else if (event.code === "KeyU") {
        onPrefsChange({ ...prefs, unit: prefs.unit === "USD" ? "TRY" : "USD" });
      } else {
        const next = DRAWING_SHORTCUTS[event.code];
        if (!next) return;
        if (next !== "measure" && !activeFeatures.drawings) return;
        chooseTool(tool === next ? "cursor" : next);
        if (!fullscreen || narrow || short) setDrawOpen(true);
      }
      event.preventDefault();
      return;
    }
    if (event.key === "f" || event.key === "F") {
      if (fullscreen) closeFullscreen();
      else openFullscreen();
    } else if (event.key === "/") {
      if (!activeFeatures.indicators) return;
      setIndicatorsOpen(true);
    } else if (event.key === "?") {
      setShortcutsOpen(true);
    } else {
      return;
    }
    event.preventDefault();
  };

  const now = useNow();
  const market = useMarketStatus();
  const clock = now !== null ? formatWallTime(toChartTime(now), "time") : null;
  const intraday = series?.interval === "intraday";
  const hasVolume = series ? series.bars.some((bar) => bar.volume !== null && bar.volume > 0) : false;
  // Panes the chart will actually stack (FinancialChart skips hidden and unavailable ones).
  const stackedPanes = useMemo(
    () =>
      prefs.indicators.filter((config) => {
        const def = INDICATORS[config.kind];
        return def.placement === "pane" && !config.hidden && !(def.requires?.intraday && !intraday) && !(def.requires?.volume && !hasVolume);
      }),
    [prefs.indicators, intraday, hasVolume],
  );
  const paneCount = activeFeatures.indicators ? stackedPanes.length : 0;
  // A landscape phone has room for the price and one indicator pane; the toolbar row says what waits.
  const lowScreen = fullscreen && short;
  const crowdedOut = useMemo(() => (lowScreen && activeFeatures.indicators ? stackedPanes.slice(1) : []), [lowScreen, activeFeatures.indicators, stackedPanes]);
  const shownIndicators = useMemo(
    () => (!activeFeatures.indicators ? [] : crowdedOut.length > 0 ? prefs.indicators.filter((item) => !crowdedOut.includes(item)) : prefs.indicators),
    [activeFeatures.indicators, crowdedOut, prefs.indicators],
  );
  const totalHeight = height + paneCount * paneHeight;
  const periodText = periodOptions.find((option) => option.value === (series?.period ?? period))?.title ?? "";

  const renderChart = (mode: "card" | "fullscreen") => {
    const fill = mode === "fullscreen" || fillCardHeight;
    // Only a wait the viewer caused is announced; background refreshes swap the data in silently.
    const busy = status.placeholder || (compareItems.length > 0 && compareQ.pending);
    if (status.pending && !series) {
      return (
        <ChartSkeleton
          height={mode === "fullscreen" ? 480 : height + 44}
          className={mode === "card" && fillCardHeight ? "min-h-0 flex-1" : undefined}
          label={t("chart.loading")}
        />
      );
    }
    if (!series || series.bars.length === 0) {
      // As tall as the chart it stands in for: the page below must not jump up and back again.
      return (
        <div className={cn("flex flex-col justify-center", fill && "min-h-0 flex-1")} style={fill ? undefined : { minHeight: height }}>
          {status.error && !series ? <ErrorState compact message={errorMessage} onRetry={status.onRetry} /> : <EmptyState compact message={emptyMessage} />}
        </div>
      );
    }
    return (
      <div className={cn("relative flex min-h-0 flex-col", fill && "flex-1")}>
        <div
          className={cn("flex min-h-0 flex-col motion-fade", fill && "flex-1", status.placeholder && "opacity-50")}
          aria-busy={status.placeholder || undefined}
        >
          <FinancialChart
            handleRef={chartRef}
            series={series}
            type={prefs.type}
            indicators={shownIndicators}
            onIndicatorsChange={activeFeatures.indicators ? (indicators) => onPrefsChange({ ...prefs, indicators: [...indicators, ...crowdedOut] }) : undefined}
            volume={prefs.volume}
            compare={compareSeries}
            onCompareRemove={removeCompare}
            baseline={baseline}
            padToSessionEnd={padToSessionEnd}
            height={fill ? "fill" : totalHeight}
            paneHeight={paneHeight}
            extremes={prefs.extremes && !lowScreen}
            scale={prefs.scale}
            onScaleChange={(scale) => onPrefsChange({ ...prefs, scale })}
            // Cards stay clean; full screen keeps the viewer's watermark setting.
            watermark={
              prefs.watermark && mode === "fullscreen" && !short
                ? { title: symbol, subtitle: [name, periodText, unit === "TRY" ? null : t(`unit.short.${unit}`)].filter(Boolean).join(" · ") }
                : null
            }
            grid={prefs.grid}
            events={chartEvents}
            tool={tool}
            onToolChange={chooseTool}
            drawings={activeFeatures.drawings ? drawings : undefined}
            onDrawingsChange={activeFeatures.drawings ? setDrawings : undefined}
            drawingsVisible={!prefs.drawingsHidden}
            magnet={prefs.magnet}
            onUndoStateChange={setCanUndo}
            onHoverChange={handleHover}
            onViewChange={setView}
            claimPlotEntrance={claimPlotEntrance}
            wheelZoom={mode === "fullscreen" ? "always" : "modifier"}
            ariaLabel={ariaLabel}
            symbol={symbol}
            snapshotTitle={{
              title: name ? `${symbol} · ${name}` : symbol,
              subtitle: [periodText, unitLabel, clock ? t("chart.istanbulTime", { time: clock }) : null]
                .filter(Boolean)
                .join(" · "),
            }}
            valueFormatter={formatter}
            onSnapshot={snapshotAction}
            // Hosts without a summary line of their own keep the chart's legend row.
            legendMode={mode === "card" || (phoneScreen && (summary || short)) ? "overlays" : "full"}
            dragMeasure={mode === "card"}
            {...layers}
            // Too low for a price fan: a landscape phone gives the height to the bars.
            targets={lowScreen ? null : layers?.targets}
            // The "events" switch covers the expected ones after the last bar too.
            upcoming={prefs.events ? layers?.upcoming : undefined}
          />
        </div>
        {/* The card's toolbar has no zoom buttons: a zoomed or panned card offers the way back here. */}
        {mode === "card" && view !== null && !view.isDefault && !busy ? (
          <button
            type="button"
            onClick={() => chartRef.current?.reset()}
            title={t("action.reset")}
            className="absolute right-0 top-0 z-[5] inline-flex items-center gap-1 rounded-md border border-border bg-card/95 px-2 py-0.5 text-2xs font-medium text-muted-foreground outline-none motion-press-subtle hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 pointer-coarse:min-h-11 pointer-coarse:px-3"
          >
            <RotateCcw aria-hidden className="h-3 w-3" />
            {t("action.resetShort")}
          </button>
        ) : null}
        {busy ? (
          <span
            role="status"
            className="pointer-events-none absolute right-0 top-0 inline-flex items-center gap-1 rounded-sm bg-card/90 px-1.5 py-0.5 text-2xs text-muted-foreground"
          >
            {online ? <Hourglass aria-hidden className="h-3 w-3 skeleton-pulse" /> : <WifiOff aria-hidden className="h-3 w-3" />}
            {t(online ? "chart.updating" : "chart.offline")}
          </span>
        ) : null}
      </div>
    );
  };

  const renderBody = (mode: "card" | "fullscreen") => {
    const rail = mode === "fullscreen" && activeFeatures.drawings && !phoneScreen;
    const strip = activeFeatures.drawings && drawOpen && !rail;
    // A phone in full screen keeps the card's short rows: every other line costs chart height.
    const simple = mode === "card" || phoneScreen;
    return (
      <>
        {series && series.bars.length > 0 && summary && !lowScreen ? summary({ series, view, hoverIndex, mode: simple ? "card" : mode, tight: simple && mode === "fullscreen" }) : null}
        <div className={cn("flex items-center gap-x-3", mode === "card" && fillCardHeight && "shrink-0")}>
        <ChartToolbar
          mode={mode}
          className="min-w-0 flex-1"
          prefs={prefs}
          onPrefsChange={onPrefsChange}
          defaults={defaults}
          features={activeFeatures}
          intraday={intraday}
          hasVolume={hasVolume}
          indicatorsOpen={indicatorsOpen}
          onIndicatorsOpenChange={setIndicatorsOpen}
          compare={
            activeFeatures.compare
              ? {
                  items: compareItems,
                  onAdd: addCompare,
                  onRemove: removeCompare,
                  onClear: () => setCompareItems([]),
                  exclude: symbol,
                  suggestions: compareSuggestions,
                }
              : null
          }
          drawOpen={strip}
          onDrawOpenChange={setDrawStrip}
          drawingCount={drawings.length}
          showDrawToggle={activeFeatures.drawings && !rail}
          measureOn={tool === "measure"}
          onMeasureChange={(on) => setTool(on ? "measure" : "cursor")}
          tableOn={tableOn}
          onTableChange={setTableOn}
          onFullscreen={openFullscreen}
          zoomed={view !== null && !view.isDefault}
          onZoomIn={() => chartRef.current?.zoomIn()}
          onZoomOut={() => chartRef.current?.zoomOut()}
          onReset={() => chartRef.current?.reset()}
          onSnapshot={snapshotAction}
          onShortcuts={() => setShortcutsOpen(true)}
          compact={narrow || (short && mode === "fullscreen")}
          simple={simple}
          period={period}
          dragMeasure={mode === "card"}
          targets={lowScreen ? null : targetsToggle}
          onCostEdit={onCostEdit}
        />
        {lowScreen ? (
          <span className="flex shrink-0 flex-col items-end text-2xs text-muted-foreground">
            {crowdedOut.length > 0 ? <span>{t("panes.noRoom", { n: crowdedOut.length })}</span> : null}
            <ChartAttribution />
          </span>
        ) : null}
        </div>
        {belowToolbar}
        {failedCompare.length > 0 && !compareQ.pending ? (
          <p role="status" className="-mt-1 flex flex-wrap items-center gap-x-2 text-2xs text-muted-foreground">
            {failedCompare.map((item) => t("compare.failed", { symbol: item.label })).join(" · ")}
            <button
              type="button"
              onClick={compareQ.retry}
              className="rounded-sm px-1 font-medium text-foreground underline underline-offset-2 outline-none motion-press-subtle focus-visible:ring-2 focus-visible:ring-ring/60 pointer-coarse:min-h-11"
            >
              {t("compare.retry")}
            </button>
          </p>
        ) : null}
        {strip ? (
          <DrawingToolbar
            tool={tool}
            onToolChange={chooseTool}
            orientation="horizontal"
            count={drawings.length}
            hidden={prefs.drawingsHidden}
            onHiddenChange={hideDrawings}
            magnet={prefs.magnet}
            onMagnetChange={(magnet) => onPrefsChange({ ...prefs, magnet })}
            onClearAll={() => chartRef.current?.clearDrawings()}
            onUndo={() => chartRef.current?.undoDrawing()}
            canUndo={canUndo}
            className="-mt-1"
          />
        ) : null}
        {strip && unit !== "TRY" && drawings.length === 0 && liraDrawings.length > 0 ? (
          <p className="-mt-1 text-2xs text-muted-foreground">{t("draw.liraOnly", { n: liraDrawings.length })}</p>
        ) : null}
        {mode === "fullscreen" ? (
          <div className="flex min-h-0 flex-1 gap-3">
            {rail ? (
              <DrawingToolbar
                tool={tool}
                onToolChange={chooseTool}
                orientation="vertical"
                count={drawings.length}
                hidden={prefs.drawingsHidden}
                onHiddenChange={hideDrawings}
                magnet={prefs.magnet}
                onMagnetChange={(magnet) => onPrefsChange({ ...prefs, magnet })}
                onClearAll={() => chartRef.current?.clearDrawings()}
                onUndo={() => chartRef.current?.undoDrawing()}
                canUndo={canUndo}
                className="-ml-1 shrink-0 border-r border-border pr-2"
              />
            ) : null}
            <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3">
              {renderChart(mode)}
              {tableOn && series && series.bars.length > 0 ? (
                <ChartDataTable series={series} view={view} symbol={symbol} format={formatter} className={cn("shrink-0", short ? "max-h-[45%]" : "max-h-56")} />
              ) : null}
            </div>
          </div>
        ) : (
          <>
            {renderChart(mode)}
            {tableOn && series && series.bars.length > 0 ? (
              <ChartDataTable
                series={series}
                view={view}
                symbol={symbol}
                format={formatter}
                className={fillCardHeight ? "max-h-[40%] shrink-0" : undefined}
              />
            ) : null}
          </>
        )}
      </>
    );
  };

  // React events cross the portal: pointer or focus in the full-screen dialog also counts as intent.
  return (
    <div
      ref={rootRef}
      className={cn("flex min-w-0 flex-col gap-3", fillCardHeight && "min-h-0 flex-1", className)}
      onPointerEnter={onIntent}
      onFocusCapture={onIntent}
      onKeyDown={onKeyDown}
    >
      {fullscreen ? (
        <>
          <div
            className={cn(
              "flex items-center justify-center rounded-md border border-dashed border-border text-xs text-muted-foreground",
              fillCardHeight && "min-h-0 flex-1",
            )}
            style={fillCardHeight ? undefined : { height: totalHeight + 96 }}
          >
            {t("action.fullscreenShort")}…
          </div>
          {createPortal(
            <div
              ref={dialogRef}
              role="dialog"
              aria-modal="true"
              aria-label={title}
              className="fixed inset-0 z-[80] flex flex-col bg-card pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)] pt-[env(safe-area-inset-top)]"
            >
              <header className={cn("flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-3 sm:px-4", short ? "py-1" : "py-2")}>
                <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5">
                  <h2 className="font-mono text-base font-semibold tracking-tight text-foreground">{symbol}</h2>
                  {name && !short ? <span className="hidden max-w-[16rem] truncate text-xs text-muted-foreground md:inline">{name}</span> : null}
                  {headline}
                </div>
                <SegmentedControl
                  label={periodLabel}
                  size="sm"
                  value={period}
                  options={periodOptions}
                  onChange={onPeriodChange}
                  className="order-last max-w-full sm:order-none"
                />
                <ToolButton label={t("action.exitFullscreen")} onClick={closeFullscreen} size="md" className="ml-auto">
                  <X />
                </ToolButton>
              </header>
              <div className={cn("flex min-h-0 flex-1 flex-col px-3 sm:px-4", short ? "gap-2 pb-1 pt-2" : "gap-3 pb-2 pt-3")}>{renderBody("fullscreen")}</div>
              {/* On a landscape phone the footer's line goes to the chart; the licence's link moves to the toolbar row. */}
              {short ? null : (
                <footer className="flex items-center justify-between gap-3 whitespace-nowrap border-t border-border px-3 py-1.5 text-2xs text-muted-foreground sm:px-4">
                  <a
                    href="https://www.tradingview.com/"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="min-w-0 truncate rounded-sm underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring/60"
                  >
                    {t("attribution")}
                  </a>
                  <span className="flex shrink-0 items-center gap-3 font-mono tabular-nums">
                    {market ? (
                      <span className="inline-flex items-center gap-1.5" title={t(market.isOpen ? "chart.marketOpen" : "chart.marketClosed")}>
                        <span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", market.isOpen ? "bg-up" : "bg-muted-foreground/60")} />
                        <span className="hidden sm:inline">{t(market.isOpen ? "chart.marketOpen" : "chart.marketClosed")}</span>
                      </span>
                    ) : null}
                    {clock ? (
                      <span>
                        {t("chart.istanbulTime", { time: clock })}
                        <span className="hidden sm:inline"> (UTC+3)</span>
                      </span>
                    ) : null}
                  </span>
                </footer>
              )}
            </div>,
            document.body,
          )}
        </>
      ) : (
        renderBody("card")
      )}
      <ShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
    </div>
  );
}

/** Footer link required by the Lightweight Charts™ licence (Apache-2.0 NOTICE). */
export function ChartAttribution({ className }: { className?: string }) {
  const { t } = useChartI18n();
  return (
    <a
      href="https://www.tradingview.com/"
      target="_blank"
      rel="noopener noreferrer"
      className={cn("rounded-sm underline-offset-2 outline-none hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring/60", className)}
    >
      {t("attribution")}
    </a>
  );
}
