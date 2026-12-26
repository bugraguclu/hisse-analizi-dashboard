"use client";

import { Popover } from "@base-ui/react/popover";
import { useTheme } from "next-themes";
import { SunMoon } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { MotionPopoverPopup } from "@/components/ui/motion-surface";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { TrendColorsPicker } from "@/components/ui/trend-colors-picker";
import { useLocale } from "@/lib/locale-context";

/** Theme and rise/fall colours behind one header button, so the bar gains no extra control. */
export function AppearanceMenu({ className }: { className?: string }) {
  const { theme, setTheme } = useTheme();
  const { t } = useLocale();

  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={t("appearance.title")}
        title={t("appearance.title")}
        className={buttonVariants({ variant: "ghost", size: "icon", className })}
      >
        <SunMoon aria-hidden="true" strokeWidth={1.75} />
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
                value={theme === "light" || theme === "system" ? theme : "dark"}
                onChange={setTheme}
                options={[
                  { value: "light", label: t("theme.light") },
                  { value: "dark", label: t("theme.dark") },
                  { value: "system", label: t("theme.system") },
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
