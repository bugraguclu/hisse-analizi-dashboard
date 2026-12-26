"use client";

import { Bell, BellOff, Send, Smartphone } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { TranslationKey } from "@/lib/i18n";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";
import { usePush, type PushState } from "./use-push";

const MESSAGE: Readonly<Record<PushState, TranslationKey>> = {
  loading: "common.loading",
  on: "alerts.permissionGranted",
  off: "alerts.permissionDefault",
  blocked: "alerts.permissionDenied",
  unsupported: "alerts.permissionUnsupported",
  "ios-needs-install": "alerts.iosNeedsInstall",
  development: "alerts.permissionDevelopment",
  "server-off": "alerts.serverDisabled",
};

/**
 * Whether notifications reach this browser, and the one action that changes it. `waiting` is the
 * number of set alerts: with some set and notifications off, the card says what that means.
 */
export function PushPermissionCard({ push, waiting = 0 }: { push: ReturnType<typeof usePush>; waiting?: number }) {
  const { t } = useLocale();
  const { state, busy } = push;
  const on = state === "on";
  const unreachable = !on && state !== "loading";
  const Icon = on ? Bell : BellOff;
  return (
    <section aria-label={t("alerts.permissionTitle")} className={cn("card-surface p-4", unreachable && waiting > 0 && "border-warn/60")}>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <div className="flex min-w-0 flex-1 basis-64 gap-3">
          <Icon className={cn("mt-0.5 size-4 shrink-0", unreachable && waiting > 0 ? "text-warn" : "text-muted-foreground")} aria-hidden="true" />
          <div role="status" className="min-w-0 space-y-1 text-ui leading-relaxed">
            <p className="text-foreground">{t(MESSAGE[state])}</p>
            {unreachable ? <p className="text-xs text-muted-foreground">{t("alerts.bellFallback")}</p> : null}
          </div>
        </div>
        {state === "off" ? (
          <Button onClick={() => void push.enable()} disabled={busy} aria-busy={busy}>
            <Bell aria-hidden="true" /> {t(busy ? "alerts.enabling" : "alerts.enable")}
          </Button>
        ) : on ? (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => void push.test()} disabled={busy} aria-busy={busy}>
              <Send aria-hidden="true" /> {t("alerts.sendTest")}
            </Button>
            <Button variant="ghost" onClick={() => void push.disable()} disabled={busy}>
              {t("alerts.disable")}
            </Button>
          </div>
        ) : null}
      </div>
      {state === "ios-needs-install" ? (
        <div className="mt-3 flex gap-3 border-t border-border pt-3 text-ui leading-relaxed text-muted-foreground">
          <Smartphone className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p>{t("alerts.iosBody")}</p>
        </div>
      ) : null}
    </section>
  );
}
