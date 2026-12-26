import React, { useCallback, useMemo, useState } from "react";
import { useRouter } from "expo-router";
import { FlatList, RefreshControl, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { nextSort } from "../../../dashboard/src/components/discovery/sector-sort.ts";
import { formatCompactMoney, formatInteger, formatNumber, formatPercent } from "../../lib/format";
import {
  DEFAULT_SECTOR_SORT,
  listSectors,
  SECTOR_SORT_LABELS,
  sectorHubRows,
  spoken,
  type SectorRow,
  type SectorSort,
  type SectorSortKey,
} from "../../lib/indexApi";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { useMarketUniverse } from "../../lib/useMarketUniverse";
import { EmptyCard, ErrorCard, FreshnessBanner } from "../StatusViews";
import { StatusBarScrim, Touchable, usePullToRefresh } from "../ui";
import { ChipRow, DiscoveryHeader, LinkChip, MetricGrid, SearchField, SortBar, type SortOption } from "./parts";
import { isFetching } from "../../lib/useResource";

const PENDING = "…";
const SORT_OPTIONS: readonly SortOption<SectorSortKey>[] = (["label", "size", "cap", "pe", "pb", "roe"] as const).map(
  (key) => ({ key, label: SECTOR_SORT_LABELS[key] }),
);

const SectorCard = React.memo(function SectorCard({
  sector,
  pending,
  sortKey,
  onOpen,
}: {
  sector: SectorRow;
  pending: boolean;
  sortKey: SectorSortKey;
  onOpen: (key: string) => void;
}) {
  const colors = useThemeColors();
  const { fontScale } = useWindowDimensions();
  const show = (value: string) => (pending ? PENDING : value);
  const cap = formatCompactMoney(sector.cap, "TRY");
  const medians = [
    { key: "pe", label: SECTOR_SORT_LABELS.pe, value: formatNumber(sector.pe) },
    { key: "pb", label: SECTOR_SORT_LABELS.pb, value: formatNumber(sector.pb) },
    { key: "roe", label: SECTOR_SORT_LABELS.roe, value: formatPercent(sector.roe, 1) },
  ];
  return (
    <Touchable
      scaleTo={0.985}
      onPress={() => onOpen(sector.key)}
      accessibilityRole="button"
      accessibilityLabel={
        pending
          ? `${sector.label}, veriler yükleniyor`
          : spoken([
              sector.label,
              `${formatInteger(sector.size)} şirket`,
              `piyasa değeri ${cap}`,
              ...medians.map((item) => `${item.label} ${item.value}`),
            ])
      }
      accessibilityHint="Sektör sayfasını açar"
      style={[styles.card, { backgroundColor: colors.bgCard, borderColor: colors.border }]}
    >
      <View style={fontScale > 1.5 ? styles.headStacked : styles.head}>
        <View style={fontScale > 1.5 ? styles.identityStacked : styles.identity}>
          <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, fontWeight: "600" }}>{sector.label}</Text>
          <Text style={{ color: sortKey === "size" ? colors.accent : colors.textMuted, fontSize: FontSize.xs }}>
            {show(formatInteger(sector.size))} şirket
          </Text>
        </View>
        <View style={fontScale > 1.5 ? undefined : styles.cap}>
          <Text style={{ color: sortKey === "cap" ? colors.accent : colors.textMuted, fontSize: 11 }}>
            {SECTOR_SORT_LABELS.cap}
          </Text>
          <Text style={[styles.capText, { color: colors.textPrimary }]}>{show(cap)}</Text>
        </View>
      </View>
      <MetricGrid
        activeKey={sortKey}
        items={pending ? medians.map((item) => ({ ...item, value: PENDING })) : medians}
      />
    </Touchable>
  );
});

export function SectorHub() {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const universe = useMarketUniverse();
  const pull = usePullToRefresh(universe.reload, isFetching(universe));
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SectorSort>(DEFAULT_SECTOR_SORT);

  const rows = universe.data?.rows ?? null;
  const pending = universe.status === "loading" && !universe.data;
  const sectors = useMemo(() => sectorHubRows(rows), [rows]);
  const listed = useMemo(() => listSectors(sectors, query, sort), [sectors, query, sort]);
  const open = useCallback((key: string) => router.push(`/sektor/${key}` as never), [router]);
  const renderItem = useCallback(
    ({ item }: { item: SectorRow }) => (
      <SectorCard sector={item} pending={pending} sortKey={sort.key} onOpen={open} />
    ),
    [open, pending, sort.key],
  );

  const header = (
    <View style={styles.header}>
      <DiscoveryHeader
        title="KAP sektörleri"
        lead="Borsadaki şirketler, KAP sektörlerine göre. F/K, PD/DD ve ROE sektör medyanıdır; en az 3 şirketin verisi yoksa gösterilmez."
      />
      <ChipRow label="İlgili sayfalar">
        <LinkChip label="BIST endeksleri" onPress={() => router.dismissTo("/endeks" as never)} />
      </ChipRow>
      {universe.status === "error" && !universe.data ? (
        <ErrorCard
          title="Şirket verileri alınamadı"
          message={universe.error ?? "Bağlantı hatası."}
          onRetry={universe.reload}
        />
      ) : universe.status === "empty" ? (
        <EmptyCard
          title="Şirket verisi yok"
          message="Sektör rakamları şu an hesaplanamıyor."
          actionLabel="Yenile"
          onAction={universe.reload}
        />
      ) : universe.data ? (
        <FreshnessBanner
          status={universe.status}
          fetchedAt={universe.fetchedAt}
          dataAsOf={universe.data.as_of ?? null}
          delayMinutes={universe.data.delay_minutes ?? null}
          source="Borsa İstanbul"
          refreshing={universe.refreshing}
          error={universe.error}
          onRetry={universe.reload}
        />
      ) : null}
      <SearchField value={query} onChange={setQuery} placeholder="Sektör ara" />
      <SortBar
        count={query.trim() ? `${listed.length} / ${sectors.length} sektör` : `${sectors.length} sektör`}
        options={SORT_OPTIONS}
        sort={sort}
        onPick={(key) => setSort((current) => nextSort(current, key))}
      />
    </View>
  );

  return (
    <View style={{ flex: 1, backgroundColor: colors.bgPrimary }}>
      <FlatList
        data={listed}
        keyExtractor={(sector) => sector.key}
        renderItem={renderItem}
        ListHeaderComponent={header}
        ListEmptyComponent={<EmptyCard message="Aramanızla eşleşen sektör bulunamadı." icon="magnifyingglass" />}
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
  header: { gap: Spacing.md, marginBottom: Spacing.sm },
  card: {
    borderRadius: BorderRadius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  head: { flexDirection: "row", alignItems: "flex-start", gap: Spacing.md },
  headStacked: { gap: Spacing.xs },
  identity: { flex: 1, gap: 2 },
  identityStacked: { gap: 2 },
  cap: { alignItems: "flex-end" },
  capText: { fontSize: FontSize.md, fontWeight: "700", fontVariant: ["tabular-nums"] },
});
