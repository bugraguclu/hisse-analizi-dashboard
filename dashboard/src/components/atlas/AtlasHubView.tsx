"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Search, X } from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { HubLinks } from "@/components/discovery/hub-ui";
import { Breadcrumbs } from "@/components/shared/Breadcrumbs";
import {
  ATLAS_CATEGORIES,
  ATLAS_CATEGORY_LABELS,
  ATLAS_CONCEPTS,
  ATLAS_FAQS,
  atlasHref,
  searchAtlasConcepts,
  type AtlasCategory,
} from "@/lib/atlas";
import type { Locale } from "@/lib/i18n";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";
import { AtlasAskFallback } from "./AtlasAsk";

const COPY: Record<
  Locale,
  {
    title: string;
    lead: string;
    all: string;
    searchPlaceholder: string;
    searchLabel: string;
    clearSearch: string;
    noMatches: string;
    resultCount: (n: number) => string;
    faqHeading: string;
    exploreIndices: string;
    exploreSectors: string;
  }
> = {
  tr: {
    title: "Yatırım Kavram Atlası",
    lead: "Sitede gördüğünüz oranların ve göstergelerin ne anlattığı, nasıl hesaplandığı ve nerede yanıltabileceği.",
    all: "Tümü",
    searchPlaceholder: "Kavram ara",
    searchLabel: "Kavram atlasında ara",
    clearSearch: "Aramayı temizle",
    noMatches: "Aramanızla eşleşen kavram bulunamadı.",
    resultCount: (n) => `${n} kavram`,
    faqHeading: "Sık sorulan sorular",
    exploreIndices: "BIST Endeksleri",
    exploreSectors: "KAP Sektörleri",
  },
  en: {
    title: "Investment Concept Atlas",
    lead: "What the ratios and indicators on this site mean, how they are calculated and where they can mislead.",
    all: "All",
    searchPlaceholder: "Search concepts",
    searchLabel: "Search concept atlas",
    clearSearch: "Clear search",
    noMatches: "No concepts match your search.",
    resultCount: (n) => (n === 1 ? "1 concept" : `${n} concepts`),
    faqHeading: "Frequently asked questions",
    exploreIndices: "BIST Indices",
    exploreSectors: "KAP Sectors",
  },
  fr: {
    title: "Atlas des concepts d'investissement",
    lead: "Ce que signifient les ratios et indicateurs du site, comment ils sont calculés et quand ils peuvent tromper.",
    all: "Tous",
    searchPlaceholder: "Rechercher un concept",
    searchLabel: "Rechercher dans l'atlas",
    clearSearch: "Effacer la recherche",
    noMatches: "Aucun concept ne correspond à votre recherche.",
    resultCount: (n) => (n === 1 ? "1 concept" : `${n} concepts`),
    faqHeading: "Questions fréquentes",
    exploreIndices: "Indices BIST",
    exploreSectors: "Secteurs KAP",
  },
};

