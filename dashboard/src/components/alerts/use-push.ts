"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NOTICE } from "@/lib/timing";
import { toast } from "@/lib/toast";
import { ensureDeviceKey, useDeviceKey } from "@/hooks/use-device-key";
import { useLocale } from "@/lib/locale-context";
import {
  currentSubscription,
  disablePush,
  enablePush,
  notificationPermission,
  pushSupport,
  sendTestPush,
  testPushOutcome,
  type PushSupport,
} from "@/lib/pwa/push";
import { usePushConfig } from "./use-alerts";

export const PUSH_STATUS_KEY = ["push", "status"] as const;

interface PushStatus {
  support: PushSupport;
  permission: NotificationPermission | "unsupported";
  subscribed: boolean;
}

async function readStatus(): Promise<PushStatus> {
  const support = pushSupport();
  const subscription = support.supported ? await currentSubscription().catch(() => null) : null;
  return { support, permission: notificationPermission(), subscribed: subscription !== null };
}

export type PushState = "loading" | "on" | "off" | "blocked" | "unsupported" | "ios-needs-install" | "development" | "server-off";

function stateOf(status: PushStatus | undefined, serverEnabled: boolean): PushState {
  if (!status) return "loading";
  if (!status.support.supported) {
    const { reason } = status.support;
    return reason === "development" || reason === "ios-needs-install" ? reason : "unsupported";
  }
  if (!serverEnabled) return "server-off";
  if (status.permission === "denied") return "blocked";
  return status.permission === "granted" && status.subscribed ? "on" : "off";
}

/** Whether alerts can reach this browser, shared by the Alarmlar page and the stock page dialog. */
export function usePush() {
  const { t, locale } = useLocale();
  const deviceKey = useDeviceKey();
  const queryClient = useQueryClient();
  const config = usePushConfig();
  const [busy, setBusy] = useState(false);
  // Focus refetch: the permission may have been changed in the browser's settings meanwhile.
  const status = useQuery({ queryKey: PUSH_STATUS_KEY, queryFn: readStatus, staleTime: 0, retry: false, networkMode: "always" });
  const state = stateOf(status.data, config.data?.enabled !== false);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(t("alerts.enableFailed", { reason: error instanceof Error ? error.message : String(error) }));
    } finally {
      await queryClient.invalidateQueries({ queryKey: PUSH_STATUS_KEY });
      setBusy(false);
    }
  };

  const enable = () =>
    run(async () => {
      const key = ensureDeviceKey();
      if (!key) {
        toast.error(t("alerts.storageError"));
        return;
      }
      const permission = await enablePush(key, locale);
      if (permission === "granted") toast.success(t("alerts.enabled"));
      else if (permission === "default") toast(t("alerts.permissionDismissed"));
    });

  const disable = () =>
    run(async () => {
      if (deviceKey) await disablePush(deviceKey);
    });

  const test = async () => {
    if (!deviceKey) return;
    setBusy(true);
    try {
      const { delivery_id } = await sendTestPush(deviceKey);
      const outcome = await testPushOutcome(deviceKey, delivery_id);
      if (outcome === "sent") toast.success(t("alerts.testSent"), { description: t("alerts.testHint"), duration: NOTICE.action });
      else if (outcome === "failed") toast.error(t("alerts.testFailed"), { duration: NOTICE.action });
      else toast(t("alerts.testWaiting"));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
      void queryClient.invalidateQueries({ queryKey: ["me", "deliveries"] });
      // A refused subscription is dropped by the server: show it as off.
      void queryClient.invalidateQueries({ queryKey: PUSH_STATUS_KEY });
    }
  };

  return { state, ios: status.data?.support.ios === true, busy, enable, disable, test };
}
