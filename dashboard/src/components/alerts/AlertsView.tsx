"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { formatMarketDate, formatNumber, formatPrice } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import { emptyAlertForm, formFromRule, inputFromRule, sameAlert, type AlertRule, type AlertRuleInput } from "@/lib/alerts/model";
import type { DisplayedRule } from "@/lib/alerts/overlay";
import { motionScrollBehavior } from "@/hooks/use-motion-allowed";
import { cn } from "@/lib/utils";
import { AlertRuleForm } from "./AlertRuleForm";
import { PushPermissionCard } from "./PushPermissionCard";
import { useAlertDeliveries, useAlertErrorText, useAlertMutations, useAlertRules } from "./use-alerts";

export function useDescribeRule() {
  const { t } = useLocale();
  return (rule: Pick<AlertRule, "kind" | "threshold" | "direction" | "min_severity">): string => {
    if (rule.kind === "kap") return t("alerts.describe.kap", { severity: t(`alerts.severity.${rule.min_severity === "INFO" || !rule.min_severity ? "ALL" : rule.min_severity}`) });
    if (rule.kind === "change_pct") {
      return t("alerts.describe.change_pct", {
        direction: t(`alerts.describe.dir.${rule.direction ?? "both"}`),
        pct: formatNumber(rule.threshold, 1),
      });
    }
    return t(`alerts.describe.${rule.kind}`, { price: formatPrice(rule.threshold) });
  };
}

