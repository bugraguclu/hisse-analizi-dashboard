import React, { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import type { StockKey } from "../../dashboard/src/components/stock/i18n-dict.ts";
import { stockText } from "../../dashboard/src/components/stock/i18n-dict.ts";
import {
  type CompanyPeers,
  componentLabel,
  parseCompanyPeers,
  type Peer,
  type PeerValueKey,
  reasonText,
  visibleReasons,
} from "../../dashboard/src/components/stock/peers.ts";
import { type CompanySector, parseCompanySector } from "../../dashboard/src/components/stock/sector.ts";
import { sectorLabel } from "../../dashboard/src/lib/sectors.ts";
import { MobileApiError, requestJson } from "../lib/api";
import {
  EMPTY_VALUE,
  formatCompactTry,
  formatInteger,
  formatNumber,
  formatPercent,
  formatRatio,
  formatSignedPercent,
} from "../lib/format";
import { openAppPath } from "../lib/openAppPath";
import { FontSize, Spacing, useThemeColors } from "../lib/theme";
import { useResource } from "../lib/useResource";
import { ErrorCard, FreshnessBanner, LoadingBlock, SectionCard } from "./StatusViews";
import { haptic, Icon } from "./ui";

export interface PeersPanelProps {
  ticker: string;
}

/** Companies listed before "Tümünü göster". */
const TOP_PEERS = 5;

/** Same columns and order as the web card. */
const COLUMNS: readonly { metric: PeerValueKey; label: StockKey; format: (value: number) => string }[] = [
  { metric: "market_cap", label: "peers.col.marketCap", format: (v) => formatCompactTry(v) },
  { metric: "revenue", label: "similar.col.revenue", format: (v) => formatCompactTry(v) },
  { metric: "ebitda_margin", label: "similar.col.ebitdaMargin", format: (v) => formatPercent(v, 1) },
  { metric: "net_margin", label: "peers.col.netMargin", format: (v) => formatPercent(v, 1) },
  { metric: "roe", label: "peers.col.roe", format: (v) => formatPercent(v, 1) },
  { metric: "debt_to_equity", label: "similar.col.debtToEquity", format: (v) => formatRatio(v) },
  { metric: "revenue_growth_yoy", label: "similar.col.growth", format: (v) => formatSignedPercent(v, 1) },
  { metric: "pe", label: "stats.pe", format: (v) => formatNumber(v) },
  { metric: "pb", label: "stats.pb", format: (v) => formatNumber(v) },
];

type Column = (typeof COLUMNS)[number];

interface TableRow {
  key: string;
  label: string;
  /** Read out instead of `label`. */
  spoken: string;
  cells: string[];
  highlighted: boolean;
  onPress?: () => void;
}

/** The parsers return null for a stock without a KAP sector and for an unreadable body; only the first is "nothing to show". */
async function fetchView<T>(path: string, parse: (raw: unknown) => T | null, signal: AbortSignal): Promise<T | null> {
  const raw = await requestJson<{ available?: unknown } | null>(path, { signal });
  const view = parse(raw);
  if (view === null && raw?.available !== false) {
    throw new MobileApiError(200, "Geçersiz sunucu yanıtı.", "invalid_response");
  }
  return view;
}

/** The sector median of a compared figure; null when the sector view has none (revenue is not ranked there). */
function sectorMedian(sector: CompanySector, metric: PeerValueKey): number | null {
  return metric === "revenue" ? null : (sector.metrics[metric]?.median ?? null);
}

function cellText(values: Peer["values"], loss: boolean, column: Column): string {
  const value = values[column.metric];
  if (value != null) return column.format(value);
  return column.metric === "pe" && loss ? stockText("score.lossMaking", "tr") : EMPTY_VALUE;
}

/** Why these companies: the pool the candidates came from. */
function scopeText(data: CompanyPeers): string | null {
  const sector = sectorLabel(data.sector.key, "tr", data.sector.kapName);
  const industry = data.industry?.name;
  if (data.scope === "sector") {
    return industry
      ? stockText("similar.scope.sector", "tr", { industry, count: data.industry?.size ?? 1, sector })
      : stockText("similar.scope.sectorNoIndustry", "tr", { sector });
  }
  if (!industry) return null;
  if (data.scope === "industry") return stockText("similar.scope.industry", "tr", { industry });
  if (data.scope === "industry_wide") return stockText("similar.scope.industryWide", "tr", { industry, sector });
  return null;
}

const openStock = (symbol: string) => openAppPath(`/hisse/${encodeURIComponent(symbol)}`);

/** Names stay in view while the figures scroll sideways, so both halves share fixed row heights. */
function ComparisonTable({ columns, rows }: { columns: readonly Column[]; rows: readonly TableRow[] }) {
  const colors = useThemeColors();
  const { fontScale } = useWindowDimensions();
  const scale = Math.max(1, fontScale);
  const height = Math.round(44 * scale);
  const nameWidth = Math.round(112 * Math.min(scale, 1.4));
  const cellWidth = Math.round(104 * scale);
  const line = { height, borderBottomColor: colors.separator };
  const background = (row: TableRow) => (row.highlighted ? colors.bgSecondary : "transparent");

  return (
    <View style={styles.table}>
      <View style={{ width: nameWidth }}>
        <View style={[styles.nameCell, line]}>
          <Text style={[styles.head, { color: colors.textMuted }]}>{stockText("peers.stock", "tr")}</Text>
        </View>
        {rows.map((row, idx) => (
          <Pressable
            key={row.key}
            onPress={row.onPress}
            accessibilityRole={row.onPress ? "link" : "text"}
            accessibilityLabel={row.spoken}
            style={({ pressed }) => [
              styles.nameCell,
              line,
              idx === rows.length - 1 && styles.lastRow,
              { backgroundColor: background(row), opacity: pressed && row.onPress ? 0.6 : 1 },
            ]}
          >
            <Text
              numberOfLines={2}
              style={{ color: row.onPress ? colors.accent : colors.textPrimary, fontSize: FontSize.xs, fontWeight: "600" }}
            >
              {row.label}
            </Text>
          </Pressable>
        ))}
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator style={{ flex: 1 }}>
        <View>
          <View style={[styles.cells, line]} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
            {columns.map((column) => (
              <Text
                key={column.metric}
                numberOfLines={2}
                style={[styles.head, styles.cell, { width: cellWidth, color: colors.textMuted }]}
              >
                {stockText(column.label, "tr")}
              </Text>
            ))}
          </View>
          {rows.map((row, idx) => (
            <View
              key={row.key}
              accessible
              accessibilityLabel={`${row.spoken}: ${columns
                .map((column, i) => `${stockText(column.label, "tr")} ${row.cells[i] === EMPTY_VALUE ? "veri yok" : row.cells[i]}`)
                .join(", ")}`}
              style={[styles.cells, line, idx === rows.length - 1 && styles.lastRow, { backgroundColor: background(row) }]}
            >
              {row.cells.map((cell, i) => (
                <Text
                  key={columns[i].metric}
                  numberOfLines={1}
                  style={[
                    styles.cell,
                    {
                      width: cellWidth,
                      color: cell === EMPTY_VALUE ? colors.textMuted : colors.textPrimary,
                      fontSize: FontSize.xs,
                      fontWeight: row.highlighted ? "600" : "400",
                    },
                  ]}
                >
                  {cell}
                </Text>
              ))}
            </View>
          ))}
        </View>
      </ScrollView>
    </View>
  );
}

function PeerRow({ peer, kapNames, isLast }: { peer: Peer; kapNames: Record<string, string>; isLast: boolean }) {
  const colors = useThemeColors();
  const reasons = visibleReasons(peer).map((item) => reasonText(item, "tr", kapNames));
  const why = reasons.length > 0 ? reasons.join(" · ") : stockText("similar.noReason", "tr");
  const score = `${stockText("similar.score", "tr")} ${formatInteger(peer.score)}`;
  return (
    <Pressable
      onPress={() => openStock(peer.symbol)}
      accessibilityRole="link"
      accessibilityLabel={[peer.symbol, peer.name, score, why]
        .filter(Boolean)
        .join(", ")}
      style={({ pressed }) => [
        styles.peer,
        !isLast ? { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.separator } : null,
        { opacity: pressed ? 0.6 : 1 },
      ]}
    >
      <View style={{ flex: 1, gap: 2 }}>
        <View style={styles.peerTop}>
          <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, fontWeight: "600" }}>{peer.symbol}</Text>
          <Text style={{ color: colors.textSecondary, fontSize: FontSize.xs, fontVariant: ["tabular-nums"] }}>{score}</Text>
        </View>
        {peer.name ? (
          <Text style={{ color: colors.textMuted, fontSize: FontSize.xs }} numberOfLines={1}>
            {peer.name}
          </Text>
        ) : null}
        <Text style={{ color: colors.textSecondary, fontSize: FontSize.xs, lineHeight: 17 }}>
          {why}
        </Text>
      </View>
      <Icon name="chevron.right" size={12} color={colors.textMuted} weight="semibold" />
    </Pressable>
  );
}

