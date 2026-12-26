"use client";

import Link from "next/link";
import { Button } from "@/components/ui/button";
import { thresholdPosition } from "@/lib/alerts/model";
import type { DisplayedRule } from "@/lib/alerts/overlay";
import { formatChangePercent, formatMarketDate, formatPrice } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";
import { useDescribeRule } from "./describe";
import type { LastPrice } from "./use-alerts";

/** One alert: its condition, whether it is watching, how far the price is, and its actions. */
export function AlertRow({
  rule,
  last,
  current,
  onSetEnabled,
  onEdit,
  onDelete,
}: {
  rule: DisplayedRule;
  last: LastPrice | undefined;
  /** This alert is open in the form. */
  current: boolean;
  onSetEnabled: (enabled: boolean) => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { t } = useLocale();
  const describe = useDescribeRule();
  const condition = describe(rule);
  const name = `${rule.ticker}, ${condition}`;
  const position = thresholdPosition(rule.kind, rule.threshold, last?.price ?? null);
  const watching = rule.state === "armed" || rule.state === "active";
  // A one-time alert that fired is over: the useful action is to set it again, not to pause it.
  const again = rule.state === "done";
  const toggle = again ? "alerts.setAgain" : rule.enabled ? "alerts.pause" : "alerts.resume";
  const facts = [
    last?.price != null && rule.kind !== "kap" ? t("alerts.rowPrice", { price: formatPrice(last.price) }) : null,
    rule.enabled && !again && position && !position.beyond ? t("alerts.distance", { pct: formatChangePercent(position.distancePct, 1) }) : null,
    rule.kind === "change_pct" && last?.changePct != null ? t("alerts.currentChange", { pct: formatChangePercent(last.changePct) }) : null,
    rule.last_triggered_at ? t("alerts.lastFired", { time: formatMarketDate(rule.last_triggered_at, "dayMonthTime") }) : null,
  ].filter((fact): fact is string => fact !== null);

  return (
    <li
      aria-current={current || undefined}
      className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3 aria-[current]:-mx-2 aria-[current]:rounded-md aria-[current]:bg-muted/60 aria-[current]:px-2"
    >
      <div className="min-w-0 flex-1 basis-64 space-y-1">
        <p className="text-ui text-foreground">
          <Link href={`/hisse/${rule.ticker}`} className="font-mono font-semibold underline-offset-4 hover:underline">
            {rule.ticker}
          </Link>
          <span className="text-muted-foreground"> · </span>
          {condition}
        </p>
        <p className="text-2xs leading-relaxed text-muted-foreground">
          <span className={cn("font-medium", (watching || again || rule.state === "cooldown") && "text-foreground")}>{t(`alerts.state.${rule.state}`)}</span>
          {facts.map((fact) => (
            <span key={fact}> · {fact}</span>
          ))}
          {rule.sync !== "synced" ? (
            <span className={cn(rule.sync !== "pending" && "text-warn")}> · {t(`outbox.state.${rule.sync}`)}</span>
          ) : null}
        </p>
      </div>
      <div className="-ml-2.5 flex shrink-0 gap-1 sm:ml-0">
        <Button size="sm" variant="ghost" onClick={() => onSetEnabled(again || !rule.enabled)} aria-label={`${t(toggle)}: ${name}`}>
          {t(toggle)}
        </Button>
        <Button size="sm" variant="ghost" onClick={onEdit} aria-label={`${t("alerts.edit")}: ${name}`}>
          {t("alerts.edit")}
        </Button>
        <Button size="sm" variant="danger" onClick={onDelete} aria-label={`${t("alerts.delete")}: ${name}`}>
          {t("alerts.delete")}
        </Button>
      </div>
    </li>
  );
}
