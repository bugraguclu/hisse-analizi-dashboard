"use client";

import { useId, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BellPlus, Check, X } from "lucide-react";
import { toast } from "sonner";
import { Button, buttonVariants } from "@/components/ui/button";
import { emptyAlertForm, sameAlert, type AlertRuleInput } from "@/lib/alerts/model";
import { useLocale } from "@/lib/locale-context";
import { AlertRuleForm } from "./AlertRuleForm";
import { useDescribeRule } from "./describe";
import { PushPermissionCard } from "./PushPermissionCard";
import { useAlertErrorText, useAlertMutations, useAlertRules } from "./use-alerts";
import { usePush } from "./use-push";

type View = "closed" | "form" | { saved: string };

/**
 * "Alarm kur" on the stock page: the rule form in a dialog, the stock's existing alerts, and,
 * while notifications are off, a second step that offers to turn them on. An alert that cannot
 * reach the user must not look finished.
 */
export function AlertQuickAction({
  ticker,
  currentPrice,
  currentChange = null,
}: {
  ticker: string;
  currentPrice: number | null;
  currentChange?: number | null;
}) {
  const { t } = useLocale();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [view, setView] = useState<View>("closed");
  const [formKey, setFormKey] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const { create } = useAlertMutations();
  const existing = useAlertRules().rules.filter((rule) => rule.ticker === ticker);
  const describe = useDescribeRule();
  const push = usePush();
  const errorText = useAlertErrorText();
  const router = useRouter();

  const show = () => {
    setFormKey((key) => key + 1);
    setView("form");
    dialogRef.current?.showModal();
  };
  const close = () => dialogRef.current?.close();

  const save = async (input: AlertRuleInput) => {
    if (existing.some((rule) => sameAlert(rule, input))) {
      // Said inside the dialog: a toast would sit behind it.
      setNotice(t("alerts.duplicate", { ticker }));
      return;
    }
    try {
      await create(input);
    } catch (error) {
      setNotice(errorText(error));
      return;
    }
    setNotice(null);
    if (push.state !== "on") {
      setView({ saved: describe(input) });
      return;
    }
    toast.success(t("alerts.savedAs", { ticker, rule: describe(input) }), {
      action: { label: t("alerts.manageAll"), onClick: () => router.push("/alarmlar") },
    });
    close();
  };

  return (
    <>
      <Button
        variant="outline"
        size="sm"
        onClick={show}
        aria-haspopup="dialog"
        aria-label={existing.length > 0 ? t("alerts.quickActionCount", { count: existing.length }) : undefined}
      >
        <BellPlus aria-hidden="true" /> {t("alerts.quickAction")}
        {existing.length > 0 ? <span className="font-mono text-muted-foreground">{existing.length}</span> : null}
      </Button>
      <dialog
        ref={dialogRef}
        aria-labelledby={titleId}
        onClose={() => {
          setView("closed");
          setNotice(null);
        }}
        {...({ closedby: "any" } as Record<string, string>)}
        className="card-surface m-auto w-[calc(100%-1.5rem)] max-w-lg p-0 text-left text-foreground backdrop:bg-black/45"
      >
        <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-3">
          <h2 id={titleId} className="text-base font-semibold">
            {t("alerts.quickTitle", { ticker })}
          </h2>
          <Button variant="close" onClick={close} aria-label={t("common.close")}>
            <X aria-hidden="true" />
          </Button>
        </div>
        {typeof view === "object" ? (
          <div className="space-y-4 px-5 py-4">
            <p role="status" className="flex items-start gap-2 text-ui text-foreground">
              <Check className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {t("alerts.savedAs", { ticker, rule: view.saved })}
            </p>
            <PushPermissionCard push={push} waiting={1} />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Link href="/alarmlar" onClick={close} className={buttonVariants({ variant: "link", className: "text-xs" })}>
                {t("alerts.manageAll")}
              </Link>
              <Button variant="outline" onClick={close}>
                {t("common.close")}
              </Button>
            </div>
          </div>
        ) : view === "form" ? (
          <div className="space-y-4 px-5 py-4">
            {existing.length > 0 ? (
              <div className="space-y-1 text-xs text-muted-foreground">
                <p className="font-medium text-foreground">{t("alerts.existing", { ticker })}</p>
                <ul className="space-y-0.5">
                  {existing.map((rule) => (
                    <li key={rule.id}>
                      {describe(rule)} · {t(`alerts.state.${rule.state}`)}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            <AlertRuleForm
              key={formKey}
              initial={emptyAlertForm(ticker)}
              lockTicker
              currentPrice={currentPrice}
              currentChange={currentChange}
              submitLabel={t("alerts.create")}
              onSubmit={save}
              onCancel={close}
            />
            {notice ? (
              <p role="alert" className="text-xs text-destructive">
                {notice}
              </p>
            ) : null}
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-t border-border pt-3">
              <p className="text-2xs text-muted-foreground">{t("alerts.delayNote")}</p>
              <Link href="/alarmlar" onClick={close} className={buttonVariants({ variant: "link", className: "text-xs" })}>
                {t("alerts.manageAll")}
              </Link>
            </div>
          </div>
        ) : null}
      </dialog>
    </>
  );
}