function TextButton({
  label,
  onPress,
  expanded,
}: {
  label: string;
  onPress: () => void;
  expanded?: boolean;
}) {
  const colors = useThemeColors();
  return (
    <Pressable
      onPress={() => {
        haptic.selection();
        onPress();
      }}
      accessibilityRole="button"
      accessibilityState={expanded === undefined ? undefined : { expanded }}
      style={({ pressed }) => [styles.textButton, { opacity: pressed ? 0.6 : 1 }]}
    >
      <Text style={{ color: colors.accent, fontSize: FontSize.sm, fontWeight: "500" }}>{label}</Text>
    </Pressable>
  );
}

/**
 * The companies most like this one, why each was picked, and their figures next to the
 * stock's and the KAP sector median. A different figure is information, not a verdict,
 * so nothing is coloured. Draws nothing for a stock without a KAP sector.
 */
export function PeersPanel({ ticker }: PeersPanelProps): React.ReactElement | null {
  const colors = useThemeColors();
  const [expanded, setExpanded] = useState(false);
  const [showMethod, setShowMethod] = useState(false);
  const symbol = encodeURIComponent(ticker);

  const peersRes = useResource({
    key: `peers:${ticker}`,
    cacheKey: `peers_${ticker}`,
    fetcher: (signal) => fetchView(`/fundamentals/${symbol}/peers`, parseCompanyPeers, signal),
    isEmpty: (value) => value === null,
  });
  const data = peersRes.data;
  const hasPeers = data !== null && data.peers.length > 0;
  // The medians come from the sector view, as on the web; the list does not wait for them.
  const sectorRes = useResource({
    key: `peers-sector:${ticker}`,
    cacheKey: `peers_sector_${ticker}`,
    enabled: hasPeers,
    fetcher: (signal) => fetchView(`/fundamentals/${symbol}/sector`, parseCompanySector, signal),
    isEmpty: (value) => value === null,
  });
  const sector = sectorRes.data;

  if (!data) {
    if (peersRes.error) {
      return <ErrorCard title="Benzer şirketler alınamadı" message={peersRes.error} onRetry={peersRes.reload} />;
    }
    return peersRes.status === "loading" ? <LoadingBlock message="Benzer şirketler yükleniyor…" /> : null;
  }

  const title = stockText("similar.title", "tr");
  const staleBanner =
    peersRes.status === "stale" ? (
      <FreshnessBanner
        status={peersRes.status}
        fetchedAt={peersRes.fetchedAt}
        refreshing={peersRes.refreshing}
        error={peersRes.error}
        onRetry={peersRes.reload}
      />
    ) : null;
  if (!hasPeers) {
    return (
      <SectionCard title={title}>
        {staleBanner}
        <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>{stockText("similar.empty", "tr")}</Text>
      </SectionCard>
    );
  }

  const note = { color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 17 } as const;
  const kapNames = { [data.sector.key]: data.sector.kapName };
  const shown = expanded ? data.peers : data.peers.slice(0, TOP_PEERS);
  // Banks have no EBITDA margin or revenue: a column nobody has a value for is left out.
  const columns = COLUMNS.filter(({ metric }) =>
    [data.company, ...data.peers].some((company) => company.values[metric] != null),
  );
  const medians = sector ? columns.map(({ metric }) => sectorMedian(sector, metric)) : [];
  const hasMedian = medians.some((value) => value !== null);

  const rows: TableRow[] = [
    {
      key: "self",
      label: data.company.symbol,
      spoken: `${data.company.symbol} ${stockText("peers.thisStock", "tr")}`,
      cells: columns.map((column) => cellText(data.company.values, data.company.loss, column)),
      highlighted: true,
    },
    ...(hasMedian
      ? [
          {
            key: "median",
            label: stockText("peers.average", "tr"),
            spoken: stockText("peers.average", "tr"),
            cells: columns.map((column, i) => {
              const median = medians[i];
              return median === null ? EMPTY_VALUE : column.format(median);
            }),
            highlighted: true,
          },
        ]
      : []),
    ...shown.map((peer) => ({
      key: peer.symbol,
      label: peer.symbol,
      spoken: peer.symbol,
      cells: columns.map((column) => cellText(peer.values, peer.loss, column)),
      highlighted: false,
      onPress: () => openStock(peer.symbol),
    })),
  ];

  const weights = data.weights
    .map(({ metric, weight }) => `${componentLabel(metric, "tr")} ${formatInteger(weight)}`)
    .join(" · ");

  return (
    <SectionCard title={title} subtitle={scopeText(data)}>
      {staleBanner}

      <View>
        {shown.map((peer, index) => (
          <PeerRow key={peer.symbol} peer={peer} kapNames={kapNames} isLast={index === shown.length - 1} />
        ))}
      </View>
      {data.peers.length > TOP_PEERS ? (
        <TextButton
          label={
            expanded
              ? stockText("common.showLess", "tr")
              : stockText("common.showAllCount", "tr", { count: data.peers.length })
          }
          expanded={expanded}
          onPress={() => setExpanded((value) => !value)}
        />
      ) : null}

      {columns.length > 0 ? <ComparisonTable columns={columns} rows={rows} /> : null}
      {sector && !hasMedian && sector.size < sector.minCompanies ? (
        <Text style={note}>
          {stockText("peers.noMedian", "tr", { count: sector.size, min: sector.minCompanies })}
        </Text>
      ) : null}
      {sectorRes.error ? (
        <View style={styles.medianError}>
          <Text style={[note, { flex: 1 }]}>
            {sector ? "Sektör medyanı güncellenemedi, eski kayıt gösteriliyor." : "Sektör medyanı alınamadı."}
          </Text>
          <TextButton label="Tekrar dene" onPress={sectorRes.reload} />
        </View>
      ) : null}
      {data.unavailable.length > 0 ? (
        <Text style={note}>
          {stockText("similar.unavailable", "tr", {
            metrics: data.unavailable.map((metric) => componentLabel(metric, "tr")).join(", "),
          })}
        </Text>
      ) : null}

      <TextButton
        label="Puan nasıl hesaplanıyor?"
        expanded={showMethod}
        onPress={() => setShowMethod((value) => !value)}
      />
      {showMethod ? (
        <Text style={note}>
          {[
            stockText("similar.scoreTitle", "tr"),
            `${stockText("similar.reasonTitle", "tr", { ticker })}.`,
            stockText("similar.footer", "tr", { weights }),
          ].join(" ")}
        </Text>
      ) : null}
    </SectionCard>
  );
}

const styles = StyleSheet.create({
  // A rule stands between two rows, never after the last one.
  lastRow: { borderBottomWidth: 0 },
  peer: { minHeight: 44, flexDirection: "row", alignItems: "center", gap: Spacing.md, paddingVertical: 10 },
  peerTop: { flexDirection: "row", alignItems: "baseline", justifyContent: "space-between", gap: Spacing.sm },
  table: { flexDirection: "row" },
  head: { fontSize: 11, fontWeight: "600" },
  nameCell: { justifyContent: "center", paddingHorizontal: Spacing.xs, borderBottomWidth: StyleSheet.hairlineWidth },
  cells: { flexDirection: "row", alignItems: "center", borderBottomWidth: StyleSheet.hairlineWidth },
  cell: { textAlign: "right", paddingHorizontal: Spacing.sm, fontVariant: ["tabular-nums"] },
  medianError: { flexDirection: "row", alignItems: "center", gap: Spacing.sm },
  textButton: { minHeight: 44, minWidth: 44, justifyContent: "center", alignSelf: "flex-start" },
});
