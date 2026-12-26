"use client";

import { IS_DEMO, isFeatureEnabled } from "@/lib/demo";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Archive, Bell, Menu, Search, Sparkles } from "lucide-react";
import { useAssistantStatus } from "@/components/assistant/client";
import { TickerSearch, type TickerSearchHandle } from "@/components/shared/TickerSearch";
import { SearchOverlay } from "@/components/shared/search/SearchOverlay";
import { useSearchHotkey } from "@/components/shared/search/use-search-hotkey";
import { Button, buttonVariants } from "@/components/ui/button";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { LocaleToggle } from "@/components/ui/locale-toggle";
import { useLocale } from "@/lib/locale-context";
import { getAtlasConcept } from "@/lib/atlas";
import { resolveIndexSlug, resolveSectorSlug } from "@/lib/discovery";
import { sectorLabel } from "@/lib/sectors";
import type { TranslationKey } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { DEFAULT_TICKER, NAV_ITEMS, SECTION_LABELS, tickerFromPath } from "./nav";
import { useShell } from "./shell-context";
import { useScrollLinkedBar } from "./use-scroll-linked-bar";

const APP_NAME = "Hisse Analizi";

function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

/**
 * Every page gets its tab title from the server (page metadata). A language switch needs no
 * request, so ask for the page again to get the title in the new language. The static demo
 * has no server and its pages are titled in Turkish: there the title is written here.
 */
function useDocumentTitle(pathname: string) {
  const { t, locale } = useLocale();
  const router = useRouter();
  const titledLocale = useRef(locale);
  const segments = pathname.split("/").filter(Boolean);
  const knownSection = segments.length === 0 || segments[0] in SECTION_LABELS;
  const labels = knownSection
    ? segments.map((segment, index) => {
        if (index === 0) {
          const labelKey: TranslationKey | undefined = SECTION_LABELS[segment];
          return labelKey ? t(labelKey) : safeDecode(segment).toUpperCase();
        }
        const decoded = safeDecode(segment);
        if (segments[0] === "atlas") {
          const concept = getAtlasConcept(decoded);
          return concept ? concept.title[locale] : t("notFound.title");
        }
        if (segments[0] === "endeks") {
          const resolved = resolveIndexSlug(decoded);
          return resolved ? resolved.entry.name[locale] : t("notFound.title");
        }
        if (segments[0] === "sektor") {
          const resolved = resolveSectorSlug(decoded);
          return resolved ? sectorLabel(resolved.key, locale) : t("notFound.title");
        }
        return decoded.toUpperCase();
      })
    : [t("notFound.title")];
  const current = labels.at(-1);
  const section = labels.length > 1 ? labels[0] : null;
  const parts = current ? [current, section, APP_NAME] : [t("dashboard.marketOverview"), APP_NAME];
  const title = parts.filter((part, i, all): part is string => !!part && all.indexOf(part) === i).join(" · ");
  useEffect(() => {
    if (IS_DEMO) document.title = title;
  }, [title]);
  useEffect(() => {
    if (IS_DEMO || titledLocale.current === locale) return;
    titledLocale.current = locale;
    // After the provider's own effect, which may still be writing the cookie the server reads.
    // A failed refresh would replace the page with an error, so ask first whether the server answers;
    // without it the title stays as it is until the next page. HEAD: a saved page cannot answer it.
    queueMicrotask(() => {
      fetch(window.location.href, { method: "HEAD", cache: "no-store" }).then(
        (response) => {
          if (response.ok) router.refresh();
        },
        () => {},
      );
    });
  }, [locale, router]);
}

