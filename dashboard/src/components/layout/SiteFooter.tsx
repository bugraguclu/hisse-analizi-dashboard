"use client";

import { IS_DEMO, isFeatureEnabled } from "@/lib/demo";
import Link from "next/link";
import { useLocale } from "@/lib/locale-context";
import { Button, buttonVariants } from "@/components/ui/button";
import { DataStatus } from "./DataStatus";
import { LegalNoticeLink } from "./LegalNotice";
import { useShell } from "./shell-context";
import { Wordmark } from "./SiteHeader";

const FOOTER_LINK_CLASS = buttonVariants({ variant: "text", className: "py-1 no-underline" });

/** Legal notice link, discovery links, data sources and ingestion health — shown under every page. */
export function SiteFooter() {
  const { t } = useLocale();
  const { openWorkspaceManager } = useShell();
  return (
    <footer className="print:hidden border-t border-border px-4 md:px-6">
      <div className="mx-auto flex max-w-7xl flex-col gap-4 py-6 text-2xs leading-relaxed text-muted-foreground md:flex-row md:items-end md:justify-between">
        <div className="space-y-2">
          <Wordmark className="text-base" />
          <nav aria-label={t("footer.explore")} className="flex flex-wrap items-center gap-x-4 gap-y-1 pointer-coarse:gap-y-1.5">
            <Link href="/atlas" className={FOOTER_LINK_CLASS}>
              {t("nav.atlas")}
            </Link>
            <Link href="/endeks" className={FOOTER_LINK_CLASS}>
              {t("nav.indices")}
            </Link>
            <Link href="/sektor" className={FOOTER_LINK_CLASS}>
              {t("nav.sectors")}
            </Link>
            <Link href="/tarama" className={FOOTER_LINK_CLASS}>
              {t("nav.screening")}
            </Link>
            <Link href="/rehber" className={FOOTER_LINK_CLASS}>
              {t("nav.guide")}
            </Link>
            {isFeatureEnabled("pushNotifications") ? (
              <Link href="/alarmlar" className={FOOTER_LINK_CLASS}>
                {t("nav.alerts")}
              </Link>
            ) : null}
          </nav>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 pointer-coarse:gap-y-1.5">
            <LegalNoticeLink />
            {IS_DEMO ? null : (
              <>
                <span aria-hidden="true">·</span>
                <Link href="/gizlilik" className={buttonVariants({ variant: "text", className: "py-1" })}>
                  {t("footer.privacy")}
                </Link>
              </>
            )}
            <span aria-hidden="true">·</span>
            <Button variant="text" aria-haspopup="dialog" onClick={() => openWorkspaceManager("backup")} className="py-1">
              {t("workspace.openManager")}
            </Button>
          </p>
        </div>
        <div className="space-y-1 md:text-right">
          <DataStatus variant="inline" className="md:justify-end" />
          <p>{t("footer.sources")}</p>
        </div>
      </div>
    </footer>
  );
}
