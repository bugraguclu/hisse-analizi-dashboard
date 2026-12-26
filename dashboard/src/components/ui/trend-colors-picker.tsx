"use client";

import { useSyncExternalStore } from "react";
import { TrendingDown, TrendingUp } from "lucide-react";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { useLocale } from "@/lib/locale-context";
import { DEFAULT_TREND_COLORS, getTrendColors, setTrendColors, subscribeTrendColors } from "@/lib/trend-colors";

/** Green/red or blue/orange for rising and falling prices, with the pair in use shown underneath. */
export function TrendColorsPicker() {
  const { t } = useLocale();
  const value = useSyncExternalStore(subscribeTrendColors, getTrendColors, () => DEFAULT_TREND_COLORS);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs">
        <span className="text-muted-foreground">{t("trendColors.label")}</span>
        <span className="flex items-center gap-2.5 font-medium">
          <span className="inline-flex items-center gap-1 text-up">
            <TrendingUp aria-hidden="true" className="h-3.5 w-3.5" />
            {t("trendColors.rise")}
          </span>
          <span className="inline-flex items-center gap-1 text-down">
            <TrendingDown aria-hidden="true" className="h-3.5 w-3.5" />
            {t("trendColors.fall")}
          </span>
        </span>
      </div>
      <SegmentedControl
        label={t("trendColors.label")}
        value={value}
        onChange={setTrendColors}
        options={[
          { value: "green-red", label: t("trendColors.greenRed") },
          { value: "blue-orange", label: t("trendColors.blueOrange") },
        ]}
      />
      <p className="text-[11px] leading-relaxed text-muted-foreground">{t("trendColors.hint")}</p>
    </div>
  );
}
