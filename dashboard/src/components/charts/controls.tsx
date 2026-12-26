"use client";

import type { ComponentProps } from "react";
import { Check } from "lucide-react";
import { Button, FOCUS_RING_INSET } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Buttons of the chart toolbars (main toolbar, drawing rail, menus): the app's ghost and toggle
 * buttons, tighter, with the focus ring inside because the toolbars scroll sideways.
 */

export interface ToolButtonProps extends ComponentProps<"button"> {
  /** Accessible name and tooltip. */
  label: string;
  pressed?: boolean;
  /** `data-chart-action` hook (e.g. focus returns to the full-screen button). */
  action?: string;
  /** "sm": 28 px (toolbars); "md": 32 px (drawing rail, touch). */
  size?: "sm" | "md";
}

/** Square icon button; `aria-pressed` only when `pressed` is given (toggle). */
export function ToolButton({ label, pressed, action, size = "sm", className, ...rest }: ToolButtonProps) {
  return (
    <Button
      variant="ghost"
      size={size === "sm" ? "icon-sm" : "icon"}
      data-chart-action={action}
      title={label}
      aria-label={label}
      aria-pressed={pressed}
      className={cn(FOCUS_RING_INSET, className)}
      {...rest}
    />
  );
}

/** Text button with an optional leading icon/key (toolbar menus and toggles). */
export function ChipButton({ pressed, className, ...rest }: ComponentProps<"button"> & { pressed?: boolean }) {
  return <Button variant="toggle" aria-pressed={pressed} className={cn("px-2 text-2xs text-foreground", FOCUS_RING_INSET, className)} {...rest} />;
}

/** Hairline divider between toolbar groups. */
export function ToolbarDivider({ vertical = false, className }: { vertical?: boolean; className?: string }) {
  return <span aria-hidden className={cn("shrink-0 bg-border", vertical ? "mx-1.5 h-px w-5" : "mx-1 h-4 w-px", className)} />;
}

/** Popup surface shared by the chart kit's menus and popovers. */
export const POPUP_CLASS =
  "popover-surface";

/** Row of a Base UI menu (highlight follows pointer and arrows alike). */
export const MENU_ITEM_CLASS =
  "flex min-h-8 cursor-default select-none items-center gap-2.5 rounded-md px-2 py-1 text-xs text-foreground outline-none data-[disabled]:cursor-not-allowed data-[disabled]:opacity-45 data-[highlighted]:bg-muted";

export const MENU_GROUP_LABEL_CLASS = "px-2 pb-1 pt-1.5 text-2xs font-medium text-muted-foreground";

export function CheckMark({ checked }: { checked: boolean }) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-sm border",
        checked ? "border-foreground bg-foreground text-background" : "border-border",
      )}
    >
      {checked ? <Check className="h-2.5 w-2.5" strokeWidth={3} /> : null}
    </span>
  );
}

export function RadioMark({ checked }: { checked: boolean }) {
  return (
    <span aria-hidden className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border border-border">
      {checked ? <span className="h-1.5 w-1.5 rounded-full bg-foreground" /> : null}
    </span>
  );
}
