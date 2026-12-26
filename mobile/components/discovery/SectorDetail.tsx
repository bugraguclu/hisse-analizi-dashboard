import React, { useMemo } from "react";
import { useRouter } from "expo-router";
import { StyleSheet, Text, View } from "react-native";
import { sectorIndexOf } from "../../../dashboard/src/components/charts/sector-index.ts";
import {
  FEATURED_SECTORS,
  indexByCode,
  isFinancialSector,
  sectorEditorialLead,
  sectorRelatedAtlasSlugs,
} from "../../../dashboard/src/lib/discovery.ts";
import { sectorLabel } from "../../../dashboard/src/lib/sectors.ts";
import { formatNumber, formatSignedPercent } from "../../lib/format";
import { sectorCompanies, spoken, type IndexLevels } from "../../lib/indexApi";
import { FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { useMarketUniverse } from "../../lib/useMarketUniverse";
import { isFetching, type UseResourceResult } from "../../lib/useResource";
import { FreshnessBanner } from "../StatusViews";
import { Card, ChangePill, Icon, PillButton, Touchable } from "../ui";
import { GroupDetail } from "./GroupDetail";
import { openScreener } from "./links";
import { useIndexLevels } from "./useIndexLevels";

const NO_CODES: readonly string[] = [];

/** The BIST index that tracks the sector; opens its page when it has one. */
function LinkedIndexCard({
  linked,
  levels,
}: {
  linked: { symbol: string; name: string };
  levels: UseResourceResult<IndexLevels>;
}) {
  const colors = useThemeColors();
  const router = useRouter();
  const page = indexByCode(linked.symbol);
  const name = page?.name.tr ?? linked.name;
  const level = levels.data?.[linked.symbol];
  const pending = levels.status === "loading" && !levels.data;
  const failed = levels.status === "error" && !levels.data;
  const label = spoken([
    `İlgili BIST sektör endeksi: ${name}`,
    pending
      ? "değer yükleniyor"
      : failed
        ? "değer alınamadı"
        : `${formatNumber(level?.last)}, günlük ${formatSignedPercent(level?.changePct)}`,
  ]);
  const body = (
    <>
      <View style={styles.linkedText}>
        <Text style={{ color: colors.textMuted, fontSize: 11 }}>İlgili BIST sektör endeksi</Text>
        <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, fontWeight: "600" }}>{name}</Text>
        <Text style={{ color: colors.textMuted, fontSize: 11 }}>{linked.symbol}</Text>
      </View>
      {failed ? null : (
        <View style={styles.linkedLevel}>
          <Text style={[styles.linkedValue, { color: colors.textPrimary }]}>
            {pending ? "…" : formatNumber(level?.last)}
          </Text>
          {pending ? null : <ChangePill value={level?.changePct} size="sm" />}
        </View>
      )}
      {page ? <Icon name="chevron.right" size={12} color={colors.textMuted} weight="semibold" /> : null}
    </>
  );
  return (
    <Card style={styles.card}>
      {page ? (
        <Touchable
          scaleTo={0.985}
          onPress={() => router.push(`/endeks/${page.slug}` as never)}
          accessibilityRole="button"
          accessibilityLabel={label}
          accessibilityHint="Endeks sayfasını açar"
          style={styles.linked}
        >
          {body}
        </Touchable>
      ) : (
        <View accessible accessibilityLabel={label} style={styles.linked}>
          {body}
        </View>
      )}
      {failed ? (
        <View style={styles.failed}>
          <Text style={{ flex: 1, color: colors.textMuted, fontSize: FontSize.xs }}>
            Endeks değeri alınamadı. {levels.error}
          </Text>
          <PillButton label="Tekrar dene" onPress={levels.reload} />
        </View>
      ) : levels.status === "stale" ? (
        <FreshnessBanner
          status={levels.status}
          fetchedAt={levels.fetchedAt}
          refreshing={levels.refreshing}
          error={levels.error}
          onRetry={levels.reload}
        />
      ) : null}
    </Card>
  );
}

export function SectorDetail({ sectorKey }: { sectorKey: string }) {
  const router = useRouter();
  const universe = useMarketUniverse();
  const linked = sectorIndexOf(sectorKey);
  const levels = useIndexLevels(linked ? [linked.symbol] : NO_CODES);
  const financial = isFinancialSector(sectorKey);

  const universeRows = universe.data?.rows;
  const rows = useMemo(() => (universeRows ? sectorCompanies(universeRows, sectorKey) : null), [sectorKey, universeRows]);
  const atlasSlugs = useMemo(() => sectorRelatedAtlasSlugs(sectorKey), [sectorKey]);

  return (
    <GroupDetail
      title={sectorLabel(sectorKey, "tr")}
      eyebrow="KAP sektörü"
      lead={sectorEditorialLead(sectorKey, "tr")}
      siblings={{
        label: "Öne çıkan sektörler",
        items: [
          { key: "all", label: "Tüm sektörler", onPress: () => router.dismissTo("/sektor" as never) },
          ...FEATURED_SECTORS.filter((key) => key !== sectorKey).map((key) => ({
            key,
            label: sectorLabel(key, "tr"),
            // Replace, so going back leaves the sector pages instead of retracing every step.
            onPress: () => router.replace(`/sektor/${key}` as never),
          })),
        ],
      }}
      top={linked ? <LinkedIndexCard linked={linked} levels={levels} /> : null}
      universe={universe}
      rows={rows}
      summaryTitle="Sektör özeti ve medyan oranlar"
      countLabel="Şirket sayısı"
      secondMedian={financial ? "pb" : "ev_ebitda"}
      hideEvEbitda={financial}
      methodology="Medyan değerler en az 3 geçerli şirkete sahip kalemlerde gösterilir. F/K, PD/DD ve FD/FAVÖK medyanlarında yalnızca pozitif değerler, temettü veriminde ise yalnızca temettü ödeyenler sayılır."
      shortcutsTitle="Bu sektörde hazır taramalar"
      shortcuts={[
        {
          key: "pe_below_sector",
          label: "F/K medyan altı",
          onPress: () => openScreener({ sector: sectorKey, preset: "pe_below_sector" }),
        },
        {
          key: "roe_above_sector",
          label: "ROE medyan üstü",
          onPress: () => openScreener({ sector: sectorKey, preset: "roe_above_sector" }),
        },
      ]}
      onOpenScreener={() => openScreener({ sector: sectorKey })}
      atlasSlugs={atlasSlugs}
      listTitle="Sektör şirketleri"
      emptyMessage="Bu sektörde şu an listelenen şirket verisi bulunamadı."
      onRefresh={() => {
        universe.reload();
        levels.reload();
      }}
      refreshing={isFetching(universe) || (linked !== null && isFetching(levels))}
    />
  );
}

const styles = StyleSheet.create({
  card: { gap: Spacing.sm },
  linked: { flexDirection: "row", alignItems: "center", gap: Spacing.md, minHeight: 44 },
  linkedText: { flex: 1, gap: 2 },
  linkedLevel: { alignItems: "flex-end", gap: 2 },
  linkedValue: { fontSize: FontSize.md, fontWeight: "700", fontVariant: ["tabular-nums"] },
  failed: { flexDirection: "row", alignItems: "center", gap: Spacing.md },
});
