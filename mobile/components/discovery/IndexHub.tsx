import React, { useMemo } from "react";
import { useRouter } from "expo-router";
import { RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  DISCOVERY_INDICES,
  INDEX_GROUP_LABELS,
  type DiscoveryIndex,
  type IndexGroup,
} from "../../../dashboard/src/lib/discovery.ts";
import { formatInteger, formatNumber, formatSignedPercent } from "../../lib/format";
import {
  formatBreadth,
  indexGroupMetrics,
  sessionQuoteTime,
  spoken,
  type DiscoveryGroupMetrics,
  type IndexLevel,
} from "../../lib/indexApi";
import { FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { useMarketUniverse } from "../../lib/useMarketUniverse";
import { ErrorCard, FreshnessBanner } from "../StatusViews";
import { Card, ChangePill, SectionHeader, StatusBarScrim, Touchable, usePullToRefresh } from "../ui";
import { openScreener } from "./links";
import { ChipRow, DiscoveryHeader, LinkChip, MetricGrid } from "./parts";
import { useIndexLevels } from "./useIndexLevels";
import { isFetching } from "../../lib/useResource";

const GROUPS: readonly IndexGroup[] = ["headline", "sector", "thematic"];
const PENDING = "…";

function IndexRow({
  entry,
  level,
  levelPending,
  metrics,
  metricsPending,
  isLast,
  onPress,
}: {
  entry: DiscoveryIndex;
  level: IndexLevel | undefined;
  levelPending: boolean;
  metrics: DiscoveryGroupMetrics | undefined;
  metricsPending: boolean;
  isLast: boolean;
  onPress: () => void;
}) {
  const colors = useThemeColors();
  const figures = [
    { key: "breadth", label: "Yükselen / düşen", value: metrics ? formatBreadth(metrics.breadth) : formatNumber(null) },
    { key: "pe", label: "Medyan F/K", value: formatNumber(metrics?.medians.pe) },
    { key: "count", label: "Şirket", value: formatInteger(metrics?.count) },
  ];
  return (
    <Touchable
      scaleTo={0.985}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={spoken([
        entry.name.tr,
        ...(levelPending
          ? ["değer yükleniyor"]
          : [`son ${formatNumber(level?.last)}`, `günlük ${formatSignedPercent(level?.changePct)}`]),
        ...(metricsPending ? [] : figures.map((item) => `${item.label} ${item.value}`)),
      ])}
      accessibilityHint="Endeks sayfasını açar"
      style={[
        styles.row,
        isLast ? null : { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.separator },
      ]}
    >
      <View style={styles.rowHead}>
        <View style={styles.identity}>
          <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, fontWeight: "600" }}>{entry.name.tr}</Text>
          <Text style={{ color: colors.textMuted, fontSize: 11 }}>{entry.code}</Text>
        </View>
        <View style={styles.level}>
          <Text style={[styles.levelText, { color: colors.textPrimary }]}>
            {levelPending ? PENDING : formatNumber(level?.last)}
          </Text>
          {levelPending ? null : <ChangePill value={level?.changePct} size="sm" />}
        </View>
      </View>
      <MetricGrid items={metricsPending ? figures.map((item) => ({ ...item, value: PENDING })) : figures} />
    </Touchable>
  );
}

export function IndexHub() {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const levels = useIndexLevels();
  const universe = useMarketUniverse();
  const metrics = useMemo(() => indexGroupMetrics(universe.data?.rows ?? []), [universe.data?.rows]);

  const reload = () => {
    levels.reload();
    universe.reload();
  };
  const pull = usePullToRefresh(reload, isFetching(levels) || isFetching(universe));

  const levelsFailed = levels.status === "error" && !levels.data;
  const companiesFailed = universe.status === "error" && !universe.data;
  const quoteTimes = Object.values(levels.data ?? {}).flatMap((level) => (level?.updatedAt ? [level.updatedAt] : []));

  return (
    <View style={{ flex: 1, backgroundColor: colors.bgPrimary }}>
      <ScrollView
        contentContainerStyle={[
          styles.content,
          { paddingTop: insets.top + Spacing.md, paddingBottom: insets.bottom + Spacing.xxl },
        ]}
        refreshControl={<RefreshControl {...pull} tintColor={colors.accent} />}
      >
        <DiscoveryHeader
          title="BIST endeksleri"
          lead="Endekslerin son değeri, günlük değişimi ve içindeki şirketlerin durumu."
        />
        <ChipRow label="İlgili sayfalar">
          <LinkChip label="KAP sektörleri" onPress={() => router.dismissTo("/sektor" as never)} />
          <LinkChip label="Hisse Tarama" onPress={() => openScreener({})} />
        </ChipRow>

        {levelsFailed ? (
          <ErrorCard
            title={companiesFailed ? "Endeks ve şirket verileri alınamadı" : "Endeks değerleri alınamadı"}
            message={levels.error ?? "Bağlantı hatası."}
            onRetry={companiesFailed ? reload : levels.reload}
          />
        ) : companiesFailed ? (
          <ErrorCard
            title="Şirket verileri alınamadı"
            message={universe.error ?? "Bağlantı hatası."}
            onRetry={universe.reload}
          />
        ) : null}
        {levels.data ? (
          <FreshnessBanner
            status={levels.status}
            fetchedAt={levels.fetchedAt}
            dataAsOf={quoteTimes.length > 0 ? sessionQuoteTime(Math.max(...quoteTimes)) : null}
            source="Borsa İstanbul"
            refreshing={levels.refreshing}
            error={levels.error}
            onRetry={levels.reload}
          />
        ) : null}
        {universe.data && universe.status === "stale" && levels.status !== "stale" ? (
          <FreshnessBanner
            status={universe.status}
            fetchedAt={universe.fetchedAt}
            refreshing={universe.refreshing}
            error={universe.error}
            onRetry={universe.reload}
          />
        ) : null}

        {GROUPS.map((group) => {
          const entries = DISCOVERY_INDICES.filter((entry) => entry.group === group);
          return (
            <View key={group} style={styles.group}>
              <SectionHeader title={INDEX_GROUP_LABELS[group].tr} />
              <Card padded={false}>
                {entries.map((entry, index) => (
                  <IndexRow
                    key={entry.code}
                    entry={entry}
                    level={levels.data?.[entry.code]}
                    levelPending={levels.status === "loading" && !levels.data}
                    metrics={metrics.get(entry.code)}
                    metricsPending={universe.status === "loading" && !universe.data}
                    isLast={index === entries.length - 1}
                    onPress={() => router.push(`/endeks/${entry.slug}` as never)}
                  />
                ))}
              </Card>
            </View>
          );
        })}
      </ScrollView>
      <StatusBarScrim />
    </View>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: Spacing.lg, gap: Spacing.md },
  group: { gap: Spacing.sm },
  row: { paddingHorizontal: Spacing.lg, paddingVertical: Spacing.md, gap: Spacing.sm },
  rowHead: { flexDirection: "row", alignItems: "flex-start", gap: Spacing.md },
  identity: { flex: 1, gap: 2 },
  level: { alignItems: "flex-end", gap: 2 },
  levelText: { fontSize: FontSize.md, fontWeight: "700", fontVariant: ["tabular-nums"] },
});
