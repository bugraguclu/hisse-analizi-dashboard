"use client";

import { useEffect } from "react";
import { NOTICE } from "@/lib/timing";
import { toast } from "@/lib/toast";
import { useLocale } from "@/lib/locale-context";
import { UNSAVED_EVENT } from "@/lib/local-store/unsaved";

/** Says once per visit that favourites, drawings and the like will not survive this tab. */
export function UnsavedNotice() {
  const { t } = useLocale();
  useEffect(() => {
    const notify = () => {
      window.removeEventListener(UNSAVED_EVENT, notify);
      toast.warning(t("watchlist.unsaved"), { duration: NOTICE.action });
    };
    window.addEventListener(UNSAVED_EVENT, notify);
    return () => window.removeEventListener(UNSAVED_EVENT, notify);
  }, [t]);
  return null;
}
