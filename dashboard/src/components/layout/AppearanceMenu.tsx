"use client";

import { Popover } from "@base-ui/react/popover";
import { useTheme } from "next-themes";
import { SunMoon } from "lucide-react";
import { MotionPopoverPopup } from "@/components/ui/motion-surface";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { TrendColorsPicker } from "@/components/ui/trend-colors-picker";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";

/** Theme and rise/fall colours behind one header button, so the bar gains no extra control. */
export function AppearanceMenu({ className }: { className?: string }) {
  const { resolvedTheme, setTheme } = useTheme();
  const { t } = useLocale();

  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={t("appearance.title")}
        title={t("appearance.title")}
        className={cn(
          "relative inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-muted-foreground motion-press-subtle",
          "pointer-coarse:h-10 pointer-coarse:w-10 pointer-coarse:after:absolute pointer-coarse:after:-inset-0.5 pointer-coarse:after:content-['']",
          "hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
          "data-[popup-open]:bg-muted data-[popup-open]:text-foreground",
          className,
        )}
      >
        <SunMoon aria-hidden="true" className="h-4 w-4" strokeWidth={1.75} />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner align="end" sideOffset={6} collisionPadding={12} className="z-50">
          <MotionPopoverPopup
            aria-label={t("appearance.title")}
            className="w-72 max-w-[calc(100vw-2rem)] space-y-3 rounded-lg border border-border bg-popover p-3 text-popover-foreground shadow-[var(--shadow-popover)] outline-none"
          >
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs text-muted-foreground">{t("shell.theme")}</span>
              <SegmentedControl
                label={t("shell.theme")}
                value={resolvedTheme === "light" ? "light" : "dark"}
                onChange={setTheme}
                options={[
                  { value: "light", label: t("theme.light") },
                  { value: "dark", label: t("theme.dark") },
                ]}
              />
            </div>
            <div className="border-t border-border pt-3">
              <TrendColorsPicker />
            </div>
          </MotionPopoverPopup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
