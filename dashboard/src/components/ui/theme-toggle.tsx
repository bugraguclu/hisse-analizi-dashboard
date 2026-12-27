"use client";

import { useTheme } from "next-themes";
import { Moon, Sun } from "lucide-react";
import { useLocale } from "@/lib/locale-context";
import { Button } from "@/components/ui/button";

/**
 * Light/dark switch. The icon comes purely from the `.dark` class that
 * next-themes sets before first paint, so there is no hydration flash and no
 * "mounted" gate. The accessible name describes the action for both themes.
 */
export function ThemeToggle({ className }: { className?: string }) {
  const { resolvedTheme, setTheme } = useTheme();
  const { t } = useLocale();

  return (
    <Button
      variant="ghost"
      size="icon"
      onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
      className={className}
    >
      <span className="sr-only dark:hidden">{t("theme.toDark")}</span>
      <span className="sr-only hidden dark:inline">{t("theme.toLight")}</span>
      <Moon aria-hidden="true" className="dark:hidden" strokeWidth={1.75} />
      <Sun aria-hidden="true" className="hidden dark:block" strokeWidth={1.75} />
    </Button>
  );
}
