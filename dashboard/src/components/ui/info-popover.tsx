"use client";

import type { ReactNode } from "react";
import { Popover } from "@base-ui/react/popover";
import { Info } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { MotionPopoverPopup } from "@/components/ui/motion-surface";
import { cn } from "@/lib/utils";

/** An explanation behind an (i) button, or behind `trigger` (keyboard and screen-reader accessible). */
export function InfoPopover({
  label,
  children,
  trigger,
  triggerClassName,
}: {
  label: string;
  children: ReactNode;
  trigger?: ReactNode;
  triggerClassName?: string;
}) {
  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={trigger ? undefined : label}
        className={buttonVariants({
          variant: "ghost",
          size: trigger ? "inline" : "icon-xs",
          touch: "area",
          // The (i) must not make its line of text taller.
          className: cn(trigger ? "gap-1.5 rounded-md" : "-my-1", triggerClassName),
        })}
      >
        {trigger ?? <Info aria-hidden />}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} collisionPadding={12} className="z-50">
          <MotionPopoverPopup className="popover-surface max-w-[min(22rem,calc(100vw-2rem))] p-3 text-xs leading-relaxed">{children}</MotionPopoverPopup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
