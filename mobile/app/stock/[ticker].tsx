import React, { useEffect, useMemo, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { RefreshControl, ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { ChartPeriod } from "../../../dashboard/src/types/index.ts";
import BottomSheetModal from "../../components/BottomSheetModal";
import { CandleChart } from "../../components/CandleChart";
import { MacdSubChart, MultiLineChart, type ChartSeriesInput } from "../../components/NativeChart";
import { PeersPanel } from "../../components/PeersPanel";
import {
  AnalystPanel,
  DividendsPanel,
  FinancialStatementsPanel,
  KapAndNewsPanel,
  MovingAveragesAndPivotsPanel,
  ProfileAndHoldersPanel,
  QuoteStatsPanel,
  RatiosPanel,
  ScorecardPanel,
  SectorComparisonPanel,
  TechnicalSummaryPanel,
} from "../../components/StockAnalysisPanels";
import { StockNoteCard } from "../../components/StockNoteCard";
import {
  EmptyCard,
  ErrorCard,
  FreshnessBanner,
  LoadingBlock,
  MetricTile,
  SectionCard,
} from "../../components/StatusViews";
import { SheetScrollView } from "../../components/SwipeDismissSheet";
import {
  Chip,
  haptic,
  IconButton,
  SegmentedControl,
  Skeleton,
  StatusBarScrim,
  trTitleCase,
  usePullToRefresh,
} from "../../components/ui";
import { useAppContext } from "../../contexts/AppContext";
import { mobileApi, STOCK_EXTRAS_PART_LABELS, type StatementKind, type StockExtrasPart } from "../../lib/api";
import { getAssistantStatus } from "../../lib/assistantClient";
import { normalizeTicker, type StockSection } from "../../lib/externalLinking";
import {
  EMPTY_VALUE,
  formatIstanbulDate,
  formatIstanbulShortDate,
  formatIstanbulTime,
  formatNumber,
  formatPrice,
  formatSignedPercent,
  formatSignedPrice,
} from "../../lib/format";
import {
  computeWindowIndicators,
  latestRsi14,
  MOBILE_INDICATORS,
  type MobileIndicatorId,
} from "../../lib/indicators";
import { analystUpside, positiveMultiple, signalLabelTr } from "../../lib/stockParsers";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { useResource } from "../../lib/useResource";
import { announceWatchlistAdd } from "../../lib/watchlistFeedback";

const SECTIONS: readonly { id: StockSection; label: string }[] = [
  { id: "hisse", label: "Genel" },
  { id: "teknik", label: "Teknik" },
  { id: "temel", label: "Temel" },
  { id: "analiz", label: "Analiz" },
];

const PERIODS: readonly { id: ChartPeriod; label: string }[] = [
  { id: "1d", label: "1G" },
  { id: "5d", label: "5G" },
  { id: "1mo", label: "1A" },
  { id: "3mo", label: "3A" },
  { id: "6mo", label: "6A" },
  { id: "ytd", label: "YBB" },
  { id: "1y", label: "1Y" },
  { id: "5y", label: "5Y" },
  { id: "max", label: "Tümü" },
];

type ChartMode = "line" | "candle";

const CHART_MODES: readonly { id: ChartMode; label: string }[] = [
  { id: "line", label: "Çizgi" },
  { id: "candle", label: "Mum" },
];

const OVERLAY_COLORS = {
  sma20: "#e2a93b",
  ema50: "#a855f7",
  bbUpper: "#06b6d4",
  bbMiddle: "#38bdf8",
  bbLower: "#06b6d4",
  bbBand: "rgba(6, 182, 212, 0.12)",
} as const;

export default function StockDetailScreen() {
  const params = useLocalSearchParams<{ ticker?: string; section?: string }>();
  const router = useRouter();
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const { watchlists, addTickerToWatchlist, removeTickerFromWatchlist } = useAppContext();

  const ticker = normalizeTicker(params.ticker ?? "") ?? "THYAO";
  const initialSection: StockSection =
    params.section === "teknik" || params.section === "temel" || params.section === "analiz"
      ? params.section
      : "hisse";

  const [section, setSection] = useState<StockSection>(initialSection);
  const [period, setPeriod] = useState<ChartPeriod>("1y");
  const [chartMode, setChartMode] = useState<ChartMode>("line");
  const [indicatorSheetOpen, setIndicatorSheetOpen] = useState(false);
  const [activeIndicators, setActiveIndicators] = useState<MobileIndicatorId[]>(["SMA 20", "RSI 14"]);
  const [statementKind, setStatementKind] = useState<StatementKind>("income");
  const [statementQuarterly, setStatementQuarterly] = useState(false);
  const [statementDiscrete, setStatementDiscrete] = useState(false);
  const [showAllCashflow, setShowAllCashflow] = useState(false);

  // Sync deep-link section param in place when navigating between sections of a stock.
  useEffect(() => {
    if (
      params.section === "hisse" ||
      params.section === "teknik" ||
      params.section === "temel" ||
      params.section === "analiz"
    ) {
      setSection(params.section);
    }
  }, [params.section]);

  // Reset statement toggle state when changing stock so previous stock's options never linger.
  useEffect(() => {
    setStatementDiscrete(false);
    setShowAllCashflow(false);
  }, [ticker]);

  const activeWatchlist = watchlists[0];
  const isWatched = Boolean(activeWatchlist?.tickers.includes(ticker));

  const overview = useResource({
    key: `stock:overview:${ticker}`,
    cacheKey: `stock_overview_${ticker}`,
    fetcher: (signal) => mobileApi.stockAnalysisOverview(ticker, signal),
  });

  const chart = useResource({
    key: `stock:chart:${ticker}:${period}`,
    cacheKey: `stock_chart_${ticker}_${period}`,
    enabled: section === "hisse" || section === "teknik" || section === "analiz",
    fetcher: (signal) => mobileApi.stockChartHistory(ticker, period, 80, signal),
    isEmpty: (data) => data.bars.length === 0,
  });

  const technical = useResource({
    key: `stock:technical:${ticker}`,
    cacheKey: `stock_tech_${ticker}`,
    enabled: section === "teknik" || section === "analiz",
    fetcher: (signal) => mobileApi.stockTechnical(ticker, signal),
  });

  const extras = useResource({
    key: `stock:extras:${ticker}`,
    // v2: news items carry their tickers and the other outlets' copies.
    cacheKey: `stock_extras_v2_${ticker}`,
    enabled: section === "hisse" || section === "temel" || section === "analiz",
    fetcher: (signal) => mobileApi.stockOverviewExtras(ticker, signal),
  });

  const fundamentalsExtras = useResource({
    key: `stock:fund-extras:${ticker}`,
    cacheKey: `stock_fund_extras_${ticker}`,
    enabled: section === "temel" || section === "analiz",
    fetcher: (signal) => mobileApi.stockFundamentalsExtras(ticker, signal),
  });

  const statement = useResource({
    key: `stock:statement:${ticker}:${statementKind}:${statementQuarterly ? "q" : "a"}`,
    enabled: section === "temel",
    fetcher: (signal) => mobileApi.stockStatement(ticker, statementKind, statementQuarterly, signal),
    isEmpty: (data) => !data || (!data.unavailable && data.rows.length === 0),
  });

  // Hidden while the status is loading or unavailable, as on the home screen.
  const assistant = useResource({
    key: "assistant:status",
    foregroundStaleMs: 10 * 60_000,
    fetcher: (signal) => getAssistantStatus(signal),
  });

  const ratiosFailed = overview.data?.failed?.includes("ratios") ?? false;
  const technicalFailed = new Set<StockExtrasPart>(technical.data?.failed ?? []);
  const extrasFailed = new Set<StockExtrasPart>(extras.data?.failed ?? []);
  const fundFailed = new Set<StockExtrasPart>(fundamentalsExtras.data?.failed ?? []);

  /** Loading and failed first loads never fall through to a panel's "no data" text. */
  const gate = (
    res: { status: string; data: unknown; error: string | null; reload: () => void },
    loadingMessage: string,
    errorTitle: string,
    content: () => React.ReactNode,
  ) =>
    res.status === "loading" && !res.data ? (
      <LoadingBlock message={loadingMessage} />
    ) : res.status === "error" && !res.data ? (
      <ErrorCard title={errorTitle} message={res.error ?? "Bağlantı hatası."} onRetry={res.reload} />
    ) : (
      content()
    );

  const tileState = (res: { status: string; data: unknown }) =>
    res.status === "loading" && !res.data ? "Yükleniyor…" : res.status === "error" && !res.data ? "Alınamadı" : null;

  const partialFailure = (parts: StockExtrasPart[], onRetry: () => void) =>
    parts.length > 0 ? (
      <ErrorCard
        title="Bazı veriler alınamadı"
        message={`${parts.map((p) => STOCK_EXTRAS_PART_LABELS[p]).join(", ")} yüklenemedi. Bu alanlar veri olmadığı için değil, istek başarısız olduğu için boş.`}
        onRetry={onRetry}
      />
    ) : null;

  /** A failed first load of the overview already has its error card at the top of the page. */
  const ratiosGate = (content: () => React.ReactNode) => {
    if (overview.data) return ratiosFailed ? partialFailure(["ratios"], overview.reload) : content();
    return overview.status === "loading" ? <LoadingBlock message="Finansal oranlar yükleniyor…" /> : null;
  };

  const technicalPanels = (movingAverageRows?: number) => (
    <>
      {partialFailure([...technicalFailed], technical.reload)}
      <TechnicalSummaryPanel
        signals={technical.data?.signals ?? null}
        timeframes={technical.data?.timeframes ?? []}
        failed={technicalFailed}
      />
      <MovingAveragesAndPivotsPanel
        rows={(technical.data?.movingAverages ?? []).slice(0, movingAverageRows)}
        lastCross={technical.data?.lastCross ?? null}
        pivots={technical.data?.pivots ?? null}
        failed={technicalFailed}
      />
    </>
  );

  const toggleIndicator = (id: MobileIndicatorId) => {
    setActiveIndicators((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]));
  };

  const handleRefreshAll = () => {
    overview.reload();
    if (section === "hisse" || section === "teknik" || section === "analiz") chart.reload();
    if (section === "teknik" || section === "analiz") technical.reload();
    if (section === "hisse" || section === "temel" || section === "analiz") extras.reload();
    if (section === "temel" || section === "analiz") fundamentalsExtras.reload();
    if (section === "temel") statement.reload();
  };

  const isRefreshing =
    overview.refreshing || chart.refreshing || technical.refreshing || extras.refreshing;
  const pull = usePullToRefresh(handleRefreshAll, isRefreshing);

  // Chart series & active indicator overlays (computed with warmup bars!)
  const chartView = useMemo(() => {
    const bars = chart.data?.bars ?? [];
    const warmup = chart.data?.warmup ?? [];
    const closes = bars.map((b) => b.close);
    const warmupCloses = warmup.map((b) => b.close);
    const labels = bars.map((b) =>
      period === "1d"
        ? formatIstanbulTime(b.time)
        : period === "5d" || period === "1mo" || period === "3mo"
          ? formatIstanbulShortDate(b.time)
          : formatIstanbulDate(b.time),
    );
    const indicators = computeWindowIndicators(warmupCloses, closes, activeIndicators);
    const latestRsi = latestRsi14(warmupCloses, closes);
    const firstClose = chart.data?.referenceClose ?? (closes.length > 0 ? closes[0] : null);
    const lastClose = closes.length > 0 ? closes[closes.length - 1] : null;
    const periodReturnPct =
      firstClose !== null && firstClose > 0 && lastClose !== null
        ? ((lastClose / firstClose) - 1) * 100
        : null;

    return {
      bars,
      closes,
      labels,
      indicators,
      latestRsi,
      referenceClose: chart.data?.referenceClose ?? null,
      periodReturnPct,
    };
  }, [activeIndicators, chart.data, period]);

  const quote = overview.data?.quote ?? null;
  // The rating on Analiz is İş Yatırım's, so it goes with İş Yatırım's own target.
  const analyst = extras.data?.analyst ?? null;
  const ratingUpside = analyst ? analystUpside(analyst, analyst.target, quote?.last ?? null) : null;
  const changePct = quote?.changePct ?? null;
  const changeAmount = quote?.change ?? null;
  const priceTone =
    changePct === null
      ? colors.textSecondary
      : changePct > 0.005
        ? colors.up
        : changePct < -0.005
          ? colors.down
          : colors.textSecondary;

  const lineColor =
    chartView.periodReturnPct === null
      ? colors.accent
      : chartView.periodReturnPct >= 0
        ? colors.up
        : colors.down;

  const buildPriceSeries = (withOverlays: boolean): ChartSeriesInput[] => {
    const out: ChartSeriesInput[] = [
      { id: "price", label: ticker, values: chartView.closes, color: lineColor, strokeWidth: 2 },
    ];
    if (!withOverlays) return out;
    if (chartView.indicators.sma20) {
      out.push({ id: "sma20", label: "SMA 20", values: chartView.indicators.sma20, color: OVERLAY_COLORS.sma20, strokeWidth: 1.5 });
    }
    if (chartView.indicators.ema50) {
      out.push({ id: "ema50", label: "EMA 50", values: chartView.indicators.ema50, color: OVERLAY_COLORS.ema50, strokeWidth: 1.5 });
    }
    if (chartView.indicators.bollinger) {
      out.push({ id: "bb-u", label: "BB Üst", values: chartView.indicators.bollinger.upper, color: OVERLAY_COLORS.bbUpper, strokeWidth: 1.25 });
      out.push({ id: "bb-m", label: "BB Orta", values: chartView.indicators.bollinger.middle, color: OVERLAY_COLORS.bbMiddle, strokeWidth: 1.25 });
      out.push({ id: "bb-l", label: "BB Alt", values: chartView.indicators.bollinger.lower, color: OVERLAY_COLORS.bbLower, strokeWidth: 1.25 });
    }
    return out;
  };

  const renderPriceChartCard = (withOverlays: boolean) => {
    const activeOverlays = withOverlays
      ? activeIndicators.filter((i) => i === "SMA 20" || i === "EMA 50" || i === "Bollinger 20 2")
      : [];

    return (
      <SectionCard
        title={withOverlays ? "Fiyat ve Gösterge Grafiği" : "Fiyat Geçmişi"}
        subtitle={
          chartView.periodReturnPct !== null
            ? `Dönem getirisi (${PERIODS.find((p) => p.id === period)?.label ?? period}): ${formatSignedPercent(chartView.periodReturnPct)}`
            : `Dönem: ${PERIODS.find((p) => p.id === period)?.label ?? period}`
        }
        right={
          withOverlays ? (
            <TouchableOpacity onPress={() => setIndicatorSheetOpen(true)} accessibilityRole="button">
              <Text style={{ color: colors.accent, fontSize: FontSize.xs, fontWeight: "600" }}>
                Göstergeler ({activeIndicators.length})
              </Text>
            </TouchableOpacity>
          ) : (
            <View style={styles.chartMode}>
              <SegmentedControl options={CHART_MODES} value={chartMode} onChange={setChartMode} size="sm" />
            </View>
          )
        }
      >
        {/* Period pills */}
        <SegmentedControl options={PERIODS} value={period} onChange={setPeriod} size="sm" />

        {/* Quick indicator toggles directly above technical chart */}
        {withOverlays ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.periodRow}>
            {MOBILE_INDICATORS.map((ind) => (
              <Chip
                key={ind}
                label={ind}
                active={activeIndicators.includes(ind)}
                icon={activeIndicators.includes(ind) ? "checkmark" : undefined}
                onPress={() => toggleIndicator(ind)}
              />
            ))}
          </ScrollView>
        ) : null}

        {chart.status === "loading" && !chart.data ? (
          <LoadingBlock message="Fiyat geçmişi yükleniyor…" />
        ) : chart.status === "error" && !chart.data ? (
          <ErrorCard
            title="Grafik verisi alınamadı"
            message={chart.error ?? "Bağlantı hatası."}
            onRetry={chart.reload}
          />
        ) : chart.status === "empty" || chartView.bars.length < 2 ? (
          <EmptyCard
            title="Grafik verisi yok"
            message="Seçilen dönem için yeterli fiyat geçmişi bulunamadı."
          />
        ) : (
          <>
            {chart.status === "stale" ? (
              <FreshnessBanner
                status={chart.status}
                fetchedAt={chart.fetchedAt}
                error={chart.error}
                refreshing={chart.refreshing}
                onRetry={chart.reload}
              />
            ) : null}
            {/* Indicator overlays are drawn on the line chart only. */}
            {!withOverlays && chartMode === "candle" ? (
              <CandleChart bars={chartView.bars} height={230} />
            ) : (
              <MultiLineChart
                labels={chartView.labels}
                series={buildPriceSeries(withOverlays)}
                band={
                  withOverlays && chartView.indicators.bollinger
                    ? {
                        upper: chartView.indicators.bollinger.upper,
                        lower: chartView.indicators.bollinger.lower,
                        color: OVERLAY_COLORS.bbBand,
                      }
                    : null
                }
                referenceLines={
                  chartView.referenceClose !== null
                    ? [{ value: chartView.referenceClose, label: "Ref" }]
                    : undefined
                }
                height={190}
                formatValue={(v) => formatPrice(v)}
                formatAxis={(v) => formatNumber(v, v >= 1000 ? 0 : 2)}
              />
            )}
            {withOverlays && activeOverlays.length === 0 ? (
              <Text style={{ color: colors.textMuted, fontSize: 11 }}>
                Fiyat grafiği üzerinde SMA 20, EMA 50 veya Bollinger bantlarını açmak için yukarıdan seçin.
              </Text>
            ) : null}
          </>
        )}
      </SectionCard>
    );
  };

  const renderIndicatorSubPanels = () => {
    const showRsi = activeIndicators.includes("RSI 14");
    const showMacd = activeIndicators.includes("MACD 12 26 9");
    if (!showRsi && !showMacd) return null;

    const { latestRsi } = chartView;
    const rsiZone =
      latestRsi === null
        ? null
        : latestRsi <= 30
          ? "Aşırı satım (≤ 30)"
          : latestRsi >= 70
            ? "Aşırı alım (≥ 70)"
            : "Nötr bölge (30–70)";

    return (
      <>
        {showRsi ? (
          <SectionCard
            title="RSI (14)"
            subtitle={
              latestRsi !== null
                ? `Son değer: ${formatNumber(latestRsi, 1)}${rsiZone ? ` · ${rsiZone}` : ""}`
                : "14 dönemlik Wilder Göreli Güç Endeksi"
            }
          >
            {chartView.indicators.rsi14 ? (
              <MultiLineChart
                labels={chartView.labels}
                series={[
                  {
                    id: "rsi14",
                    label: "RSI 14",
                    values: chartView.indicators.rsi14,
                    color: colors.accent,
                    strokeWidth: 1.75,
                  },
                ]}
                fixedDomain={{ min: 0, max: 100 }}
                referenceLines={[
                  { value: 70, label: "70", color: colors.down },
                  { value: 30, label: "30", color: colors.up },
                ]}
                height={118}
                formatValue={(v) => formatNumber(v, 1)}
                formatAxis={(v) => formatNumber(v, 0)}
                emptyMessage="RSI hesaplamak için bu dönemde yeterli veri yok."
              />
            ) : (
              <LoadingBlock message="RSI hesaplanıyor…" />
            )}
          </SectionCard>
        ) : null}

        {showMacd ? (
          <SectionCard title="MACD (12, 26, 9)" subtitle="MACD çizgisi, 9 günlük sinyal ve histogram">
            {chartView.indicators.macd ? (
              <MacdSubChart
                labels={chartView.labels}
                macd={chartView.indicators.macd.macd}
                signal={chartView.indicators.macd.signal}
                histogram={chartView.indicators.macd.histogram}
              />
            ) : (
              <LoadingBlock message="MACD hesaplanıyor…" />
            )}
          </SectionCard>
        ) : null}
      </>
    );
  };

  const navigatePeer = (peerTicker: string) => {
    router.replace({ pathname: `/stock/${peerTicker}`, params: { section } } as never);
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.bgPrimary }}>
      <ScrollView
        contentContainerStyle={[
          styles.content,
          { paddingTop: insets.top + Spacing.md, paddingBottom: insets.bottom + Spacing.xxl },
        ]}
        refreshControl={
          <RefreshControl {...pull} tintColor={colors.accent} />
        }
      >
        {/* Top bar */}
        <View style={styles.topBar}>
          <IconButton icon="chevron.left" label="Geri" onPress={() => router.back()} />
          <View style={styles.topActions}>
            <IconButton
              icon="magnifyingglass"
              label="Başka hisse ara"
              onPress={() => router.push("/search" as never)}
            />
            {assistant.data?.enabled ? (
              <IconButton
                icon="bubble.left.and.text.bubble.right"
                label={`${ticker} hakkında asistana sor`}
                onPress={() => router.push({ pathname: "/asistan", params: { ticker, section } } as never)}
              />
            ) : null}
            <IconButton
              icon="bell"
              label={`${ticker} için alarm kur`}
              onPress={() => router.push({ pathname: "/alarmlar", params: { ticker } } as never)}
            />
            <IconButton
              icon={isWatched ? "star.fill" : "star"}
              label={isWatched ? `${ticker} takipten çıkar` : `${ticker} takip listesine ekle`}
              variant={isWatched ? "accent" : "filled"}
              tint={isWatched ? colors.warn : colors.accent}
              onPress={() => {
                if (isWatched) {
                  haptic.light();
                  removeTickerFromWatchlist(ticker, activeWatchlist?.id);
                } else {
                  announceWatchlistAdd(addTickerToWatchlist(ticker, activeWatchlist?.id));
                }
              }}
            />
          </View>
        </View>

        {/* Identity & Live Quote Header */}
        <View style={styles.hero}>
          <View style={styles.heroIdentity}>
            <View style={{ flex: 1, gap: 1 }}>
              <Text style={[styles.ticker, { color: colors.textPrimary }]} accessibilityRole="header">
                {ticker}
              </Text>
              <Text style={{ color: colors.textSecondary, fontSize: FontSize.sm }} numberOfLines={1}>
                {overview.data?.name ?? (overview.status === "loading" ? "Şirket bilgisi yükleniyor…" : EMPTY_VALUE)}
              </Text>
            </View>
          </View>
          {overview.data?.profile?.sector || overview.data?.profile?.market ? (
            <View style={styles.heroTags}>
              {[overview.data.profile.sector, overview.data.profile.market]
                .filter((t): t is string => Boolean(t))
                .map((tag) => (
                  <View key={tag} style={[styles.heroTag, { backgroundColor: colors.fill }]}>
                    <Text style={{ color: colors.textSecondary, fontSize: 11, fontWeight: "500" }} numberOfLines={1}>
                      {trTitleCase(tag)}
                    </Text>
                  </View>
                ))}
            </View>
          ) : null}

          {overview.status === "loading" && !overview.data ? (
            <View style={{ gap: 8, marginTop: 4 }}>
              <Skeleton width={170} height={34} radius={8} />
              <Skeleton width={120} height={12} />
            </View>
          ) : (
            <View style={styles.heroPriceRow}>
              <Text style={[styles.heroPrice, { color: colors.textPrimary }]} numberOfLines={1} adjustsFontSizeToFit>
                {formatPrice(quote?.last)}
              </Text>
              <Text style={[styles.heroChange, { color: priceTone }]}>
                {changeAmount !== null || changePct !== null
                  ? `${formatSignedPrice(changeAmount)}  ${formatSignedPercent(changePct)}`
                  : EMPTY_VALUE}
                <Text style={{ color: colors.textMuted, fontWeight: "400" }}>  bugün</Text>
              </Text>
            </View>
          )}

          <FreshnessBanner
            status={overview.status}
            fetchedAt={overview.fetchedAt}
            dataAsOf={quote?.updatedAt ?? null}
            delayMinutes={quote?.delayMinutes ?? 15}
            source={quote?.source ?? "Borsa İstanbul"}
            refreshing={overview.refreshing}
            error={overview.error}
            onRetry={overview.reload}
          />
        </View>

        {overview.status === "error" && !overview.data ? (
          <ErrorCard
            title={`${ticker} verisi alınamadı`}
            message={overview.error ?? "Sunucuya ulaşılamadı."}
            onRetry={overview.reload}
          />
        ) : null}

        {/* Section Tabs: Genel · Teknik · Temel · Analiz */}
        <SegmentedControl options={SECTIONS} value={section} onChange={setSection} />

        {/* GENEL */}
        {section === "hisse" ? (
          <>
            {renderPriceChartCard(false)}
            <QuoteStatsPanel
              quote={quote}
              fastInfo={overview.data?.fastInfo ?? null}
              ratios={overview.data?.ratios ?? null}
            />
            <StockNoteCard ticker={ticker} />
            {gate(extras, "KAP, haber, temettü ve analist verileri yükleniyor…", "Ek veriler alınamadı", () => (
              <>
                {partialFailure(
                  [...extrasFailed].filter((p) => p !== "earnings"),
                  extras.reload,
                )}
                {!extrasFailed.has("analyst") ? (
                  <AnalystPanel analyst={extras.data?.analyst ?? null} currentPrice={quote?.last ?? null} />
                ) : null}
                {!extrasFailed.has("dividends") ? (
                  <DividendsPanel
                    dividends={extras.data?.dividends ?? []}
                    currentPrice={quote?.last ?? null}
                    currentShares={overview.data?.fastInfo?.shares ?? null}
                  />
                ) : null}
                {!(extrasFailed.has("kap") && extrasFailed.has("news")) ? (
                  <KapAndNewsPanel
                    ticker={ticker}
                    kap={extrasFailed.has("kap") ? null : (extras.data?.kap ?? [])}
                    news={extrasFailed.has("news") ? null : (extras.data?.news ?? [])}
                  />
                ) : null}
              </>
            ))}
            <PeersPanel ticker={ticker} />
          </>
        ) : null}

        {/* TEKNİK */}
        {section === "teknik" ? (
          <>
            {renderPriceChartCard(true)}
            {renderIndicatorSubPanels()}
            {technical.status === "loading" && !technical.data ? (
              <LoadingBlock message="Teknik sinyaller ve pivot seviyeleri yükleniyor…" />
            ) : technical.status === "error" && !technical.data ? (
              <ErrorCard
                title="Teknik analiz alınamadı"
                message={technical.error ?? "Bağlantı hatası."}
                onRetry={technical.reload}
              />
            ) : (
              <>
                {technical.status === "stale" ? (
                  <FreshnessBanner
                    status={technical.status}
                    fetchedAt={technical.fetchedAt}
                    error={technical.error}
                    refreshing={technical.refreshing}
                    onRetry={technical.reload}
                  />
                ) : null}
                {technicalPanels()}
              </>
            )}
          </>
        ) : null}

        {/* TEMEL */}
        {section === "temel" ? (
          <>
            {ratiosGate(() => <RatiosPanel ratios={overview.data?.ratios ?? null} />)}
            <FinancialStatementsPanel
              kind={statementKind}
              onKindChange={(k) => {
                setStatementKind(k);
                setShowAllCashflow(false);
              }}
              quarterly={statementQuarterly}
              onQuarterlyChange={setStatementQuarterly}
              discrete={statementDiscrete}
              onDiscreteChange={setStatementDiscrete}
              showAllCashflow={showAllCashflow}
              onToggleAllCashflow={() => setShowAllCashflow((v) => !v)}
              status={statement.status}
              table={statement.data}
              error={statement.error}
              onRetry={statement.reload}
            />
            {gate(
              fundamentalsExtras,
              "Ortaklık yapısı ve sektör karşılaştırması yükleniyor…",
              "Sektör ve ortaklık verisi alınamadı",
              () => (
                <>
                  {partialFailure([...fundFailed], fundamentalsExtras.reload)}
                  {!fundFailed.has("sector") ? (
                    <SectorComparisonPanel
                      sector={fundamentalsExtras.data?.sector ?? null}
                      currentTicker={ticker}
                      onSelectPeer={navigatePeer}
                    />
                  ) : null}
                  <ProfileAndHoldersPanel
                    profile={overview.data?.profile ?? null}
                    holders={fundamentalsExtras.data?.holders ?? []}
                    earnings={extras.data?.earnings ?? []}
                  />
                </>
              ),
            )}
            {gate(extras, "Temettü ve bilanço tarihleri yükleniyor…", "Temettü verisi alınamadı", () => (
              <>
                {partialFailure(
                  [...extrasFailed].filter((p) => p === "dividends" || p === "earnings"),
                  extras.reload,
                )}
                {!extrasFailed.has("dividends") ? (
                  <DividendsPanel
                    dividends={extras.data?.dividends ?? []}
                    currentPrice={quote?.last ?? null}
                    currentShares={overview.data?.fastInfo?.shares ?? null}
                  />
                ) : null}
              </>
            ))}
          </>
        ) : null}

        {/* ANALİZ (Kombine Temel + Teknik) */}
        {section === "analiz" ? (
          <>
            <SectionCard
              title="Birleşik Analiz Özeti"
              subtitle={`Aynı hisse (${ticker}) için temel ve teknik görünüm`}
            >
              <View style={styles.combinedTiles}>
                <MetricTile
                  label="Teknik Özet"
                  value={signalLabelTr(technical.data?.signals?.summary?.level ?? null)}
                  subValue={
                    technical.data?.signals?.summary
                      ? `Al ${technical.data.signals.summary.buy ?? EMPTY_VALUE} · Sat ${technical.data.signals.summary.sell ?? EMPTY_VALUE}`
                      : technicalFailed.has("signals")
                        ? "Alınamadı"
                        : tileState(technical)
                  }
                  tone={
                    technical.data?.signals?.summary?.level === "buy" ||
                    technical.data?.signals?.summary?.level === "strongBuy"
                      ? "up"
                      : technical.data?.signals?.summary?.level === "sell" ||
                          technical.data?.signals?.summary?.level === "strongSell"
                        ? "down"
                        : "default"
                  }
                />
                <MetricTile
                  label="Analist Görüşü"
                  value={
                    extras.data?.analyst?.level
                      ? signalLabelTr(extras.data.analyst.level)
                      : extras.data?.analyst?.raw ?? EMPTY_VALUE
                  }
                  subValue={
                    ratingUpside !== null
                      ? `Potansiyel ${formatSignedPercent(ratingUpside, 1)}`
                      : extrasFailed.has("analyst")
                        ? "Alınamadı"
                        : tileState(extras)
                  }
                />
                <MetricTile
                  label="RSI (14)"
                  value={formatNumber(chartView.latestRsi, 1)}
                  subValue={`Dönem: ${PERIODS.find((p) => p.id === period)?.label ?? period}`}
                />
                <MetricTile
                  label="F/K · PD/DD"
                  // The multiples at the latest price first, the ones the scorecard uses.
                  value={`${formatNumber(positiveMultiple(overview.data?.fastInfo?.pe ?? overview.data?.ratios?.values.pe_ratio), 1)} · ${formatNumber(positiveMultiple(overview.data?.fastInfo?.pb ?? overview.data?.ratios?.values.pb_ratio), 2)}`}
                  subValue={
                    overview.data?.fastInfo?.pe != null
                      ? overview.data.fastInfo.peSource === "provider"
                        ? "F/K veri sağlayıcısından"
                        : "Fiyat piyasadan, kâr KAP tablolarından"
                      : overview.data?.ratios?.mainPeriod?.label ?? null
                  }
                />
              </View>
            </SectionCard>

            {ratiosGate(() => (
              <ScorecardPanel
                ratios={overview.data?.ratios ?? null}
                fastInfo={overview.data?.fastInfo ?? null}
                inflation={overview.data?.inflation ?? null}
              />
            ))}
            {renderPriceChartCard(true)}
            {renderIndicatorSubPanels()}
            {overview.data && !ratiosFailed ? <RatiosPanel ratios={overview.data.ratios} compact /> : null}
            {gate(fundamentalsExtras, "Sektör karşılaştırması yükleniyor…", "Sektör verisi alınamadı", () =>
              fundFailed.has("sector") ? (
                partialFailure(["sector"], fundamentalsExtras.reload)
              ) : (
                <SectorComparisonPanel
                  sector={fundamentalsExtras.data?.sector ?? null}
                  currentTicker={ticker}
                  onSelectPeer={navigatePeer}
                />
              ),
            )}
            {gate(technical, "Teknik sinyaller ve pivot seviyeleri yükleniyor…", "Teknik analiz alınamadı", () =>
              technicalPanels(6),
            )}
          </>
        ) : null}
      </ScrollView>
      <StatusBarScrim />

      {/* Indicator Settings Bottom Sheet */}
      <BottomSheetModal
        visible={indicatorSheetOpen}
        onClose={() => setIndicatorSheetOpen(false)}
        title="Gösterge ayarları"
        subtitle={`${ticker} · Seçilenler grafiğe çizilir`}
      >
        <SheetScrollView
          contentContainerStyle={[
            styles.sheetList,
            { paddingBottom: Math.max(insets.bottom, Spacing.lg) },
          ]}
        >
          {MOBILE_INDICATORS.map((label) => {
            const on = activeIndicators.includes(label);
            const description =
              label === "SMA 20"
                ? "Fiyat grafiği üstü 20 bar basit ortalama"
                : label === "EMA 50"
                  ? "Fiyat grafiği üstü 50 bar üstel ortalama"
                  : label === "Bollinger 20 2"
                    ? "20 bar ortalama ± 2 standart sapma bandı"
                    : label === "RSI 14"
                      ? "Alt grafikte 14 bar Wilder RSI (30 / 70)"
                      : "Alt grafikte MACD çizgisi, sinyal ve histogram";
            return (
              <TouchableOpacity
                key={label}
                style={[
                  styles.optionRow,
                  {
                    backgroundColor: on ? colors.accentLight : colors.bgSecondary,
                    borderColor: on ? colors.accent : colors.border,
                  },
                ]}
                onPress={() => toggleIndicator(label)}
                accessibilityRole="button"
              >
                <View style={{ gap: 2 }}>
                  <Text
                    style={{
                      color: on ? colors.accent : colors.textPrimary,
                      fontSize: FontSize.md,
                      fontWeight: on ? "700" : "500",
                    }}
                  >
                    {on ? "✓ " : ""}
                    {label}
                  </Text>
                  <Text style={{ color: colors.textMuted, fontSize: 11 }}>{description}</Text>
                </View>
              </TouchableOpacity>
            );
          })}
        </SheetScrollView>
      </BottomSheetModal>
    </View>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: Spacing.lg, gap: Spacing.md },
  topBar: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  topActions: { flexDirection: "row", gap: Spacing.sm },
  hero: { gap: Spacing.sm, paddingTop: Spacing.xs },
  heroIdentity: { flexDirection: "row", alignItems: "center", gap: Spacing.md },
  heroTags: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  heroTag: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: BorderRadius.sm, maxWidth: 260 },
  ticker: { fontSize: 24, fontWeight: "700", letterSpacing: 0.2 },
  heroPriceRow: { gap: 2, marginTop: 4 },
  heroPrice: { fontSize: 36, fontWeight: "700", letterSpacing: -0.5, fontVariant: ["tabular-nums"] },
  heroChange: { fontSize: FontSize.md, fontWeight: "600", fontVariant: ["tabular-nums"] },
  chartMode: { width: 120 },
  periodRow: { gap: Spacing.sm, paddingVertical: 2 },
  combinedTiles: { flexDirection: "row", flexWrap: "wrap", gap: Spacing.sm },
  sheetList: { paddingHorizontal: Spacing.lg, gap: Spacing.sm },
  optionRow: {
    paddingHorizontal: Spacing.lg,
    paddingVertical: Spacing.md,
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
  },
});
