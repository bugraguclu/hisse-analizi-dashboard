import React, { useMemo, useState } from "react";
import { useRouter } from "expo-router";
import {
  DISCOVERY_INDICES,
  INDEX_GROUP_LABELS,
  type DiscoveryIndex,
} from "../../../dashboard/src/lib/discovery.ts";
import type { ChartPeriod } from "../../../dashboard/src/types/index.ts";
import { indexApi, indexConstituents } from "../../lib/indexApi";
import { PRESET_BY_ID } from "../../lib/screener";
import { useMarketUniverse } from "../../lib/useMarketUniverse";
import { isFetching, useResource } from "../../lib/useResource";
import { GroupDetail } from "./GroupDetail";
import { IndexChartCard } from "./IndexChartCard";
import { openScreener } from "./links";
import { useIndexLevels } from "./useIndexLevels";

export function IndexDetail({ entry }: { entry: DiscoveryIndex }) {
  const router = useRouter();
  const { code } = entry;
  const [period, setPeriod] = useState<ChartPeriod>("3mo");
  const universe = useMarketUniverse();
  const levels = useIndexLevels();
  const history = useResource({
    key: `index:history:${code}:${period}`,
    cacheKey: `index_history_${code}_${period}`,
    fetcher: (signal) => indexApi.history(code, period, signal),
    isEmpty: (data) => data.bars.length === 0,
  });

  const universeRows = universe.data?.rows;
  const rows = useMemo(() => (universeRows ? indexConstituents(universeRows, code) : null), [code, universeRows]);

  return (
    <GroupDetail
      title={entry.name.tr}
      eyebrow={`${INDEX_GROUP_LABELS[entry.group].tr} · ${code}`}
      lead={entry.lead.tr}
      siblings={{
        label: "Diğer BIST endeksleri",
        items: [
          { key: "all", label: "Tüm endeksler", onPress: () => router.dismissTo("/endeks" as never) },
          ...DISCOVERY_INDICES.filter((item) => item.code !== code).map((item) => ({
            key: item.code,
            label: item.name.tr,
            // Replace, so going back leaves the index pages instead of retracing every step.
            onPress: () => router.replace(`/endeks/${item.slug}` as never),
          })),
        ],
      }}
      top={
        <IndexChartCard
          name={entry.name.tr}
          quote={levels.data?.[code] ?? null}
          quotePending={levels.status === "loading"}
          history={history}
          period={period}
          onPeriodChange={setPeriod}
        />
      }
      universe={universe}
      rows={rows}
      summaryTitle="Bileşen özeti ve medyan oranlar"
      countLabel="Bileşen sayısı"
      secondMedian="pb"
      hideEvEbitda={code === "XBANK" || code === "XUMAL"}
      methodology={entry.methodology.tr}
      shortcutsTitle="Bu endekste hazır taramalar"
      shortcuts={entry.presetIds.flatMap((preset) => {
        const label = PRESET_BY_ID.get(preset)?.label;
        return label ? [{ key: preset, label, onPress: () => openScreener({ index: code, preset }) }] : [];
      })}
      onOpenScreener={() => openScreener({ index: code })}
      atlasSlugs={entry.relatedAtlasSlugs}
      listTitle="Endeks bileşenleri"
      emptyMessage="Bu endeks için bileşen listesi şu an alınamadı."
      onRefresh={() => {
        universe.reload();
        levels.reload();
        history.reload();
      }}
      refreshing={isFetching(universe) || isFetching(levels) || isFetching(history)}
    />
  );
}
