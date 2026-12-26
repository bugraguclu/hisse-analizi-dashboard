import React, { useCallback, useMemo, useState } from "react";
import { useRouter } from "expo-router";
import { FlatList, RefreshControl, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { getAtlasConcept, type AtlasConcept } from "../../../dashboard/src/lib/atlas.ts";
import { computeGroupMetrics } from "../../../dashboard/src/lib/discovery.ts";
import { formatPrice, formatSignedPercent } from "../../lib/format";
import {
  DEFAULT_STOCK_SORT,
  formatStockMetric,
  groupTiles,
  listStocks,
  nextStockSort,
  spoken,
  STOCK_LABELS,
  stockMetricText,
  stockSpokenLabel,
  visibleStockMetrics,
  type Row,
  type StockMetricKey,
  type StockSort,
  type StockSortKey,
} from "../../lib/indexApi";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import type { useMarketUniverse } from "../../lib/useMarketUniverse";
import { useStockActions } from "../../lib/useStockActions";
import { EmptyCard, ErrorCard, FreshnessBanner, LoadingBlock, MetricTile } from "../StatusViews";
import { ChangePill, SectionHeader, StatusBarScrim, Touchable, usePullToRefresh } from "../ui";
import { ChipRow, DiscoveryHeader, LinkChip, MetricGrid, SearchField, SortBar, type SortOption } from "./parts";

const NO_ROWS: readonly Row[] = [];

const StockCard = React.memo(function StockCard({
  row,
  metrics,
  sortKey,
  onOpen,
  onActions,
}: {
  row: Row;
  metrics: readonly StockMetricKey[];
  sortKey: StockSortKey;
  onOpen: (row: Row) => void;
  onActions: (row: Row) => void;
}) {
  const colors = useThemeColors();
  const { fontScale } = useWindowDimensions();
  return (
    <Touchable
      scaleTo={0.985}
      onPress={() => onOpen(row)}
      onLongPress={() => onActions(row)}
      delayLongPress={320}
      accessibilityRole="button"
      accessibilityLabel={stockSpokenLabel(row, metrics)}
      accessibilityHint="Hisse analizini açar"
      style={[styles.card, { backgroundColor: colors.bgCard, borderColor: colors.border }]}
    >
      <View style={fontScale > 1.5 ? styles.cardHeadStacked : styles.cardHead}>
        <View style={fontScale > 1.5 ? styles.identityStacked : styles.identity}>
          <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, fontWeight: "700" }}>{row.symbol}</Text>
          {row.name ? (
            <Text style={{ color: colors.textMuted, fontSize: FontSize.xs }} numberOfLines={1}>
              {row.name}
            </Text>
          ) : null}
        </View>
        <View style={styles.price}>
          <Text style={[styles.priceText, { color: colors.textPrimary }]}>{formatPrice(row.close)}</Text>
          <ChangePill value={row.change_pct} size="sm" />
        </View>
      </View>
      <View style={[styles.cardMetrics, { borderTopColor: colors.separator }]}>
        <MetricGrid
          activeKey={sortKey}
          items={metrics.map((key) => ({ key, label: STOCK_LABELS[key], value: stockMetricText(row, key) }))}
        />
      </View>
    </Touchable>
  );
});

export interface GroupDetailProps {
  title: string;
  eyebrow: string;
  lead: string;
  /** Neighbouring indices or sectors. */
  siblings: { label: string; items: ReadonlyArray<{ key: string; label: string; onPress: () => void }> };
  /** Between the header and the figures: the index chart or the related index. */
  top?: React.ReactNode;
  universe: ReturnType<typeof useMarketUniverse>;
  /** Companies of the group; null until the universe is there. */
  rows: readonly Row[] | null;
  summaryTitle: string;
  countLabel: string;
  /** Banks and other financials are compared on PD/DD, and have no FD/FAVÖK. */
  secondMedian: "pb" | "ev_ebitda";
  hideEvEbitda: boolean;
  methodology: string;
  shortcutsTitle: string;
  shortcuts: ReadonlyArray<{ key: string; label: string; onPress: () => void }>;
  onOpenScreener: () => void;
  atlasSlugs: readonly string[];
  listTitle: string;
  emptyMessage: string;
  onRefresh: () => void;
  refreshing: boolean;
}

