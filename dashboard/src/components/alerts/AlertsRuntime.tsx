"use client";

import { useEffect, useRef } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { NOTICE } from "@/lib/timing";
import { toast } from "@/lib/toast";
import { useDeviceKey } from "@/hooks/use-device-key";
import { toAnnounce } from "@/lib/alerts/inbox";
import { useLocale } from "@/lib/locale-context";
import { syncPush } from "@/lib/pwa/push";
import { PUSH_STATUS_KEY } from "./use-push";
import { useAlertDeliveries } from "./use-alerts";

/**
 * Alerts on every page: keeps the push subscription alive, refreshes the lists the moment a
 * notification arrives, and announces a fired alert on the page when no notification could be sent.
 */
export function AlertsRuntime() {
  const { t, locale } = useLocale();
  const deviceKey = useDeviceKey();
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const { data } = useAlertDeliveries();
  const known = useRef<Set<string> | null>(null);

  useEffect(() => {
    if (!deviceKey) return;
    syncPush(deviceKey, locale).then(
      () => queryClient.invalidateQueries({ queryKey: PUSH_STATUS_KEY }),
      () => undefined, // offline or the API is down: tried again on the next page load
    );
  }, [deviceKey, locale, queryClient]);

  useEffect(() => {
    const worker = navigator.serviceWorker as ServiceWorkerContainer | undefined;
    const onMessage = (event: MessageEvent) => {
      if ((event.data as { type?: string } | null)?.type !== "ALERT_FIRED") return;
      void queryClient.invalidateQueries({ queryKey: ["me", "deliveries"] });
      void queryClient.invalidateQueries({ queryKey: ["me", "alerts"] });
    };
    worker?.addEventListener("message", onMessage);
    return () => worker?.removeEventListener("message", onMessage);
  }, [queryClient]);

  useEffect(() => {
    if (!data) return;
    const before = known.current;
    known.current = new Set([...(before ?? []), ...data.filter(({ status }) => status !== "pending" && status !== "processing").map(({ id }) => id)]);
    // The first answer is what happened before this visit: the bell counts it.
    if (before === null) return;
    if (data.some(({ id }) => !before.has(id))) {
      // The list next to the new entry must not show the state and price from before it.
      void queryClient.invalidateQueries({ queryKey: ["me", "alerts"] });
      void queryClient.invalidateQueries({ queryKey: ["snapshot", "alerts"] });
    }
    if (pathname === "/alarmlar") return;
    for (const delivery of toAnnounce(data, before, Date.now())) {
      toast(delivery.title, {
        id: `alert-${delivery.id}`,
        description: delivery.body,
        duration: NOTICE.alarm,
        action: { label: t("alerts.show"), onClick: () => router.push(delivery.url) },
      });
    }
  }, [data, pathname, queryClient, router, t]);

  return null;
}
