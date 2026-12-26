"use client";

import { Button } from "@/components/ui/button";
import { useLocale } from "@/lib/locale-context";
import { LOCALES, localeLabels, localeNames } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** TR / EN / FR switch; the choice persists in a cookie (see LocaleProvider). */
export function LocaleToggle({ className }: { className?: string }) {
  const { locale, setLocale, t } = useLocale();

  return (
    <div
      role="group"
      aria-label={t("shell.language")}
      className={cn("inline-flex h-8 shrink-0 items-center pointer-coarse:h-11 pointer-coarse:gap-1", className)}
    >
      {LOCALES.map((l) => (
        <Button
          key={l}
          variant="ghost"
          size="sm"
          lang={l}
          onClick={() => setLocale(l)}
          aria-pressed={locale === l}
          aria-label={localeNames[l]}
          title={localeNames[l]}
          className="min-w-7 px-1.5 font-mono text-2xs"
        >
          {localeLabels[l]}
        </Button>
      ))}
    </div>
  );
}