/** Shared page of one index or one sector: figures, shortcuts and the sortable company list. */
export function GroupDetail({
  title,
  eyebrow,
  lead,
  siblings,
  top,
  universe,
  rows,
  summaryTitle,
  countLabel,
  secondMedian,
  hideEvEbitda,
  methodology,
  shortcutsTitle,
  shortcuts,
  onOpenScreener,
  atlasSlugs,
  listTitle,
  emptyMessage,
  onRefresh,
  refreshing,
}: GroupDetailProps) {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const stockActions = useStockActions();
  const pull = usePullToRefresh(onRefresh, refreshing);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<StockSort>(DEFAULT_STOCK_SORT);

  const companies = rows ?? NO_ROWS;
  const metrics = useMemo(() => computeGroupMetrics(companies), [companies]);
  const columns = useMemo(() => visibleStockMetrics(companies, hideEvEbitda), [companies, hideEvEbitda]);
  const listed = useMemo(() => listStocks(companies, query, sort), [companies, query, sort]);
  const sortOptions = useMemo<SortOption<StockSortKey>[]>(
    () => (["symbol", "close", "change_pct", ...columns] as const).map((key) => ({ key, label: STOCK_LABELS[key] })),
    [columns],
  );
  const concepts = useMemo(
    () => atlasSlugs.map(getAtlasConcept).filter((concept): concept is AtlasConcept => concept !== null),
    [atlasSlugs],
  );

  const openStock = useCallback((row: Row) => router.push(`/stock/${row.symbol}` as never), [router]);
  const openActions = useCallback(
    (row: Row) => stockActions(row.symbol, { name: row.name, price: row.close, changePct: row.change_pct }),
    [stockActions],
  );
  const renderItem = useCallback(
    ({ item }: { item: Row }) => (
      <StockCard row={item} metrics={columns} sortKey={sort.key} onOpen={openStock} onActions={openActions} />
    ),
    [columns, openActions, openStock, sort.key],
  );

  const known = companies.length > 0;
  const searching = query.trim().length > 0;
  const medianItems = columns.map((key) => ({
    key,
    label: STOCK_LABELS[key],
    value: formatStockMetric(key, metrics.medians[key]),
  }));
  const hasMedians = metrics.medians.change_pct !== undefined || columns.some((key) => metrics.medians[key] !== undefined);

  const header = (
    <View style={styles.header}>
      <DiscoveryHeader title={title} eyebrow={eyebrow} lead={lead} />
      <ChipRow label={siblings.label}>
        {siblings.items.map((item) => (
          <LinkChip key={item.key} label={item.label} onPress={item.onPress} />
        ))}
      </ChipRow>

      {top}

      <SectionHeader title={summaryTitle} />
      {known ? (
        <>
          <View style={styles.tiles}>
            {groupTiles(metrics, { countLabel, second: secondMedian }).map((tile) => (
              <MetricTile key={tile.label} label={tile.label} value={tile.value} />
            ))}
          </View>
          <FreshnessBanner
            status={universe.status}
            fetchedAt={universe.fetchedAt}
            dataAsOf={universe.data?.as_of ?? null}
            delayMinutes={universe.data?.delay_minutes ?? null}
            source="Borsa İstanbul"
            refreshing={universe.refreshing}
            error={universe.error}
            onRetry={universe.reload}
          />
        </>
      ) : universe.status === "loading" ? (
        <LoadingBlock message="Şirket verileri yükleniyor…" />
      ) : universe.status === "error" ? (
        <ErrorCard
          title="Şirket verileri alınamadı"
          message={universe.error ?? "Bağlantı hatası."}
          onRetry={universe.reload}
        />
      ) : (
        <EmptyCard title="Şirket verisi yok" message={emptyMessage} actionLabel="Yenile" onAction={universe.reload} />
      )}
      <Text style={[styles.note, { color: colors.textMuted }]}>{methodology}</Text>

      <View>
        <SectionHeader title={shortcutsTitle} />
        <ChipRow label={shortcutsTitle}>
          <LinkChip label="Hisse Tarama'da aç" icon="slider.horizontal.3" tinted onPress={onOpenScreener} />
          {shortcuts.map((item) => (
            <LinkChip key={item.key} label={item.label} onPress={item.onPress} />
          ))}
        </ChipRow>
      </View>

      {concepts.length > 0 ? (
        <View>
          <SectionHeader title="İlgili kavramlar" />
          <ChipRow label="İlgili kavramlar">
            {concepts.map((concept) => (
              <LinkChip
                key={concept.slug}
                label={concept.title.tr}
                icon="book"
                onPress={() => router.push(`/atlas/${concept.slug}` as never)}
              />
            ))}
          </ChipRow>
        </View>
      ) : null}

      {known ? (
        <View style={styles.listHead}>
          <SectionHeader title={listTitle} />
          <SearchField value={query} onChange={setQuery} placeholder="Bu listede hisse ara" />
          <SortBar
            count={searching ? `${listed.length} / ${companies.length} hisse` : `${companies.length} hisse`}
            options={sortOptions}
            sort={sort}
            onPick={(key) => setSort((current) => nextStockSort(current, key))}
          />
          {hasMedians && !searching ? (
            <View
              accessible
              accessibilityLabel={spoken([
                "Grup medyanı",
                `günlük ${formatSignedPercent(metrics.medians.change_pct)}`,
                ...medianItems.map((item) => `${item.label} ${item.value}`),
              ])}
              style={[styles.card, { backgroundColor: colors.bgSecondary, borderColor: colors.border }]}
            >
              <View style={styles.cardHead}>
                <Text style={[styles.identity, { color: colors.textPrimary, fontSize: FontSize.sm, fontWeight: "600" }]}>
                  Grup medyanı
                </Text>
                <ChangePill value={metrics.medians.change_pct} size="sm" />
              </View>
              <MetricGrid items={medianItems} activeKey={sort.key} />
            </View>
          ) : null}
        </View>
      ) : null}
    </View>
  );

  return (
    <View style={{ flex: 1, backgroundColor: colors.bgPrimary }}>
      <FlatList
        data={listed}
        keyExtractor={(row) => row.symbol}
        renderItem={renderItem}
        ListHeaderComponent={header}
        ListEmptyComponent={
          known ? <EmptyCard message="Bu aramayla eşleşen hisse bulunamadı." icon="magnifyingglass" /> : undefined
        }
        ItemSeparatorComponent={Separator}
        contentContainerStyle={{
          paddingTop: insets.top + Spacing.md,
          paddingBottom: insets.bottom + Spacing.xxl,
          paddingHorizontal: Spacing.lg,
        }}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        automaticallyAdjustKeyboardInsets
        refreshControl={<RefreshControl {...pull} tintColor={colors.accent} />}
        initialNumToRender={8}
        maxToRenderPerBatch={12}
        windowSize={9}
      />
      <StatusBarScrim />
    </View>
  );
}

function Separator() {
  return <View style={{ height: Spacing.sm }} />;
}

const styles = StyleSheet.create({
  header: { gap: Spacing.md, marginBottom: Spacing.md },
  tiles: { flexDirection: "row", flexWrap: "wrap", gap: Spacing.sm },
  note: { fontSize: FontSize.xs, lineHeight: 17 },
  listHead: { gap: Spacing.sm },
  card: {
    borderRadius: BorderRadius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  cardHead: { flexDirection: "row", alignItems: "flex-start", gap: Spacing.md },
  cardHeadStacked: { gap: Spacing.xs },
  identity: { flex: 1, gap: 2 },
  identityStacked: { gap: 2 },
  price: { alignItems: "flex-end", gap: 2 },
  priceText: { fontSize: FontSize.md, fontWeight: "700", fontVariant: ["tabular-nums"] },
  cardMetrics: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: Spacing.sm },
});
