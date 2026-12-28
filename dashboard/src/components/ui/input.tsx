"use client";

import { useImperativeHandle, useRef, type ComponentProps, type Ref } from "react";
import { Input as InputPrimitive } from "@base-ui/react/input";
import { Search, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Every text field, select and text area of the app. Focus shows on the border, for a mouse too;
 * reached with the keyboard, the field gets the app's focus ring over that border (globals.css).
 * 16px below md, because iOS zooms the page into any smaller field it focuses.
 */
export const FIELD =
  "w-full min-w-0 rounded-md border border-input bg-card px-2.5 text-base text-foreground transition-colors placeholder:text-muted-foreground hover:border-foreground/30 focus:border-ring disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive md:text-ui";

/** sm 32px (inside forms and cards), md 36px (a page's own search and filters); 44px under a finger. */
const HEIGHT = { sm: "h-8 pointer-coarse:h-11", md: "h-9 pointer-coarse:h-11" } as const;

export type FieldSize = keyof typeof HEIGHT;

export function fieldClass(size: FieldSize = "sm", className?: string): string {
  return cn(FIELD, HEIGHT[size], className);
}

type Sized<T> = Omit<T, "size"> & { size?: FieldSize };

export function Input({ className, size, ...props }: Sized<ComponentProps<"input">>) {
  return <InputPrimitive data-slot="input" className={fieldClass(size, className)} {...props} />;
}

/** The browser's own select, in the look of the other fields. */
export function Select({ className, size, ...props }: Sized<ComponentProps<"select">>) {
  return <select className={fieldClass(size, cn("px-2", className))} {...props} />;
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return <textarea className={cn(FIELD, "block resize-y py-2 leading-relaxed", className)} {...props} />;
}

/**
 * The browser's own checkbox. Browsers ignore corners set on it, so the focus ring would be a sharp
 * square: the box around it carries the ring instead. `className` places and sizes that box.
 */
export function Checkbox({ className, ...props }: Omit<ComponentProps<"input">, "type">) {
  return (
    <span className={cn("focus-host inline-flex size-4 shrink-0 rounded-sm", className)}>
      <input type="checkbox" className="size-full accent-foreground" {...props} />
    </span>
  );
}

/** Search field with its magnifier and a clear button that gives the focus back. */
export function SearchField({
  value,
  onValueChange,
  label,
  clearLabel,
  size = "md",
  className,
  inputClassName,
  ref,
  ...props
}: Omit<ComponentProps<"input">, "size" | "value" | "onChange" | "type"> & {
  value: string;
  onValueChange: (value: string) => void;
  /** Accessible name of the field. */
  label: string;
  clearLabel: string;
  size?: FieldSize;
  inputClassName?: string;
  ref?: Ref<HTMLInputElement>;
}) {
  const input = useRef<HTMLInputElement>(null);
  useImperativeHandle(ref, () => input.current as HTMLInputElement, []);
  return (
    <div className={cn("relative", className)}>
      <Search aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
      <input
        ref={input}
        type="search"
        value={value}
        onChange={(event) => onValueChange(event.target.value)}
        aria-label={label}
        className={fieldClass(size, cn("pl-8 pr-8 pointer-coarse:pr-11 [&::-webkit-search-cancel-button]:hidden", inputClassName))}
        {...props}
      />
      {value ? (
        <Button
          variant="ghost"
          size="icon-xs"
          touch="area"
          onClick={() => {
            onValueChange("");
            input.current?.focus();
          }}
          aria-label={clearLabel}
          className="absolute right-1.5 top-1/2 -translate-y-1/2 pointer-coarse:right-2.5"
        >
          <X aria-hidden="true" />
        </Button>
      ) : null}
    </div>
  );
}
