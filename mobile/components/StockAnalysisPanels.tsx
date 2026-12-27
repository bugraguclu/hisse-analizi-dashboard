import React from "react";
import { Linking, ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import type { NewsItem } from "../../dashboard/src/components/news/model.ts";
import type { CompanySectorOut, SectorMetricKey } from "../../dashboard/src/types/index.ts";
import {
  EMPTY_VALUE,
  formatCompactCount,
  formatCompactTry,
  formatIstanbulDate,
  formatIstanbulDateTime,
  formatMillions,
  formatNumber,
  formatPercent,
  formatPrice,
  formatRatio,
  formatSignedPercent,
  statementRowDecimals,
} from "../lib/format";
import {
  analystUpside,
  CASHFLOW_SUMMARY_ITEMS,
  computeTrailingDividendYield,
  isStatementEmphasisLine,
  positiveMultiple,
  signalLabelTr,
  type AnalystSummary,
  type CompanyProfile,
  type DividendItem,
  type EarningsItem,
  type HolderItem,
  type MovingAverageCross,
  type MovingAverageRow,
  type ParsedTechnicalSignals,
  type PivotLevels,
  type RatioKey,
  type RatioSet,
  type SignalGroup,
  type SignalLevel,
  type StatementTable,
  type StockFastInfo,
  type StockKapItem,
  type StockQuote,
  type TimeframeSignal,
} from "../lib/stockParsers";
import type { StatementKind, StockExtrasPart } from "../lib/api";
import {
  buildScorecard,
  extremeAreas,
  MIN_AREAS,
  type AreaId,
  type InflationByMonth,
  type MetricId,
  type Scorecard,
  type ScoredArea,
  type ScoredMetric,
} from "../lib/scorecard";
import { BorderRadius, FontSize, Spacing, useThemeColors, type ThemeColors } from "../lib/theme";
import { NewsList } from "./NewsList";
import { EmptyCard, ErrorCard, LoadingBlock, MetricTile, SectionCard } from "./StatusViews";
import { trUpper } from "./ui";

export function signalColor(level: SignalLevel | null, colors: ThemeColors): string {
  if (level === "strongBuy" || level === "buy") return colors.up;
  if (level === "strongSell" || level === "sell") return colors.down;
  if (level === "neutral") return colors.warn;
  return colors.textMuted;
}

export function QuoteStatsPanel({
  quote,
  fastInfo,
  ratios,
}: {
  quote: StockQuote | null;
  fastInfo: StockFastInfo | null;
  ratios: RatioSet | null;
}) {
  // Same order as the Analiz tab: the multiples at the latest price first.
  const pe = positiveMultiple(fastInfo?.pe ?? ratios?.values.pe_ratio);
  const pb = positiveMultiple(fastInfo?.pb ?? ratios?.values.pb_ratio);
  const dayRange =
    quote?.low != null && quote?.high != null
      ? `${formatNumber(quote.low)} – ${formatNumber(quote.high)}`
      : EMPTY_VALUE;
  const yearRange =
    fastInfo?.yearLow != null && fastInfo?.yearHigh != null
      ? `${formatNumber(fastInfo.yearLow)} – ${formatNumber(fastInfo.yearHigh)}`
      : EMPTY_VALUE;

  return (
    <SectionCard title="Günlük İşlem ve Özet">
      <View style={styles.tileGrid}>
        <MetricTile label="Açılış" value={formatPrice(quote?.open ?? fastInfo?.open)} />
        <MetricTile label="Önceki kapanış" value={formatPrice(quote?.prevClose ?? fastInfo?.prevClose)} />
        <MetricTile label="Gün aralığı" value={dayRange} />
        <MetricTile label="52 hafta aralığı" value={yearRange} />
        <MetricTile
          label="İşlem hacmi"
          value={
            fastInfo?.amount != null
              ? formatCompactTry(fastInfo.amount)
              : formatCompactCount(quote?.volume ?? fastInfo?.volume)
          }
          subValue={fastInfo?.amount != null && quote?.volume != null ? `${formatCompactCount(quote.volume)} lot` : null}
        />
        <MetricTile label="Piyasa değeri" value={formatCompactTry(quote?.marketCap ?? fastInfo?.marketCap)} />
        <MetricTile label="F/K" value={formatRatio(pe)} />
        <MetricTile label="PD/DD" value={formatRatio(pb)} />
      </View>
    </SectionCard>
  );
}

export function AnalystPanel({
  analyst,
  currentPrice,
}: {
  analyst: AnalystSummary | null;
  currentPrice: number | null;
}) {
  const colors = useThemeColors();
  if (!analyst) {
    return (
      <SectionCard title="Analist Görüşü ve Hedef Fiyat">
        <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
          Bu hisse için güncel analist hedef fiyatı bulunmuyor.
        </Text>
      </SectionCard>
    );
  }
  // Each target is shown with its own upside: the two come from different sources.
  const targets = [
    analyst.mean !== null
      ? { label: "Ortalama hedef", value: analyst.mean }
      : analyst.median !== null
        ? { label: "Medyan hedef", value: analyst.median }
        : null,
    analyst.target !== null ? { label: "İş Yatırım hedefi", value: analyst.target } : null,
  ].filter((target) => target !== null);

  return (
    <SectionCard
      title="Analist Görüşü ve Hedef Fiyat"
      subtitle={analyst.analysts != null ? `${formatNumber(analyst.analysts, 0)} analist tahmini` : null}
    >
      <View style={styles.tileGrid}>
        <MetricTile
          label="Öneri"
          value={analyst.level ? signalLabelTr(analyst.level) : analyst.raw ?? EMPTY_VALUE}
          tone={
            analyst.level === "buy" || analyst.level === "strongBuy"
              ? "up"
              : analyst.level === "sell" || analyst.level === "strongSell"
                ? "down"
                : "default"
          }
        />
        {targets.map(({ label, value }) => {
          const upside = analystUpside(analyst, value, currentPrice);
          return (
            <MetricTile
              key={label}
              label={label}
              value={formatPrice(value)}
              subValue={upside != null ? `Potansiyel: ${formatSignedPercent(upside, 1)}` : null}
              tone={upside != null ? (upside >= 0 ? "up" : "down") : "default"}
            />
          );
        })}
        <MetricTile label="En düşük hedef" value={formatPrice(analyst.low)} />
        <MetricTile label="En yüksek hedef" value={formatPrice(analyst.high)} />
      </View>
    </SectionCard>
  );
}

export function DividendsPanel({
  dividends,
  currentPrice,
  currentShares,
}: {
  dividends: readonly DividendItem[];
  currentPrice: number | null;
  currentShares: number | null;
}) {
  const colors = useThemeColors();
  const trailing = computeTrailingDividendYield(dividends, currentPrice, currentShares);

  return (
    <SectionCard
      title="Temettü Geçmişi"
      subtitle={
        trailing.count > 0
          ? `Son 12 ay: ${formatPrice(trailing.perShare)} (${formatPercent(trailing.yieldPct)} verim)`
          : null
      }
    >
      {dividends.length === 0 ? (
        <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
          Kayıtlı nakit temettü ödemesi bulunamadı.
        </Text>
      ) : (
        <View style={styles.tableWrap}>
          <View style={[styles.tableHeader, { borderBottomColor: colors.border }]}>
            <Text style={[styles.th, { flex: 1.2, color: colors.textMuted }]}>Tarih</Text>
            <Text style={[styles.th, styles.numCol, { color: colors.textMuted }]}>Brüt (₺)</Text>
            <Text style={[styles.th, styles.numCol, { color: colors.textMuted }]}>Net (₺)</Text>
            <Text style={[styles.th, styles.numCol, { color: colors.textMuted }]}>Oran</Text>
          </View>
          {dividends.slice(0, 6).map((item, idx, all) => (
            <View key={`${item.date}-${idx}`} style={[styles.tableRow, { borderBottomColor: colors.border }, idx === all.length - 1 && styles.lastRow]}>
              <Text style={[styles.td, { flex: 1.2, color: colors.textPrimary }]}>
                {formatIstanbulDate(item.date)}
              </Text>
              <Text style={[styles.td, styles.numCol, { color: colors.textPrimary }]}>
                {formatNumber(item.grossPerShare, 2)}
              </Text>
              <Text style={[styles.td, styles.numCol, { color: colors.textSecondary }]}>
                {formatNumber(item.netPerShare, 2)}
              </Text>
              <Text style={[styles.td, styles.numCol, { color: colors.textSecondary }]}>
                {formatPercent(item.grossRate, 1)}
              </Text>
            </View>
          ))}
        </View>
      )}
    </SectionCard>
  );
}

const SEVERITY_LABELS: Record<string, string> = { HIGH: "Yüksek önem", WATCH: "Takip", INFO: "Bilgi" };

export function KapAndNewsPanel({
  ticker,
  kap,
  news,
}: {
  ticker: string;
  /** `null` when the request failed: the section is left out instead of claiming there is nothing. */
  kap: readonly StockKapItem[] | null;
  news: readonly NewsItem[] | null;
}) {
  const colors = useThemeColors();
  const openUrl = (url: string | null) => {
    if (!url) return;
    void Linking.openURL(url).catch(() => undefined);
  };

  return (
    <>
      {kap ? (
        <SectionCard title="KAP Bildirimleri" subtitle={kap.length > 0 ? `Son ${kap.length} kayıt` : null}>
          {kap.length === 0 ? (
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
              Yakın dönem KAP bildirimi bulunamadı.
            </Text>
          ) : (
            <View style={styles.listWrap}>
              {kap.slice(0, 6).map((item, idx, all) => (
                <TouchableOpacity
                  key={item.id ?? `${item.time}-${idx}`}
                  disabled={!item.url}
                  onPress={() => openUrl(item.url)}
                  style={[styles.feedRow, { borderBottomColor: colors.border }, idx === all.length - 1 && styles.lastRow]}
                >
                  <View style={styles.feedMeta}>
                    <Text style={{ color: colors.textMuted, fontSize: 11 }}>
                      {formatIstanbulDateTime(item.publishedAt ?? item.time)}
                    </Text>
                    {item.severity ? (
                      <Text
                        style={{
                          fontSize: 10,
                          fontWeight: "700",
                          color:
                            item.severity === "HIGH" ? colors.down : item.severity === "WATCH" ? colors.warn : colors.accent,
                        }}
                      >
                        {SEVERITY_LABELS[item.severity] ?? item.severity}
                      </Text>
                    ) : null}
                  </View>
                  <Text style={{ color: colors.textPrimary, fontSize: FontSize.sm }} numberOfLines={2}>
                    {item.summary ?? item.title}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>
          )}
        </SectionCard>
      ) : null}

      {news ? (
        <SectionCard title="Şirket Haberleri">
          {news.length === 0 ? (
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
              Son 72 saatte kayıtlı şirket haberi bulunamadı.
            </Text>
          ) : (
            <View style={styles.newsList}>
              <NewsList items={news} hideTicker={ticker} />
            </View>
          )}
        </SectionCard>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------------------------
// Technical Analysis Panels
// ---------------------------------------------------------------------------

function SignalVoteRow({ label, group, isLast = false }: { label: string; group: SignalGroup | null; isLast?: boolean }) {
  const colors = useThemeColors();
  const toneColor = signalColor(group?.level ?? null, colors);
  return (
    <View style={[styles.voteRow, { borderBottomColor: colors.border }, isLast && styles.lastRow]}>
      <Text style={{ color: colors.textPrimary, fontSize: FontSize.sm, fontWeight: "600", flex: 1 }}>
        {label}
      </Text>
      <View style={styles.voteCounts}>
        <Text style={{ color: colors.up, fontSize: 11, fontVariant: ["tabular-nums"] }}>
          Al {group?.buy ?? EMPTY_VALUE}
        </Text>
        <Text style={{ color: colors.textMuted, fontSize: 11, fontVariant: ["tabular-nums"] }}>
          Nötr {group?.neutral ?? EMPTY_VALUE}
        </Text>
        <Text style={{ color: colors.down, fontSize: 11, fontVariant: ["tabular-nums"] }}>
          Sat {group?.sell ?? EMPTY_VALUE}
        </Text>
      </View>
      <View style={[styles.signalBadge, { borderColor: toneColor }]}>
        <Text style={{ color: toneColor, fontSize: 11, fontWeight: "700" }}>
          {signalLabelTr(group?.level ?? null)}
        </Text>
      </View>
    </View>
  );
}

export function TechnicalSummaryPanel({
  signals,
  timeframes,
  failed,
}: {
  signals: ParsedTechnicalSignals | null;
  timeframes: readonly TimeframeSignal[];
  /** Cards whose request failed are left out instead of claiming there is no data. */
  failed: ReadonlySet<StockExtrasPart>;
}) {
  const colors = useThemeColors();

  return (
    <>
      {failed.has("signals") ? null : (
        <SectionCard
          title="Teknik Özet"
          subtitle={signals?.interval ? `Zaman dilimi: ${signals.interval}` : "Günlük TradingView teknik derecelendirmesi"}
        >
          {!signals ? (
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
              Teknik derecelendirme verisi bulunamadı.
            </Text>
          ) : (
            <View>
              <SignalVoteRow label="Genel Özet" group={signals.summary} />
              <SignalVoteRow label="Hareketli Ortalamalar" group={signals.movingAverages} />
              <SignalVoteRow label="Osilatörler" group={signals.oscillators} isLast />
            </View>
          )}
        </SectionCard>
      )}

      {timeframes.length > 0 ? (
        <SectionCard title="Zaman Dilimlerine Göre Sinyaller">
          <View style={styles.tfGrid}>
            {timeframes.map((tf) => {
              const level = tf.summary?.level ?? null;
              const col = signalColor(level, colors);
              return (
                <View
                  key={tf.timeframe}
                  style={[
                    styles.tfCell,
                    { backgroundColor: colors.bgSecondary, borderColor: level ? col : colors.border },
                  ]}
                >
                  <Text style={{ color: colors.textMuted, fontSize: 11, fontWeight: "700" }}>
                    {tf.timeframe}
                  </Text>
                  <Text style={{ color: col, fontSize: 11, fontWeight: "700" }} numberOfLines={1}>
                    {signalLabelTr(level)}
                  </Text>
                </View>
              );
            })}
          </View>
        </SectionCard>
      ) : null}
    </>
  );
}

export function MovingAveragesAndPivotsPanel({
  rows,
  lastCross,
  pivots,
  failed,
}: {
  rows: readonly MovingAverageRow[];
  lastCross: MovingAverageCross | null;
  pivots: PivotLevels | null;
  /** Cards whose request failed are left out instead of claiming there is no data. */
  failed: ReadonlySet<StockExtrasPart>;
}) {
  const colors = useThemeColors();

  return (
    <>
      {failed.has("movingAverages") ? null : (
        <SectionCard
          title="Hareketli Ortalamalar"
          subtitle={
            lastCross
              ? `Son kesişim: ${lastCross.type === "golden" ? "Golden Cross" : "Death Cross"}${lastCross.date ? ` (${formatIstanbulDate(lastCross.date)})` : ""}`
              : null
          }
        >
          {rows.length === 0 ? (
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
              Hareketli ortalama tablosu bulunamadı.
            </Text>
          ) : (
            <View style={styles.tableWrap}>
              <View style={[styles.tableHeader, { borderBottomColor: colors.border }]}>
                <Text style={[styles.th, { width: 52, color: colors.textMuted }]}>Dönem</Text>
                <Text style={[styles.th, styles.numCol, { color: colors.textMuted }]}>SMA</Text>
                <Text style={[styles.th, styles.numCol, { color: colors.textMuted }]}>EMA</Text>
                <Text style={[styles.th, { width: 64, textAlign: "right", color: colors.textMuted }]}>Sinyal</Text>
              </View>
              {rows.map((row, idx) => (
                <View key={row.period} style={[styles.tableRow, { borderBottomColor: colors.border }, idx === rows.length - 1 && styles.lastRow]}>
                  <Text style={[styles.td, { width: 52, fontWeight: "600", color: colors.textPrimary }]}>
                    {row.period}
                  </Text>
                  <Text style={[styles.td, styles.numCol, { color: colors.textPrimary }]}>
                    {formatNumber(row.sma)}
                  </Text>
                  <Text style={[styles.td, styles.numCol, { color: colors.textSecondary }]}>
                    {formatNumber(row.ema)}
                  </Text>
                  <Text
                    style={[
                      styles.td,
                      {
                        width: 64,
                        textAlign: "right",
                        fontWeight: "700",
                        color: signalColor(row.smaVote ?? row.emaVote, colors),
                      },
                    ]}
                  >
                    {signalLabelTr(row.smaVote ?? row.emaVote)}
                  </Text>
                </View>
              ))}
            </View>
          )}
        </SectionCard>
      )}

      {failed.has("pivots") ? null : (
        <SectionCard
          title="Pivot, Destek ve Direnç Seviyeleri"
          subtitle={pivots?.sessionDate ? `Seans: ${formatIstanbulDate(pivots.sessionDate)}` : null}
        >
          {!pivots ? (
            <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
              Klasik pivot seviyeleri bulunamadı.
            </Text>
          ) : (
            <View style={styles.pivotGrid}>
              {[
                { label: "Direnç 3 (R3)", value: pivots.r3, tone: "down" as const },
                { label: "Direnç 2 (R2)", value: pivots.r2, tone: "down" as const },
                { label: "Direnç 1 (R1)", value: pivots.r1, tone: "down" as const },
                { label: "Pivot (P)", value: pivots.pivot, tone: "accent" as const },
                { label: "Destek 1 (S1)", value: pivots.s1, tone: "up" as const },
                { label: "Destek 2 (S2)", value: pivots.s2, tone: "up" as const },
                { label: "Destek 3 (S3)", value: pivots.s3, tone: "up" as const },
              ].map((item, idx, all) => (
                <View key={item.label} style={[styles.pivotRow, { borderBottomColor: colors.border }, idx === all.length - 1 && styles.lastRow]}>
                  <Text style={{ color: colors.textSecondary, fontSize: FontSize.sm }}>{item.label}</Text>
                  <Text
                    style={{
                      color:
                        item.tone === "up"
                          ? colors.up
                          : item.tone === "down"
                            ? colors.down
                            : colors.accent,
                      fontSize: FontSize.sm,
                      fontWeight: "700",
                      fontVariant: ["tabular-nums"],
                    }}
                  >
                    {formatPrice(item.value)}
                  </Text>
                </View>
              ))}
            </View>
          )}
        </SectionCard>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Fundamental Analysis Panels
// ---------------------------------------------------------------------------

const RATIO_GROUPS: readonly {
  title: string;
  items: readonly { key: RatioKey; label: string; kind: "ratio" | "pct" }[];
}[] = [
  {
    title: "Değerleme",
    items: [
      { key: "pe_ratio", label: "F/K", kind: "ratio" },
      { key: "pb_ratio", label: "PD/DD", kind: "ratio" },
      { key: "ev_ebitda", label: "FD/FAVÖK", kind: "ratio" },
      { key: "ps_ratio", label: "PD/Satış", kind: "ratio" },
    ],
  },
  {
    title: "Kârlılık",
    items: [
      { key: "roe", label: "Özkaynak Kârlılığı (ROE)", kind: "pct" },
      { key: "roa", label: "Aktif Kârlılığı (ROA)", kind: "pct" },
      { key: "gross_margin", label: "Brüt Kâr Marjı", kind: "pct" },
      { key: "operating_margin", label: "Faaliyet Marjı", kind: "pct" },
      { key: "ebitda_margin", label: "FAVÖK Marjı", kind: "pct" },
      { key: "net_margin", label: "Net Kâr Marjı", kind: "pct" },
    ],
  },
  {
    title: "Finansal Yapı ve Büyüme",
    items: [
      { key: "current_ratio", label: "Cari Oran", kind: "ratio" },
      { key: "debt_to_equity", label: "Yükümlülük / Özkaynak", kind: "ratio" },
      { key: "net_debt_ebitda", label: "Net Borç / FAVÖK", kind: "ratio" },
      { key: "revenue_growth_yoy", label: "Hasılat Büyümesi (YoY)", kind: "pct" },
      { key: "net_income_growth_yoy", label: "Net Kâr Büyümesi (YoY)", kind: "pct" },
    ],
  },
];

export function RatiosPanel({ ratios, compact = false }: { ratios: RatioSet | null; compact?: boolean }) {
  const colors = useThemeColors();
  const periodSubtitle = ratios?.mainPeriod
    ? `Dönem: ${ratios.mainPeriod.label}${ratios.mainPeriod.ttm ? " · TTM (son 12 ay)" : ""}`
    : null;

  return (
    <SectionCard title="Finansal Oranlar" subtitle={periodSubtitle}>
      {!ratios ? (
        <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
          Finansal oran verisi bulunamadı.
        </Text>
      ) : (
        <View style={{ gap: Spacing.md }}>
          {(compact ? RATIO_GROUPS.slice(0, 2) : RATIO_GROUPS).map((group) => (
            <View key={group.title} style={{ gap: Spacing.xs }}>
              <Text style={[styles.subGroupTitle, { color: colors.textMuted }]}>
                {trUpper(group.title)}
              </Text>
              <View style={styles.tileGrid}>
                {group.items.map((item) => {
                  const val = ratios.values[item.key];
                  const rowPeriod = ratios.periods[item.key];
                  const differs =
                    rowPeriod &&
                    ratios.mainPeriod &&
                    rowPeriod.label !== ratios.mainPeriod.label;
                  return (
                    <MetricTile
                      key={item.key}
                      label={item.label}
                      value={item.kind === "pct" ? formatPercent(val, 1) : formatRatio(val, 2)}
                      subValue={differs ? rowPeriod.label : null}
                    />
                  );
                })}
              </View>
            </View>
          ))}
        </View>
      )}
    </SectionCard>
  );
}

export function FinancialStatementsPanel({
  kind,
  onKindChange,
  quarterly,
  onQuarterlyChange,
  discrete,
  onDiscreteChange,
  showAllCashflow,
  onToggleAllCashflow,
  status,
  table,
  error,
  onRetry,
}: {
  kind: StatementKind;
  onKindChange: (kind: StatementKind) => void;
  quarterly: boolean;
  onQuarterlyChange: (quarterly: boolean) => void;
  discrete: boolean;
  onDiscreteChange: (discrete: boolean) => void;
  showAllCashflow: boolean;
  onToggleAllCashflow: () => void;
  status: "loading" | "ready" | "empty" | "stale" | "error";
  table: StatementTable | null;
  error: string | null;
  onRetry: () => void;
}) {
  const colors = useThemeColors();
  const isFlow = kind !== "balance";
  const canDiscrete = Boolean(isFlow && quarterly && table?.cumulative === true && table.discreteRows);
  const showDiscrete = canDiscrete && discrete;
  const allRows = (showDiscrete ? table?.discreteRows : table?.rows) ?? [];
  const summaryRows = kind === "cashflow" ? allRows.filter((r) => CASHFLOW_SUMMARY_ITEMS.has(r.label)) : [];
  const rows =
    kind === "cashflow" && !showAllCashflow && summaryRows.length > 0 ? summaryRows : allRows;

  return (
    <SectionCard
      title="Finansal Tablolar"
      subtitle={`Birim: ${table?.unitLabel ?? "Milyon ₺"}${quarterly ? (showDiscrete ? " · Tek çeyrek" : isFlow ? " · Kümülatif ara dönem" : " · Ara dönem") : " · Yıllık"}`}
    >
      {/* Statement type selector */}
      <View style={styles.segmentRow}>
        {(
          [
            { id: "income", label: "Gelir" },
            { id: "balance", label: "Bilanço" },
            { id: "cashflow", label: "Nakit Akışı" },
          ] as const
        ).map((opt) => {
          const active = kind === opt.id;
          return (
            <TouchableOpacity
              key={opt.id}
              style={[
                styles.segmentBtn,
                {
                  backgroundColor: active ? colors.accentLight : colors.bgSecondary,
                  borderColor: active ? colors.accent : colors.border,
                },
              ]}
              onPress={() => onKindChange(opt.id)}
              accessibilityRole="button"
            >
              <Text
                style={{
                  color: active ? colors.accent : colors.textSecondary,
                  fontSize: FontSize.xs,
                  fontWeight: active ? "700" : "500",
                }}
              >
                {opt.label}
              </Text>
            </TouchableOpacity>
          );
        })}
      </View>

      {/* Annual / Quarterly + Discrete toggle */}
      <View style={styles.segmentRow}>
        {[
          { val: false, label: "Yıllık" },
          { val: true, label: "Çeyreklik" },
        ].map((opt) => {
          const active = quarterly === opt.val;
          return (
            <TouchableOpacity
              key={opt.label}
              style={[
                styles.segmentBtn,
                {
                  backgroundColor: active ? colors.accentLight : colors.bgSecondary,
                  borderColor: active ? colors.accent : colors.border,
                },
              ]}
              onPress={() => onQuarterlyChange(opt.val)}
              accessibilityRole="button"
            >
              <Text
                style={{
                  color: active ? colors.accent : colors.textSecondary,
                  fontSize: FontSize.xs,
                  fontWeight: active ? "700" : "500",
                }}
              >
                {opt.label}
              </Text>
            </TouchableOpacity>
          );
        })}
        {canDiscrete ? (
          <TouchableOpacity
            style={[
              styles.segmentBtn,
              {
                backgroundColor: discrete ? colors.accentLight : colors.bgSecondary,
                borderColor: discrete ? colors.accent : colors.border,
              },
            ]}
            onPress={() => onDiscreteChange(!discrete)}
            accessibilityRole="button"
          >
            <Text
              style={{
                color: discrete ? colors.accent : colors.textSecondary,
                fontSize: FontSize.xs,
                fontWeight: discrete ? "700" : "500",
              }}
            >
              {discrete ? "Tek çeyrek ✓" : "Kümülatif"}
            </Text>
          </TouchableOpacity>
        ) : null}
      </View>

      {status === "loading" && !table ? (
        <LoadingBlock message="Finansal tablo yükleniyor…" />
      ) : status === "error" && !table ? (
        <ErrorCard
          title="Finansal tablo alınamadı"
          message={error ?? "Bağlantı hatası."}
          onRetry={onRetry}
        />
      ) : table?.unavailable ? (
        <EmptyCard
          title="Bu şirket için tablo yayımlanmıyor"
          message="Bankacılık veya finans şirketlerinde nakit akış tablosu standart KAP formatında yer almayabilir."
        />
      ) : !table || rows.length === 0 ? (
        <EmptyCard
          title="Tablo verisi bulunamadı"
          message="Seçilen dönem için finansal tablo satırı bulunamadı."
        />
      ) : (
        <>
          <ScrollView horizontal showsHorizontalScrollIndicator>
            <View style={{ minWidth: "100%" }}>
              <View style={[styles.tableHeader, { borderBottomColor: colors.border }]}>
                <Text style={[styles.th, { width: 156, color: colors.textMuted }]}>Kalem (Milyon ₺)</Text>
                {table.periods.map((p) => {
                  const main =
                    !quarterly && p.month === 12 && p.year
                      ? String(p.year)
                      : p.year && p.month
                        ? `${p.year}/${String(p.month).padStart(2, "0")}`
                        : p.key;
                  const sub =
                    quarterly && isFlow && p.month
                      ? showDiscrete || table.cumulative === false
                        ? `Ç${Math.ceil(p.month / 3)}`
                        : `${p.months ?? p.month} ay`
                      : null;
                  return (
                    <View key={p.key} style={styles.periodHeaderCell}>
                      <Text style={[styles.th, { textAlign: "right", color: colors.textPrimary }]}>{main}</Text>
                      {sub ? (
                        <Text style={{ fontSize: 9, textAlign: "right", color: colors.textMuted }}>{sub}</Text>
                      ) : null}
                    </View>
                  );
                })}
              </View>

              {rows.map((row, idx) => {
                const bold = isStatementEmphasisLine(row.label);
                const decimals = statementRowDecimals(row.values);
                return (
                  <View
                    key={`${row.label}-${idx}`}
                    style={[styles.tableRow, { borderBottomColor: colors.border }, idx === rows.length - 1 && styles.lastRow]}
                  >
                    <Text
                      style={[
                        styles.td,
                        {
                          width: 156,
                          paddingLeft: row.depth * 8,
                          color: bold ? colors.textPrimary : colors.textSecondary,
                          fontWeight: bold ? "700" : "400",
                        },
                      ]}
                      numberOfLines={2}
                    >
                      {row.label}
                    </Text>
                    {row.values.map((val, cIdx) => (
                      <Text
                        key={cIdx}
                        style={[
                          styles.td,
                          styles.periodValCell,
                          {
                            color: bold ? colors.textPrimary : colors.textSecondary,
                            fontWeight: bold ? "700" : "400",
                          },
                        ]}
                      >
                        {formatMillions(val, decimals)}
                      </Text>
                    ))}
                  </View>
                );
              })}
            </View>
          </ScrollView>

          {kind === "cashflow" && summaryRows.length > 0 && allRows.length > summaryRows.length ? (
            <TouchableOpacity onPress={onToggleAllCashflow} accessibilityRole="button">
              <Text style={{ color: colors.accent, fontSize: FontSize.xs, fontWeight: "600" }}>
                {showAllCashflow
                  ? "Özet satırları göster"
                  : `Tüm satırları göster (${allRows.length})`}
              </Text>
            </TouchableOpacity>
          ) : null}

          <Text style={{ color: colors.textMuted, fontSize: 11, lineHeight: 16 }}>
            Tüm tutarlar Milyon ₺ cinsindendir.{table.source ? ` Kaynak: ${table.source}.` : ""}
            {table.notes.length > 0 ? ` ${table.notes.join(" ")}` : ""}
          </Text>
        </>
      )}
    </SectionCard>
  );
}

/** The company facts that are known, in reading order. */
function profileRows(profile: CompanyProfile): { label: string; value: string; link?: boolean }[] {
  return [
    { label: "Unvan", value: profile.legalName },
    { label: "Sektör", value: profile.sector },
    { label: "Pazar", value: profile.market },
    { label: "Web", value: profile.website, link: true },
  ].flatMap((row) => (row.value ? [{ ...row, value: row.value }] : []));
}

export function ProfileAndHoldersPanel({
  profile,
  holders,
  earnings,
}: {
  profile: CompanyProfile | null;
  holders: readonly HolderItem[];
  earnings: readonly EarningsItem[];
}) {
  const colors = useThemeColors();

  return (
    <>
      {profile ? (
        <SectionCard title="Şirket Profili">
          <View style={styles.kvList}>
            {profileRows(profile).map((row, idx, all) => (
              <View key={row.label} style={[styles.kvRow, { borderBottomColor: colors.border }, idx === all.length - 1 && styles.lastRow]}>
                <Text style={[styles.kvKey, { color: colors.textMuted }]}>{row.label}</Text>
                <Text style={[styles.kvVal, { color: row.link ? colors.accent : colors.textPrimary }]}>{row.value}</Text>
              </View>
            ))}
          </View>
        </SectionCard>
      ) : null}

      <SectionCard title="Ortaklık Yapısı">
        {holders.length === 0 ? (
          <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
            Ortaklık yapısı verisi bulunamadı.
          </Text>
        ) : (
          <View style={{ gap: Spacing.sm }}>
            {holders.slice(0, 8).map((h, idx) => (
              <View key={`${h.name}-${idx}`} style={{ gap: 4 }}>
                <View style={styles.holderHeader}>
                  <Text style={{ color: colors.textPrimary, fontSize: FontSize.xs, flex: 1 }} numberOfLines={1}>
                    {h.name}
                  </Text>
                  <Text style={{ color: colors.textPrimary, fontSize: FontSize.xs, fontWeight: "700", fontVariant: ["tabular-nums"] }}>
                    {formatPercent(h.percent, 2)}
                  </Text>
                </View>
                <View style={[styles.holderTrack, { backgroundColor: colors.bgSecondary }]}>
                  <View
                    style={[
                      styles.holderFill,
                      {
                        width: `${Math.max(2, Math.min(100, h.percent))}%`,
                        backgroundColor: h.isOther ? colors.textMuted : colors.accent,
                      },
                    ]}
                  />
                </View>
              </View>
            ))}
          </View>
        )}
      </SectionCard>

      {earnings.length > 0 ? (
        <SectionCard title="Finansal Rapor Takvimi">
          <View style={styles.listWrap}>
            {earnings.slice(-5).reverse().map((ev, idx, all) => (
              <View key={`${ev.date}-${idx}`} style={[styles.kvRow, { borderBottomColor: colors.border }, idx === all.length - 1 && styles.lastRow]}>
                <Text style={{ color: colors.textPrimary, fontSize: FontSize.xs, fontWeight: "600" }}>
                  {formatIstanbulDate(ev.date)}
                </Text>
                <Text style={{ color: colors.textSecondary, fontSize: FontSize.xs, fontVariant: ["tabular-nums"] }}>
                  HBK: {ev.epsActual != null ? formatNumber(ev.epsActual) : ev.epsEstimate != null ? `Bekl. ${formatNumber(ev.epsEstimate)}` : EMPTY_VALUE}
                </Text>
              </View>
            ))}
          </View>
        </SectionCard>
      ) : null}
    </>
  );
}

const SECTOR_METRICS: readonly { key: SectorMetricKey; label: string; kind: "ratio" | "pct" }[] = [
  { key: "pe", label: "F/K", kind: "ratio" },
  { key: "pb", label: "PD/DD", kind: "ratio" },
  { key: "ev_ebitda", label: "FD/FAVÖK", kind: "ratio" },
  { key: "roe", label: "ROE", kind: "pct" },
  { key: "net_margin", label: "Net Marj", kind: "pct" },
  { key: "dividend_yield", label: "Temettü", kind: "pct" },
];

export function SectorComparisonPanel({
  sector,
  currentTicker,
  onSelectPeer,
}: {
  sector: CompanySectorOut | null;
  currentTicker: string;
  onSelectPeer: (ticker: string) => void;
}) {
  const colors = useThemeColors();
  if (!sector || !sector.available || !sector.sector) {
    return (
      <SectionCard title="Sektör Karşılaştırması">
        <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>
          Bu şirket için KAP sektör karşılaştırma verisi bulunmuyor.
        </Text>
      </SectionCard>
    );
  }

  return (
    <SectionCard
      title="Sektör Karşılaştırması"
      subtitle={`${sector.sector.name} · ${sector.sector.count} şirket${sector.ratio_period ? ` · Dönem: ${sector.ratio_period}` : ""}`}
    >
      <View style={styles.tableWrap}>
        <View style={[styles.tableHeader, { borderBottomColor: colors.border }]}>
          <Text style={[styles.th, { flex: 1.3, color: colors.textMuted }]}>Metrik</Text>
          <Text style={[styles.th, styles.numCol, { color: colors.textMuted }]}>{currentTicker}</Text>
          <Text style={[styles.th, styles.numCol, { color: colors.textMuted }]}>Sektör medyanı</Text>
        </View>
        {SECTOR_METRICS.filter((m) => sector.metrics[m.key]).map((m, idx, all) => {
          const item = sector.metrics[m.key];
          if (!item) return null;
          const fmt = (v: number | null) => (m.kind === "pct" ? formatPercent(v, 1) : formatRatio(v, 2));
          return (
            <View key={m.key} style={[styles.tableRow, { borderBottomColor: colors.border }, idx === all.length - 1 && styles.lastRow]}>
              <Text style={[styles.td, { flex: 1.3, color: colors.textPrimary, fontWeight: "500" }]}>
                {m.label}
              </Text>
              <Text style={[styles.td, styles.numCol, { color: colors.textPrimary, fontWeight: "700" }]}>
                {fmt(item.value)}
              </Text>
              <Text style={[styles.td, styles.numCol, { color: colors.textSecondary }]}>
                {fmt(item.median)}
              </Text>
            </View>
          );
        })}
      </View>

      {sector.peers.length > 1 ? (
        <View style={{ gap: Spacing.xs }}>
          <Text style={[styles.subGroupTitle, { color: colors.textMuted }]}>SEKTÖR ŞİRKETLERİ</Text>
          <View style={styles.peerWrap}>
            {sector.peers.slice(0, 8).map((peer) => {
              const isCurrent = peer.symbol === currentTicker;
              return (
                <TouchableOpacity
                  key={peer.symbol}
                  disabled={isCurrent}
                  onPress={() => onSelectPeer(peer.symbol)}
                  style={[
                    styles.peerChip,
                    {
                      backgroundColor: isCurrent ? colors.accentLight : colors.bgSecondary,
                      borderColor: isCurrent ? colors.accent : colors.border,
                    },
                  ]}
                  accessibilityRole="button"
                >
                  <Text
                    style={{
                      color: isCurrent ? colors.accent : colors.textPrimary,
                      fontSize: FontSize.xs,
                      fontWeight: "700",
                    }}
                  >
                    {peer.symbol}
                  </Text>
                  <Text style={{ color: colors.textMuted, fontSize: 10 }}>
                    F/K {peer.pe != null ? formatNumber(peer.pe, 1) : peer.loss ? "Zarar" : EMPTY_VALUE}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </View>
        </View>
      ) : null}
    </SectionCard>
  );
}

const AREA_TITLE: Record<AreaId, string> = {
  profitability: "Kârlılık",
  growth: "Büyüme",
  health: "Finansal sağlık",
  valuation: "Değerleme",
};

const METRIC_TITLE: Record<MetricId, string> = {
  roe: "Özkaynak kârlılığı (ROE)",
  netMargin: "Net kâr marjı",
  revGrowth: "Satış büyümesi",
  niGrowth: "Net kâr büyümesi",
  current: "Cari oran",
  de: "Yükümlülük / Özkaynak",
  nde: "Net borç / FAVÖK",
  pe: "F/K",
  pb: "PD/DD",
};

const NOTE_TEXT: Record<NonNullable<ScoredMetric["note"]>, string> = {
  loss: "Son 12 ayda zarar etti, F/K hesaplanmaz",
  negativeEquity: "Özkaynak negatif: borçlar varlıklardan fazla",
  negativeEbitda: "Net borcu var ama FAVÖK negatif",
  netCash: "Nakit ve benzerleri finansal borçtan az değil",
  turnedProfit: "Geçen yıl zarardaydı, bu yıl kârda; oran hesaplanmaz",
  stillLoss: "Geçen yıl da zarardaydı; oran hesaplanmaz",
  noInflation: "Enflasyon verisi alınamadı, puanlanmadı",
};

function formatScoreValue(id: MetricId, value: number | null): string {
  if (value === null) return EMPTY_VALUE;
  if (id === "pe" || id === "pb") return formatNumber(value, 2);
  if (id === "current" || id === "de" || id === "nde") return formatRatio(value, 2);
  return formatPercent(value, 1);
}

/** What the figure says, in the company's own numbers (web `useReading`). */
function scoreReading(metric: ScoredMetric, card: Scorecard): string {
  const { id, value, note, real } = metric;
  if (note) return NOTE_TEXT[note];
  if (value === null) return "Veri yok";
  if (real !== null && card.inflation) {
    return `Enflasyon (${formatPercent(card.inflation.rate, 1)}) düşülünce ${formatPercent(Math.abs(real), 1)} ${real < 0 ? "düşüş" : "artış"}`;
  }
  switch (id) {
    case "roe":
      return `Her 100 TL özkaynağa ${formatNumber(Math.abs(value), 1)} TL net ${value < 0 ? "zarar" : "kâr"}`;
    case "netMargin":
      return `Her 100 TL ${value < 0 ? "satışta" : "satıştan"} ${formatNumber(Math.abs(value), 1)} TL net ${value < 0 ? "zarar" : "kâr"}`;
    case "current":
      return `1 TL kısa vadeli borca karşılık ${formatNumber(value, 2)} TL dönen varlık`;
    case "de":
      return `1 TL özkaynağa karşılık ${formatNumber(value, 2)} TL yükümlülük`;
    case "nde":
      return `Net borç, ${formatNumber(value, 2)} yıllık FAVÖK kadar`;
    case "pe":
      return `Yıllık net kârın 1 TL'si için ${formatNumber(value, 2)} TL fiyat`;
    case "pb":
      return `Özkaynağın 1 TL'si için ${formatNumber(value, 2)} TL fiyat`;
    default:
      return "";
  }
}

/** 1–5 points as five ticks and the figure, in one colour: a position on a scale, not good or bad news. */
function ScorePoints({ score, colors }: { score: number | null; colors: ThemeColors }) {
  if (score === null) return <Text style={[styles.scoreDigit, { color: colors.textMuted }]}>{EMPTY_VALUE}</Text>;
  return (
    <View style={styles.scorePoints}>
      {[1, 2, 3, 4, 5].map((step) => (
        <View
          key={step}
          style={[styles.scoreTick, { backgroundColor: step <= score ? colors.textPrimary : colors.border }]}
        />
      ))}
      <Text style={[styles.scoreDigit, { color: colors.textPrimary }]}>{score}</Text>
    </View>
  );
}

function ScoreRow({ metric, card, colors, isFirst }: { metric: ScoredMetric; card: Scorecard; colors: ThemeColors; isFirst: boolean }) {
  const value = metric.note === "loss" ? "Zarar" : formatScoreValue(metric.id, metric.value);
  const previous = metric.previous === null ? null : `Geçen yıl ${formatScoreValue(metric.id, metric.previous)}`;
  const reading = scoreReading(metric, card);
  return (
    <View
      style={[styles.scoreRow, { borderTopColor: colors.border }, isFirst && styles.scoreRowFirst]}
      accessible
      accessibilityLabel={[
        `${METRIC_TITLE[metric.id]} ${value === EMPTY_VALUE ? "" : value}`.trim(),
        reading,
        previous,
        metric.score === null ? "puanlanmadı" : `5 üzerinden ${metric.score}`,
      ]
        .filter(Boolean)
        .join(". ")}
    >
      <View style={styles.scoreMetricRow}>
        <Text style={{ flex: 1, color: colors.textPrimary, fontSize: FontSize.sm }}>{METRIC_TITLE[metric.id]}</Text>
        <Text style={[styles.scoreMetricValue, { color: colors.textPrimary }]}>{value}</Text>
        <ScorePoints score={metric.score} colors={colors} />
      </View>
      <Text style={{ color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 16 }}>{reading}</Text>
      {previous ? <Text style={{ color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 16 }}>{previous}</Text> : null}
    </View>
  );
}

/**
 * "Şirket analiz karnesi": web FinancialHealthScorecard on the phone — nine
 * figures in four areas, each with what it means, a year ago and 1–5 points.
 */
export function ScorecardPanel({
  ratios,
  fastInfo,
  inflation,
}: {
  ratios: RatioSet | null;
  fastInfo: StockFastInfo | null;
  inflation: InflationByMonth | null;
}) {
  const colors = useThemeColors();
  const card = buildScorecard({ ratios, marketPe: fastInfo?.pe, marketPb: fastInfo?.pb, inflation });
  const extremes = extremeAreas(card);
  const areaList = (areas: ScoredArea[]) =>
    `${areas.map((area) => AREA_TITLE[area.id]).join(", ")} (${formatNumber(areas[0].score, 1)})`;

  return (
    <SectionCard
      title="Şirket analiz karnesi"
      subtitle={
        card.overall !== null
          ? `Genel puan ${formatNumber(card.overall, 1)} / 5`
          : card.scoredAreas > 0
            ? `Genel puan için en az ${MIN_AREAS} alan gerekir`
            : undefined
      }
    >
      {card.scoredAreas === 0 ? (
        <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>Karne için yeterli veri yok.</Text>
      ) : (
        <View style={{ gap: Spacing.md }}>
          {card.overall !== null && extremes ? (
            <Text style={{ color: colors.textSecondary, fontSize: FontSize.xs, lineHeight: 16 }}>
              {`En yüksek: ${areaList(extremes.best)}. En düşük: ${areaList(extremes.worst)}.`}
            </Text>
          ) : null}
          {card.areas
            .filter((area) => area.metrics.length > 0)
            .map((area) => (
              <View key={area.id}>
                <View
                  style={styles.scoreAreaHeader}
                  accessible
                  accessibilityRole="header"
                  accessibilityLabel={`${AREA_TITLE[area.id]}, ${
                    area.score === null ? "puanlanmadı" : `5 üzerinden ${formatNumber(area.score, 1)}`
                  }`}
                >
                  <Text style={{ color: colors.textPrimary, fontSize: FontSize.sm, fontWeight: "700" }}>
                    {AREA_TITLE[area.id]}
                  </Text>
                  <Text style={[styles.scoreAreaScore, { color: colors.textPrimary }]}>
                    {area.score === null ? EMPTY_VALUE : formatNumber(area.score, 1)}
                  </Text>
                </View>
                {area.metrics.map((metric, idx) => (
                  <ScoreRow key={metric.id} metric={metric} card={card} colors={colors} isFirst={idx === 0} />
                ))}
              </View>
            ))}
          <Text style={{ color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 16 }}>
            {card.financial
              ? "Banka ve diğer finans şirketlerinde marj, satış büyümesi, cari oran ve borç oranları hesaplanmaz. "
              : ""}
            Göstergeler her şirket için aynı ölçekle 1–5 puan alır; büyüme enflasyon düşüldükten sonra puanlanır. Alan
            puanı göstergelerin, genel puan alanların ortalamasıdır.
          </Text>
        </View>
      )}
    </SectionCard>
  );
}

const styles = StyleSheet.create({
  // A rule stands between two rows, never after the last one.
  lastRow: { borderBottomWidth: 0 },
  scoreAreaHeader: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingBottom: 6 },
  scoreAreaScore: { fontSize: FontSize.sm, fontWeight: "700", fontVariant: ["tabular-nums"] },
  scoreRow: { borderTopWidth: StyleSheet.hairlineWidth, paddingVertical: 8, gap: 2 },
  // The area title stands right above: no rule under a heading.
  scoreRowFirst: { borderTopWidth: 0, paddingTop: 0 },
  scoreMetricRow: { flexDirection: "row", alignItems: "center", gap: Spacing.sm },
  scoreMetricValue: { fontSize: FontSize.sm, fontWeight: "600", fontVariant: ["tabular-nums"], textAlign: "right" },
  scorePoints: { flexDirection: "row", alignItems: "center", justifyContent: "flex-end", gap: 2, width: 56 },
  scoreTick: { width: 4, height: 11, borderRadius: 1 },
  scoreDigit: { minWidth: 14, textAlign: "right", fontSize: FontSize.sm, fontWeight: "700", fontVariant: ["tabular-nums"] },
  tileGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
  },
  subGroupTitle: {
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 0.7,
  },
  tableWrap: {
    gap: 2,
  },
  tableHeader: {
    flexDirection: "row",
    alignItems: "center",
    paddingBottom: Spacing.xs,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: Spacing.xs,
  },
  tableRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingVertical: 7,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: Spacing.xs,
  },
  th: {
    fontSize: 11,
    fontWeight: "700",
  },
  td: {
    fontSize: FontSize.xs,
    fontVariant: ["tabular-nums"],
  },
  numCol: {
    flex: 1,
    textAlign: "right",
  },
  periodHeaderCell: {
    width: 78,
    alignItems: "flex-end",
  },
  periodValCell: {
    width: 78,
    textAlign: "right",
  },
  listWrap: {
    gap: Spacing.xs,
  },
  // The list pads its own rows and day bands, so it runs to the card edges.
  newsList: {
    marginHorizontal: -Spacing.lg,
    marginBottom: -Spacing.md,
  },
  feedRow: {
    paddingVertical: Spacing.xs,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: 3,
  },
  feedMeta: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  voteRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingVertical: Spacing.sm,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: Spacing.sm,
  },
  voteCounts: {
    flexDirection: "row",
    gap: Spacing.xs,
  },
  signalBadge: {
    paddingHorizontal: Spacing.sm,
    paddingVertical: 3,
    borderRadius: BorderRadius.md,
    borderWidth: 1,
    minWidth: 68,
    alignItems: "center",
  },
  tfGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.xs,
  },
  tfCell: {
    width: "31%",
    minWidth: 88,
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.sm,
    alignItems: "center",
    gap: 2,
  },
  pivotGrid: {
    gap: 2,
  },
  pivotRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 6,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  segmentRow: {
    flexDirection: "row",
    gap: Spacing.xs,
  },
  segmentBtn: {
    flex: 1,
    alignItems: "center",
    paddingVertical: 7,
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
  },
  kvList: {
    gap: 2,
  },
  kvRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "flex-start",
    paddingVertical: 7,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: Spacing.md,
  },
  kvKey: {
    fontSize: FontSize.xs,
    width: 72,
  },
  kvVal: {
    fontSize: FontSize.xs,
    flex: 1,
    textAlign: "right",
    fontWeight: "500",
  },
  holderHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    gap: Spacing.sm,
  },
  holderTrack: {
    height: 6,
    borderRadius: BorderRadius.full,
    overflow: "hidden",
  },
  holderFill: {
    height: "100%",
    borderRadius: BorderRadius.full,
  },
  peerWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.xs,
  },
  peerChip: {
    paddingHorizontal: Spacing.md,
    paddingVertical: 6,
    borderRadius: BorderRadius.md,
    borderWidth: StyleSheet.hairlineWidth,
    gap: 1,
  },
});
