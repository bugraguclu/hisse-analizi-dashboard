import React, { useMemo } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import type { ChartPeriod } from "../../../dashboard/src/types/index.ts";
import {
  EMPTY_VALUE,
  formatIstanbulDate,
  formatIstanbulDateTime,
  formatIstanbulShortDate,
  formatIstanbulTime,
  formatNumber,
  formatSignedPercent,
} from "../../lib/format";
import {
  formatSignedPoints,
  INDEX_PERIODS,
  newerLevel,
  sessionQuoteTime,
  spoken,
  summarizeIndexChart,
  withLiveLevel,
  type IndexHistory,
  type IndexLevel,
} from "../../lib/indexApi";
import { FontSize, Spacing, Type, useThemeColors } from "../../lib/theme";
import type { UseResourceResult } from "../../lib/useResource";
import { MultiLineChart } from "../NativeChart";
import { EmptyCard, ErrorCard, FreshnessBanner, LoadingBlock } from "../StatusViews";
import { Card, changeTone, haptic } from "../ui";
import { MetricGrid } from "./parts";

function barLabel(time: number, period: ChartPeriod): string {
  if (period === "1d") return formatIstanbulTime(time);
  if (period === "5d") return formatIstanbulDateTime(time);
  if (period === "1mo" || period === "3mo") return formatIstanbulShortDate(time);
  return formatIstanbulDate(time);
}

function PeriodTabs({ value, onChange }: { value: ChartPeriod; onChange: (period: ChartPeriod) => void }) {
  const colors = useThemeColors();
  return (
    <View style={styles.periods} accessibilityRole="tablist">
      {INDEX_PERIODS.map((period) => {
        const active = period.id === value;
        return (
          <Pressable
            key={period.id}
            onPress={() => {
              if (active) return;
              haptic.selection();
              onChange(period.id);
            }}
            accessibilityRole="tab"
            accessibilityLabel={period.description}
            accessibilityState={{ selected: active }}
            style={styles.period}
          >
            <View style={[styles.periodPill, active ? { backgroundColor: colors.accentLight } : null]}>
              <Text
                maxFontSizeMultiplier={1.3}
                numberOfLines={1}
                style={{
                  color: active ? colors.accent : colors.textSecondary,
                  fontSize: FontSize.xs,
                  fontWeight: active ? "700" : "500",
                }}
              >
                {period.label}
              </Text>
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

export const IndexChartCard = React.memo(function IndexChartCard({
  name,
  quote,
  quotePending,
  history,
  period,
  onPeriodChange,
}: {
  name: string;
  quote: IndexLevel | null;
  quotePending: boolean;
  history: UseResourceResult<IndexHistory>;
  period: ChartPeriod;
  onPeriodChange: (period: ChartPeriod) => void;
}) {
  const colors = useThemeColors();
  const level = newerLevel(quote, history.data?.level);
  const chart = useMemo(() => {
    if (!history.data) return null;
    const live = withLiveLevel(history.data, level);
    return {
      closes: live.bars.map((bar) => bar.close),
      labels: live.bars.map((bar) => barLabel(bar.time, period)),
      summary: summarizeIndexChart(live, level, period),
    };
  }, [history.data, level, period]);

  const summary = chart?.summary ?? null;
  const last = level?.last ?? (chart ? chart.closes[chart.closes.length - 1] : undefined) ?? null;
  const pending = last === null && (quotePending || history.status === "loading");
  const updatedAt = sessionQuoteTime(level?.updatedAt ?? null);
  const description = INDEX_PERIODS.find((item) => item.id === period)?.description ?? "";
  // The day's change comes with the level, so it is shown even without a chart.
  const change = summary ?? (period === "1d" && level ? level : null);
  const changePending = change === null && history.status === "loading";
  const changeText = change
    ? `${formatSignedPoints(change.change)} (${formatSignedPercent(change.changePct)})`
    : changePending
      ? "…"
      : EMPTY_VALUE;
  const tone = changeTone(change?.changePct, colors).fg;

  return (
    <Card style={styles.card}>
      <View
        accessible
        accessibilityLabel={
          pending ? "Endeks değeri yükleniyor" : spoken([name, formatNumber(last), changePending ? "değişim yükleniyor" : `${description} ${changeText}`])
        }
        style={styles.head}
      >
        <Text style={[Type.title, Type.number, { color: colors.textPrimary, fontSize: 28 }]}>
          {pending ? "…" : formatNumber(last)}
        </Text>
        <View style={styles.changeRow}>
          <Text style={[Type.number, { color: tone, fontSize: FontSize.sm, fontWeight: "600" }]}>{changeText}</Text>
          <Text style={{ color: colors.textMuted, fontSize: FontSize.xs }}>{description}</Text>
        </View>
        {updatedAt !== null ? (
          <Text style={{ color: colors.textMuted, fontSize: 11 }}>
            Son güncelleme {formatIstanbulDateTime(updatedAt)}
          </Text>
        ) : null}
      </View>

      <PeriodTabs value={period} onChange={onPeriodChange} />

      <View style={styles.plot}>
        {history.status === "loading" && !history.data ? (
          <LoadingBlock message="Endeks grafiği yükleniyor…" />
        ) : history.status === "error" && !history.data ? (
          <ErrorCard
            title="Grafik verisi alınamadı"
            message={history.error ?? "Bağlantı hatası."}
            onRetry={history.reload}
          />
        ) : !chart || chart.closes.length < 2 ? (
          <EmptyCard
            title="Grafik verisi yok"
            message="Seçilen dönem için yeterli endeks verisi bulunamadı."
            actionLabel="Yenile"
            onAction={history.reload}
          />
        ) : (
          <View style={styles.plotContent}>
            {history.status === "stale" ? (
              <FreshnessBanner
                status={history.status}
                fetchedAt={history.fetchedAt}
                error={history.error}
                refreshing={history.refreshing}
                onRetry={history.reload}
              />
            ) : null}
            <MultiLineChart
              labels={chart.labels}
              series={[{ id: "level", label: name, values: chart.closes, color: tone, strokeWidth: 2 }]}
              referenceLines={summary ? [{ value: summary.base, label: summary.baseLabel }] : undefined}
              height={190}
              formatValue={(value) => formatNumber(value)}
              formatAxis={(value) => formatNumber(value, value >= 1000 ? 0 : 2)}
            />
          </View>
        )}
      </View>

      {summary ? (
        <View style={[styles.figures, { borderTopColor: colors.separator }]}>
          <MetricGrid items={summary.figures.map((item) => ({ ...item, key: item.label }))} />
        </View>
      ) : null}
    </Card>
  );
});

const styles = StyleSheet.create({
  card: { gap: Spacing.sm },
  head: { gap: 2 },
  changeRow: { flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", columnGap: Spacing.sm },
  periods: { flexDirection: "row", marginHorizontal: -Spacing.sm },
  period: { flex: 1, minHeight: 44, alignItems: "center", justifyContent: "center" },
  periodPill: {
    minWidth: 30,
    alignItems: "center",
    // Nine periods share the row: more padding cuts "Tümü" off.
    paddingHorizontal: 1,
    paddingVertical: 6,
    borderRadius: 8,
  },
  // Keeps the page from jumping while another period loads.
  plot: { minHeight: 236, justifyContent: "center" },
  plotContent: { gap: Spacing.sm },
  figures: { paddingTop: Spacing.md, borderTopWidth: StyleSheet.hairlineWidth },
});
