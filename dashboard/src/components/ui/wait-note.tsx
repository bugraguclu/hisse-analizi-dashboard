"use client";

import { useWaitStage } from "@/hooks/use-wait";
import { useLocale } from "@/lib/locale-context";

/**
 * Over a loading placeholder: after a few seconds it says what is being waited for, so a slow
 * source does not look like a broken page. Lies on top, so nothing moves. The parent is `relative`.
 */
export function WaitNote() {
  const { t } = useLocale();
  const stage = useWaitStage();
  return (
    <span role="status" className="pointer-events-none absolute inset-0 grid place-items-center px-3">
      {stage === "short" ? null : (
        <span className="motion-data-in rounded-md bg-card px-2.5 py-1 text-center text-xs text-muted-foreground">
          {t(stage === "slow" ? "common.waitSlow" : "common.waitLong")}
        </span>
      )}
    </span>
  );
}
