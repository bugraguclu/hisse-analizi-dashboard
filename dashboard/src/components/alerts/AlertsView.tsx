"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { isUnseen, nextSeenMark } from "@/lib/alerts/inbox";
import { formatMarketDate } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import { emptyAlertForm, formFromRule, inputFromRule, sameAlert, type AlertRuleInput } from "@/lib/alerts/model";
import type { DisplayedRule } from "@/lib/alerts/overlay";
import { motionScrollBehavior } from "@/hooks/use-motion-allowed";
import { AlertRow } from "./AlertRow";
import { AlertRuleForm } from "./AlertRuleForm";
import { useDescribeRule } from "./describe";
import { PushPermissionCard } from "./PushPermissionCard";
import { useAlertDeliveries, useAlertErrorText, useAlertMutations, useAlertPrices, useAlertRules, useAlertsSeen, readAlertsSeen } from "./use-alerts";
import { usePush } from "./use-push";

export function AlertsView() {
  const { t, locale } = useLocale();
  const rules = useAlertRules();
  const deliveries = useAlertDeliveries();
  const { create, update, remove } = useAlertMutations();
  const describe = useDescribeRule();
  const [editing, setEditing] = useState<DisplayedRule | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [adding, setAdding] = useState(false);
  const push = usePush();
  const errorText = useAlertErrorText();
  const formRef = useRef<HTMLElement>(null);
  const listTitleRef = useRef<HTMLHeadingElement>(null);
  const list = rules.rules;
  const prices = useAlertPrices(list);
  const newestFirst = [...list].reverse();
  const waiting = list.filter((rule) => rule.enabled && rule.state !== "done").length;
  // With alerts in place the page is a list first; the form opens on request.
  const formOpen = adding || editing !== null || (list.length === 0 && !rules.isLoading);

  // Fired alerts opened here are seen; the ones that were new on arrival stay marked for this visit.
  const { seenAt, markSeen } = useAlertsSeen();
  const [seenOnArrival] = useState(readAlertsSeen);
  useEffect(() => {
    const mark = nextSeenMark(deliveries.data ?? [], seenAt);
    if (mark) markSeen(mark);
  }, [deliveries.data, markSeen, seenAt]);

  const editingId = editing?.id ?? null;
  useEffect(() => {
    if (!editingId && !adding) return;
    const form = formRef.current;
    form?.scrollIntoView({ block: "nearest", behavior: motionScrollBehavior() });
    form?.querySelector<HTMLElement>("input, select")?.focus({ preventScroll: true });
  }, [adding, editingId]);

  const closeForm = () => {
    setEditing(null);
    setAdding(false);
  };

  const backToList = () => {
    listTitleRef.current?.scrollIntoView({ block: "start", behavior: motionScrollBehavior() });
    listTitleRef.current?.focus({ preventScroll: true });
  };

  const cancel = () => {
    closeForm();
    backToList();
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
      closeForm();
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
      if (editing?.id === rule.id) closeForm();
      listTitleRef.current?.focus({ preventScroll: true });
      toast(t("alerts.deletedAs", { ticker: rule.ticker, rule: describe(rule) }), {
        duration: 8000,
        action: { label: t("watchlist.undo"), onClick: () => void restore(rule) },
      });
    } catch (error) {
      toast.error(errorText(error));
    }
  };

  const deliveryList = (deliveries.data ?? []).filter((delivery) => delivery.kind !== "test");

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <PageHeader title={t("alerts.title")} description={t("alerts.description")} />

      <PushPermissionCard push={push} waiting={waiting} />

      {formOpen ? (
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
            onCancel={editing || adding ? cancel : undefined}
          />
        </section>
      ) : null}

      <section aria-labelledby="alerts-list-title" className="space-y-3">
        <div className="flex min-h-8 items-center justify-between gap-4">
          <h2 ref={listTitleRef} tabIndex={-1} id="alerts-list-title" className="scroll-mt-24 text-sm font-semibold text-foreground outline-none">
            {t("alerts.listTitle")}
            {list.length > 0 ? <span className="font-normal text-muted-foreground"> · {list.length}</span> : null}
          </h2>
          {!formOpen && !rules.isLoading ? (
            <Button variant="outline" onClick={() => setAdding(true)}>
              <Plus aria-hidden="true" /> {t("alerts.newRule")}
            </Button>
          ) : null}
        </div>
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
            {newestFirst.map((rule) => (
              <AlertRow
                key={rule.id}
                rule={rule}
                last={prices.get(rule.ticker)}
                current={rule.id === editingId}
                onSetEnabled={(enabled) => void setEnabled(rule, enabled)}
                onEdit={() => setEditing(rule)}
                onDelete={() => void del(rule)}
              />
            ))}
          </ul>
        )}
        <p className="text-2xs leading-relaxed text-muted-foreground">{t("alerts.delayNote")}</p>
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
                  {isUnseen(delivery, seenOnArrival) ? <Badge className="ml-2">{t("alerts.new")}</Badge> : null}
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