/** Serif wordmark — the brand is typographic, no logo tile. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn("font-display text-lg font-semibold leading-none tracking-[-0.015em] text-foreground", className)}>
      Hisse Analizi
    </span>
  );
}

function DesktopNav() {
  const pathname = usePathname();
  const { t } = useLocale();
  const ticker = tickerFromPath(pathname) ?? DEFAULT_TICKER;
  return (
    <nav aria-label={t("shell.mainNav")} className="hidden h-full xl:block">
      {/* Two-breakpoint bar (belif 94659b7): desktop nav starts at xl (1280px) so 1024px never overflows. */}
      <ul className="flex h-full items-stretch gap-4 2xl:gap-6">
        {NAV_ITEMS.map((item) => {
          const active = item.isActive(pathname);
          return (
            <li key={item.key} className="flex">
              <Link
                href={item.href(ticker)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex items-center whitespace-nowrap text-ui font-medium transition-colors",
                  "focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring",
                  active ? "text-foreground" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {t(item.shortLabelKey)}
                {active && <span aria-hidden="true" className="absolute inset-x-0 -bottom-px h-0.5 bg-foreground" />}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** Icon buttons of the bar: a little larger on narrow screens. */
const BAR_ICON = "max-md:size-9";

/**
 * Top navigation: wordmark, section links (xl+), stock search, language and theme.
 * Below xl the links move into the MobileNav drawer.
 */
export function SiteHeader() {
  const pathname = usePathname();
  const { t } = useLocale();
  const { openMobileNav, mobileNavOpen, mobileNavTriggerRef, openWorkspaceManager, openAssistant, assistantOpen } = useShell();
  // Hidden until the server says the assistant is configured (no key → no button).
  const assistantEnabled = useAssistantStatus().data?.enabled === true;
  useDocumentTitle(pathname);
  // Small-screen search sheet, scoped to the page it was opened on (closes on navigation).
  const [searchOpenOn, setSearchOpenOn] = useState<string | null>(null);
  const mobileSearchOpen = searchOpenOn === pathname;
  const searchOverlayId = useId();
  const searchButtonRef = useRef<HTMLButtonElement>(null);
  const searchOpenerRef = useRef<HTMLElement | null>(null);
  const desktopSearchRef = useRef<TickerSearchHandle>(null);
  const mobileSearchRef = useRef<TickerSearchHandle>(null);
  const barRef = useRef<HTMLElement>(null);
  useScrollLinkedBar(barRef);

  const openSearch = useCallback(() => {
    searchOpenerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSearchOpenOn(pathname);
  }, [pathname]);

  // Non-modal, so nothing restores focus for us: when it was inside the sheet, send it
  // back to where the search was opened from, or to the magnifier.
  const closeSearch = useCallback(() => {
    const inside = document.getElementById(searchOverlayId)?.contains(document.activeElement) ?? false;
    setSearchOpenOn(null);
    if (!inside) return;
    const opener = searchOpenerRef.current;
    const target = opener && opener.isConnected && opener !== document.body ? opener : searchButtonRef.current;
    target?.focus();
  }, [searchOverlayId]);

  // ⌘K / Ctrl+K, and "/" where the page has no search of its own.
  useSearchHotkey(() => {
    if (desktopSearchRef.current?.activate() || mobileSearchRef.current?.activate()) return;
    openSearch();
  });

  return (
    // Scroll-linked, as on the belif site: the slot keeps the bar's place in the page
    // (h-14 row + 1px rule), the track is how far the sticky bar may travel. The rules,
    // and when the bar is pinned instead (entry, keyboard focus, the search sheet), are in
    // use-scroll-linked-bar.ts. data-pin is rendered so the bar shows before hydration;
    // the hook owns it from then on.
    <div className="relative h-[calc(3.5rem+1px)]">
      <div className="pointer-events-none absolute inset-x-0 top-0 z-40 h-full">
        <header
          ref={barRef}
          data-pin=""
          data-search={mobileSearchOpen ? "" : undefined}
          className={cn(
            "pointer-events-auto sticky inset-x-0 top-0 border-b border-border bg-background px-4 md:px-6",
            "motion-header",
            "data-pin:fixed data-search:fixed has-[input:focus]:fixed data-kbd:has-[:focus-visible]:fixed",
          )}
        >
          <div className="mx-auto grid h-14 max-w-7xl grid-cols-[1fr_auto_1fr] items-center gap-2 max-[359px]:flex max-[359px]:justify-between md:flex md:gap-3 xl:gap-5 2xl:gap-8">
            <div className="flex items-center justify-self-start md:contents">
              <Button
                ref={mobileNavTriggerRef}
                variant="ghost"
                size="icon"
                onClick={openMobileNav}
                aria-label={t("shell.openMenu")}
                aria-expanded={mobileNavOpen}
                aria-controls="mobile-navigation"
                className={cn(BAR_ICON, "-ml-1.5 text-foreground xl:hidden")}
              >
                <Menu className="size-[18px] md:size-4" aria-hidden="true" strokeWidth={1.75} />
              </Button>
            </div>

            <Link
              href="/"
              aria-label={t("shell.home")}
              className="shrink-0 justify-self-center rounded-sm focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
            >
              <Wordmark />
            </Link>

            <DesktopNav />

            <div className="flex shrink-0 items-center justify-self-end gap-0.5 md:ml-auto md:gap-1.5 pointer-coarse:gap-1">
              <div className="hidden w-52 md:block xl:w-60">
                <TickerSearch ref={desktopSearchRef} shortcutHint />
              </div>
              <Button
                ref={searchButtonRef}
                variant="ghost"
                size="icon"
                onClick={() => (mobileSearchOpen ? closeSearch() : openSearch())}
                aria-label={t("shell.openSearch")}
                aria-haspopup="dialog"
                aria-expanded={mobileSearchOpen}
                aria-controls={mobileSearchOpen ? searchOverlayId : undefined}
                className={cn(
                  BAR_ICON,
                  "text-foreground md:hidden",
                  mobileSearchOpen && "bg-muted",
                )}
              >
                <Search className="size-[18px]" aria-hidden="true" strokeWidth={1.75} />
              </Button>
              {assistantEnabled ? (
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => openAssistant()}
                  aria-label={t("assistant.open")}
                  aria-haspopup="dialog"
                  aria-expanded={assistantOpen}
                  title={t("assistant.open")}
                  className={cn(BAR_ICON, "text-foreground")}
                >
                  <Sparkles aria-hidden="true" strokeWidth={1.75} />
                </Button>
              ) : null}
              {isFeatureEnabled("pushNotifications") ? (
                <Link
                  href="/alarmlar"
                  aria-label={t("nav.alerts")}
                  title={t("nav.alerts")}
                  className={buttonVariants({ variant: "ghost", size: "icon", className: BAR_ICON })}
                >
                  <Bell aria-hidden="true" strokeWidth={1.75} />
                </Link>
              ) : null}
              <Button
                variant="ghost"
                size="icon"
                onClick={() => openWorkspaceManager("backup")}
                aria-label={t("workspace.openManager")}
                aria-haspopup="dialog"
                title={t("workspace.openManager")}
                className="hidden md:inline-flex"
              >
                <Archive aria-hidden="true" strokeWidth={1.75} />
              </Button>
              <LocaleToggle className="ml-1 hidden md:inline-flex" />
              <ThemeToggle className="hidden md:inline-flex" />
            </div>
          </div>

          {mobileSearchOpen && (
            <SearchOverlay id={searchOverlayId} onClose={closeSearch} triggerRef={searchButtonRef} searchRef={mobileSearchRef} />
          )}
        </header>
      </div>
    </div>
  );
}
