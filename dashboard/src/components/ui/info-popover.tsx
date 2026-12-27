"use client";

import { useRef, type ReactNode } from "react";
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
  // Focus the text, not a chart inside it: a focused chart opens its own tooltip, which then takes the first Escape.
  const contentRef = useRef<HTMLDivElement>(null);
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
          <MotionPopoverPopup
            aria-label={label}
            initialFocus={contentRef}
            className="popover-surface max-h-(--available-height) max-w-[min(22rem,calc(100vw-2rem))] overflow-y-auto overscroll-contain p-3 text-xs leading-relaxed"
          >
            <div ref={contentRef} tabIndex={-1} className="outline-none">
              {children}
            </div>
          </MotionPopoverPopup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
