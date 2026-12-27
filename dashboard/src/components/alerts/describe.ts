"use client";

import { formatPercent, formatPrice } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import type { AlertRule } from "@/lib/alerts/model";

/** An alert's condition in words: "350,00 TL üstüne çıkınca". */
export function useDescribeRule() {
  const { t } = useLocale();
  return (rule: Pick<AlertRule, "kind" | "threshold" | "direction" | "min_severity">): string => {
    if (rule.kind === "kap") {
      return t(`alerts.describe.kap.${rule.min_severity === "INFO" || !rule.min_severity ? "ALL" : rule.min_severity}`);
    }
    if (rule.kind === "change_pct") {
      const digits = Number.isInteger(rule.threshold) ? 0 : 2;
      return t(`alerts.describe.change.${rule.direction ?? "both"}`, { pct: formatPercent(rule.threshold, digits) });
    }
    return t(`alerts.describe.${rule.kind}`, { price: formatPrice(rule.threshold) });
  };
}