export function AtlasHubView() {
  const { locale, t } = useLocale();
  const copy = COPY[locale];
  const [category, setCategory] = useState<AtlasCategory | "all">("all");
  const [query, setQuery] = useState("");

  const concepts = useMemo(() => {
    const trimmed = query.trim();
    const base = trimmed ? searchAtlasConcepts(trimmed, locale, ATLAS_CONCEPTS.length) : ATLAS_CONCEPTS;
    if (category === "all") return base;
    return base.filter((item) => item.category === category);
  }, [category, locale, query]);

  // The full list reads as chapters (one per category); a search or a category filter is a flat list.
  const grouped = category === "all" && !query.trim();
  const sections = grouped
    ? ATLAS_CATEGORIES.map((cat) => ({ category: cat as AtlasCategory | null, items: concepts.filter((item) => item.category === cat) })).filter(
        (section) => section.items.length > 0,
      )
    : [{ category: null as AtlasCategory | null, items: concepts }];

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      <div className="space-y-4">
        <Breadcrumbs
          items={[
            { label: t("nav.dashboard"), href: "/" },
            { label: t("nav.atlas"), href: "/atlas" },
          ]}
        />
        <PageHeader
          title={copy.title}
          description={copy.lead}
          className="[&_h1]:font-display [&_h1]:font-normal"
          actions={
            <HubLinks
              links={[
                { href: "/endeks", label: copy.exploreIndices },
                { href: "/sektor", label: copy.exploreSectors },
              ]}
            />
          }
        />
      </div>

      {/* Category chips + quick filter */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label={copy.title}>
          <button
            type="button"
            onClick={() => setCategory("all")}
            aria-pressed={category === "all"}
            className={cn(
              "motion-press-subtle rounded-md border px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring pointer-coarse:min-h-11",
              category === "all"
                ? "border-foreground bg-foreground text-background"
                : "border-border bg-card text-muted-foreground hover:border-foreground/35 hover:text-foreground",
            )}
          >
            {copy.all} ({ATLAS_CONCEPTS.length})
          </button>
          {ATLAS_CATEGORIES.map((cat) => {
            const count = ATLAS_CONCEPTS.filter((item) => item.category === cat).length;
            const active = category === cat;
            return (
              <button
                key={cat}
                type="button"
                onClick={() => setCategory(cat)}
                aria-pressed={active}
                className={cn(
                  "motion-press-subtle rounded-md border px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring pointer-coarse:min-h-11",
                  active
                    ? "border-foreground bg-foreground text-background"
                    : "border-border bg-card text-muted-foreground hover:border-foreground/35 hover:text-foreground",
                )}
              >
                {ATLAS_CATEGORY_LABELS[cat][locale]} ({count})
              </button>
            );
          })}
        </div>

        <div className="relative w-full shrink-0 sm:w-64">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={copy.searchPlaceholder}
            aria-label={copy.searchLabel}
            className="h-9 w-full rounded-md border border-input bg-card pl-8 pr-8 text-base text-foreground outline-none transition-colors placeholder:text-muted-foreground focus:border-ring sm:text-[13px] pointer-coarse:h-11 pointer-coarse:pr-11"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              aria-label={copy.clearSearch}
              className="motion-press-subtle absolute right-1.5 top-1/2 inline-flex h-6 w-6 -translate-y-1/2 items-center justify-center rounded-sm text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring pointer-coarse:right-0 pointer-coarse:h-11 pointer-coarse:w-11"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <p className="sr-only" role="status">
        {query.trim() || category !== "all" ? copy.resultCount(concepts.length) : ""}
      </p>
      {concepts.length === 0 ? (
        <div className="card-surface flex flex-col items-center p-8 text-center text-sm text-muted-foreground">
          <p>{copy.noMatches}</p>
          <AtlasAskFallback query={query} />
        </div>
      ) : (
        <div className="space-y-6">
          {sections.map((section) => {
            const heading = section.category ? ATLAS_CATEGORY_LABELS[section.category][locale] : copy.title;
            return (
              <section key={section.category ?? "results"} className="space-y-2" aria-label={heading}>
                <h2 className={section.category ? "text-sm font-semibold text-foreground" : "sr-only"}>{heading}</h2>
                <ul className="card-surface divide-y divide-border/60 overflow-hidden">
                  {section.items.map((concept) => (
                    <li key={concept.slug}>
                      <Link
                        href={atlasHref(concept.slug)}
                        className="group grid gap-x-6 gap-y-1 px-4 py-3.5 transition-colors hover:bg-muted/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:grid-cols-[16rem_minmax(0,1fr)]"
                      >
                        <h3 className="text-sm font-medium leading-snug text-foreground group-hover:text-primary">{concept.title[locale]}</h3>
                        <p className="text-[13px] leading-relaxed text-muted-foreground">{concept.cardDesc[locale]}</p>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}

      {/* Native <details> FAQ accordion (no headings inside <summary> per a11y guidance) */}
      <section className="atlas-accordion space-y-3 pt-2" aria-labelledby="atlas-faq-heading">
        <h2 id="atlas-faq-heading" className="text-lg font-semibold text-foreground">
          {copy.faqHeading}
        </h2>
        <div className="divide-y divide-border card-surface">
          {ATLAS_FAQS.map((faq, idx) => (
            <details key={idx} className="group">
              <summary className="flex items-center gap-2.5 px-5 py-4 text-sm font-medium text-foreground transition-colors hover:bg-surface/70 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring">
                <span>{faq.question[locale]}</span>
              </summary>
              <div className="px-5 pb-4 pl-9 text-[13px] leading-relaxed text-muted-foreground">
                {faq.answer[locale]}
              </div>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}
