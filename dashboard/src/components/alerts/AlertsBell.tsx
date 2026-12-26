"use client";

import Link from "next/link";
import { Bell } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { unseenCount } from "@/lib/alerts/inbox";
import { useLocale } from "@/lib/locale-context";
import { useAlertDeliveries, useAlertsSeen } from "./use-alerts";

/** The bell of the top bar, with the number of fired alerts the user has not opened yet. */
export function AlertsBell({ className }: { className?: string }) {
  const { t } = useLocale();
  const { data } = useAlertDeliveries();
  const { seenAt } = useAlertsSeen();
  const count = unseenCount(data ?? [], seenAt);
  const label = count > 0 ? t("alerts.bellNew", { count }) : t("nav.alerts");
  return (
    <Link href="/alarmlar" aria-label={label} title={label} className={buttonVariants({ variant: "ghost", size: "icon", className: `relative ${className ?? ""}` })}>
      <Bell aria-hidden="true" strokeWidth={1.75} />
      {count > 0 ? (
        <span
          aria-hidden="true"
          className="absolute right-0 top-0 grid h-4 min-w-4 place-items-center rounded-full bg-foreground px-1 font-mono text-2xs font-semibold leading-none text-background pointer-coarse:right-1.5 pointer-coarse:top-1.5"
        >
          {count > 9 ? "9+" : count}
        </span>
      ) : null}
    </Link>
  );
}