export function AlertsView() {
  const { t, locale } = useLocale();
  const rules = useAlertRules();
  const deliveries = useAlertDeliveries();
  const { create, update, remove } = useAlertMutations();
  const describe = useDescribeRule();
  const [editing, setEditing] = useState<DisplayedRule | null>(null);
  const [formKey, setFormKey] = useState(0);
  const errorText = useAlertErrorText();
  const formRef = useRef<HTMLElement>(null);
  const listTitleRef = useRef<HTMLHeadingElement>(null);
  const list = rules.rules;

  // The form sits below the list: "Edit" has to bring it into view, or nothing seems to happen.
  const editingId = editing?.id ?? null;
  useEffect(() => {
    if (!editingId) return;
    const form = formRef.current;
    form?.scrollIntoView({ block: "center", behavior: motionScrollBehavior() });
    form?.querySelector<HTMLElement>("select, input:not([readonly])")?.focus({ preventScroll: true });
  }, [editingId]);

  const backToList = () => {
    listTitleRef.current?.scrollIntoView({ block: "start", behavior: motionScrollBehavior() });
    listTitleRef.current?.focus({ preventScroll: true });
  };

  const save = async (input: AlertRuleInput) => {
    const twin = list.find((rule) => rule.id !== editing?.id && sameAlert(rule, input));
    if (twin) {
      toast.warning(t("alerts.duplicate", { ticker: twin.ticker }));
      return;
    }
    try {
      if (editing) await update(editing, input);
      else await create(input);
      toast.success(t("alerts.savedAs", { ticker: input.ticker, rule: describe(input) }));
      setEditing(null);
      setFormKey((key) => key + 1);
      backToList();
    } catch (error) {
      toast.error(errorText(error));
    }
  };

  const setEnabled = async (rule: DisplayedRule, enabled: boolean) => {
    try {
      await update(rule, { ...inputFromRule(rule), enabled });
    } catch (error) {
      toast.error(errorText(error));
    }
  };

  const restore = async (rule: DisplayedRule) => {
    try {
      await create(inputFromRule(rule));
      toast.success(t("alerts.restored"));
    } catch (error) {
      toast.error(errorText(error));
    }
  };

  const del = async (rule: DisplayedRule) => {
    try {
      await remove(rule);
      if (editing?.id === rule.id) setEditing(null);
      listTitleRef.current?.focus({ preventScroll: true });
      toast(t("alerts.deletedAs", { ticker: rule.ticker, rule: describe(rule) }), {
        duration: 8000,
        action: { label: t("watchlist.undo"), onClick: () => void restore(rule) },
      });
    } catch (error) {
      toast.error(errorText(error));
    }
  };

  const deliveryList = useMemo(() => deliveries.data ?? [], [deliveries.data]);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <PageHeader title={t("alerts.title")} description={t("alerts.description")} />
      <p className="text-xs text-muted-foreground">{t("alerts.delayNote")}</p>

      <PushPermissionCard />

      <section aria-labelledby="alerts-list-title" className="space-y-3">
        <h2 ref={listTitleRef} tabIndex={-1} id="alerts-list-title" className="scroll-mt-24 text-sm font-semibold text-foreground outline-none">
          {t("alerts.listTitle")}
          {list.length > 0 ? <span className="font-normal text-muted-foreground"> · {list.length}</span> : null}
        </h2>
        {rules.isError && list.length === 0 ? (
          <p role="alert" className="text-ui text-destructive">
            {t("alerts.loadError")}{" "}
            <Button variant="text" touch="area" onClick={() => void rules.refetch()}>
              {t("common.retry")}
            </Button>
          </p>
        ) : rules.isLoading && list.length === 0 ? (
          <p className="text-ui text-muted-foreground">{t("common.loading")}</p>
        ) : list.length === 0 ? (
          <p className="text-ui text-muted-foreground">{t("alerts.empty")}</p>
        ) : (
          <ul className="divide-y divide-border border-y border-border">
            {list.map((rule) => (
              <li key={rule.id} aria-current={rule.id === editingId || undefined} className="-mx-2 flex rounded-md px-2 aria-[current]:bg-muted/60 flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
                <div className="min-w-0 space-y-0.5">
                  <p className="text-ui text-foreground">
                    <Link href={`/hisse/${rule.ticker}`} className="font-mono font-semibold underline-offset-4 hover:underline">
                      {rule.ticker}
                    </Link>
                    <span className="text-muted-foreground"> · </span>
                    {describe(rule)}
                  </p>
                  <p className="text-2xs text-muted-foreground">
                    <span className={cn(rule.state === "armed" || rule.state === "active" ? "text-foreground" : undefined)}>
                      {t(`alerts.state.${rule.state}`)}
                    </span>
                    {rule.last_triggered_at ? ` · ${t("alerts.lastFired", { time: formatMarketDate(rule.last_triggered_at, "dayMonthTime") })}` : null}
                    {rule.sync !== "synced" ? (
                      <span className={cn("ml-1", rule.sync === "pending" ? "text-muted-foreground" : "text-warn")}>· {t(`outbox.state.${rule.sync}`)}</span>
                    ) : null}
                  </p>
                </div>
                <div className="-ml-2.5 flex shrink-0 gap-1 sm:ml-0">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void setEnabled(rule, !rule.enabled)}
                    aria-label={`${t(rule.enabled ? "alerts.pause" : "alerts.resume")}: ${rule.ticker}, ${describe(rule)}`}
                  >
                    {t(rule.enabled ? "alerts.pause" : "alerts.resume")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setEditing(rule)} aria-label={`${t("alerts.edit")}: ${rule.ticker}, ${describe(rule)}`}>
                    {t("alerts.edit")}
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => void del(rule)} aria-label={`${t("alerts.delete")}: ${rule.ticker}, ${describe(rule)}`}>
                    {t("alerts.delete")}
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section ref={formRef} aria-labelledby="alerts-form-title" className="card-surface scroll-mt-24 space-y-3 p-4">
        <h2 id="alerts-form-title" className="text-sm font-semibold text-foreground">
          {editing ? `${t("alerts.editRule")} · ${editing.ticker}` : t("alerts.newRule")}
        </h2>
        <AlertRuleForm
          key={editing ? `edit-${editing.id}-${editing.version}` : `new-${formKey}`}
          initial={editing ? formFromRule(editing, locale !== "en") : emptyAlertForm()}
          lockTicker={editing !== null}
          submitLabel={editing ? t("alerts.save") : t("alerts.create")}
          onSubmit={save}
          onCancel={editing ? () => setEditing(null) : undefined}
        />
      </section>

      <section aria-labelledby="alerts-deliveries-title" className="space-y-3">
        <h2 id="alerts-deliveries-title" className="text-sm font-semibold text-foreground">
          {t("alerts.deliveriesTitle")}
        </h2>
        {deliveries.isError && deliveryList.length === 0 ? (
          <p role="alert" className="text-ui text-destructive">
            {t("alerts.deliveriesError")}{" "}
            <Button variant="text" touch="area" onClick={() => void deliveries.refetch()}>
              {t("common.retry")}
            </Button>
          </p>
        ) : deliveries.isLoading ? (
          <p className="text-ui text-muted-foreground">{t("common.loading")}</p>
        ) : deliveryList.length === 0 ? (
          <p className="text-ui text-muted-foreground">{t("alerts.deliveriesEmpty")}</p>
        ) : (
          <ul className="divide-y divide-border border-y border-border">
            {deliveryList.map((delivery) => (
              <li key={delivery.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2.5">
                <div className="min-w-0">
                  <Link href={delivery.url} className="text-ui text-foreground underline-offset-4 hover:underline">
                    {delivery.title}
                  </Link>
                  <p className="text-2xs text-muted-foreground">{delivery.body}</p>
                </div>
                <p className="shrink-0 font-mono text-2xs text-muted-foreground">
                  {t(`alerts.delivery.${delivery.status}`)} · {formatMarketDate(delivery.sent_at ?? delivery.created_at, "dayMonthTime")}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <p className="text-2xs leading-relaxed text-muted-foreground">{t("alerts.keyNote")}</p>
    </div>
  );
}
