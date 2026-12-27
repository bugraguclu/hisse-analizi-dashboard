"use client";

import { Share2 } from "lucide-react";
import { toast } from "@/lib/toast";
import { Button } from "@/components/ui/button";
import { shareLink } from "@/lib/share-link";
import { useStockI18n } from "./i18n";

/** "Paylaş" on the stock page: the system share sheet on touch devices, a copied link elsewhere. */
export function ShareButton({ ticker }: { ticker: string }) {
  const { t } = useStockI18n();

  const share = async () => {
    const touch = window.matchMedia("(pointer: coarse)").matches;
    const outcome = await shareLink(
      // The page's own address, without query or hash.
      { title: document.title, url: window.location.origin + window.location.pathname },
      {
        share: touch && typeof navigator.share === "function" ? (link) => navigator.share(link) : undefined,
        // Missing on plain-http origins.
        copy: navigator.clipboard ? (text) => navigator.clipboard.writeText(text) : undefined,
      },
    );
    if (outcome === "copied") toast.success(t("share.copied"));
    else if (outcome === "failed") toast.error(t("share.failed"));
  };

  return (
    <Button
      variant="outline"
      size="sm"
      onClick={() => void share()}
      aria-label={t("share.label", { ticker })}
      title={t("share.label", { ticker })}
    >
      <Share2 aria-hidden="true" />
      {t("share.action")}
    </Button>
  );
}
