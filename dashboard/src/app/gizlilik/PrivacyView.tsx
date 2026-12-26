"use client";

import Link from "next/link";
import { PageHeader } from "@/components/layout/PageHeader";
import { useShell } from "@/components/layout/shell-context";
import { Breadcrumbs } from "@/components/shared/Breadcrumbs";
import { Button, buttonVariants } from "@/components/ui/button";
import { formatMarketDate } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import { PRIVACY, PRIVACY_UPDATED } from "./content";

export function PrivacyView() {
  const { locale, t } = useLocale();
  const { openWorkspaceManager } = useShell();
  const content = PRIVACY[locale];

  return (
    <article className="mx-auto max-w-3xl space-y-8 pb-8">
      <div className="space-y-4">
        <Breadcrumbs
          items={[
            { label: t("nav.dashboard"), href: "/" },
            { label: content.title, href: "/gizlilik" },
          ]}
        />
        <PageHeader
          eyebrow={
            <>
              {content.updated}: <time dateTime={PRIVACY_UPDATED}>{formatMarketDate(PRIVACY_UPDATED, "date")}</time>
            </>
          }
          title={content.title}
          description={content.description}
          className="[&_h1]:font-display [&_h1]:font-normal"
        />
      </div>

      {content.sections.map((section) => (
        <section key={section.id} aria-labelledby={`privacy-${section.id}`} className="space-y-3">
          <h2 id={`privacy-${section.id}`} className="text-lg font-semibold text-foreground">
            {section.title}
          </h2>
          {section.lead ? <p className="text-sm leading-relaxed text-foreground/85">{section.lead}</p> : null}
          <ul className="space-y-2.5">
            {section.items.map((item) => (
              <li key={item} className="flex gap-3 text-sm leading-relaxed text-foreground/85">
                <span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
                <span className="min-w-0">{item}</span>
              </li>
            ))}
          </ul>
          {section.id === "delete" ? (
            <div className="flex flex-wrap gap-2 pt-1">
              <Link href="/alarmlar" className={buttonVariants({ variant: "outline", size: "sm" })}>
                {t("nav.alerts")}
              </Link>
              <Button variant="outline" size="sm" aria-haspopup="dialog" onClick={() => openWorkspaceManager("backup")}>
                {t("workspace.openManager")}
              </Button>
            </div>
          ) : null}
        </section>
      ))}
    </article>
  );
}
