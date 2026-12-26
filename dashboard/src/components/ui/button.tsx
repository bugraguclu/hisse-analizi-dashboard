import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

/**
 * Every button of the app: `<Button variant size touch>`, or `className={buttonVariants({ … })}`
 * on a <Link>, an <a> or a Base UI trigger. Later classes win, so `className` can adjust one detail.
 *
 * variant   use it for
 *   default   the one main action of a form or card (solid ink, not a brand colour)
 *   outline   any other action that should look like a button: retry, export, show more
 *   ghost     quiet actions in toolbars and icon buttons; with aria-pressed it is a switch
 *   danger    deletes or removes (add "border border-border bg-card" where it needs an edge)
 *   close     the X of a dialog, sheet or notice (icon size)
 *   chip      pick one of a few: the pressed one is solid ink (aria-pressed,
 *             or aria-current="page" on links)
 *   toggle    a filter that is on or off by itself: soft fill when on (aria-pressed); also
 *             page numbers (aria-current="page")
 *   tab       underlined tab (aria-selected or aria-pressed)
 *   link      an action written as a link: "show all"
 *   text      an underlined word inside muted text; keeps the size and weight around it
 *   add       a dashed empty place that takes something new: "add a card"
 *   sort      a table heading that sorts; darker while its <th> has aria-sort (right-aligned
 *             column: add "justify-end")
 *
 * size      xs 24px, sm 28px, md 32px (default), lg 36px; icon 32px, icon-sm 28px, icon-xs 24px, icon-2xs 20px
 *           (icon only: give it an aria-label); inline has no box of its own. chip and toggle
 *           start at sm; tab, link, text, sort, add and
 *           close bring their own size.
 *           Icons are sized here; write `size-…` on the icon only when it must differ.
 *
 * touch     what happens under a finger (44px target): "grow" (default) enlarges the button,
 *           "area" keeps its look and enlarges only what can be tapped. Use "area" inside a text
 *           field or a thin bar, never where two buttons are closer than their 44px areas: there pass
 *           touch={null} and shape the tap area in className.
 *
 * Elements that are not buttons to the eye (rows, day cells, options, whole cards) stay a raw
 * <button> with FOCUS_RING; button-usage.test.ts lists them with the reason.
 */
export const FOCUS_RING = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** The same ring drawn inside: rows, cells and controls in a scroller or popup that would clip it. */
export const FOCUS_RING_INSET = "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring";

const BOX = "shrink-0 whitespace-nowrap font-medium";

const styles = cva(
  `inline-flex items-center justify-center gap-1.5 rounded-md ${FOCUS_RING} disabled:pointer-events-none disabled:opacity-40 [&_svg]:pointer-events-none [&_svg]:shrink-0`,
  {
    // Sizes come first: a variant may override them.
    variants: {
      size: {
        xs: `${BOX} h-6 gap-1 px-2 text-2xs [&_svg:not([class*='size-'])]:size-3`,
        sm: `${BOX} h-7 px-2.5 text-xs [&_svg:not([class*='size-'])]:size-3.5`,
        md: `${BOX} h-8 px-3 text-ui [&_svg:not([class*='size-'])]:size-4`,
        lg: `${BOX} h-9 px-4 text-sm [&_svg:not([class*='size-'])]:size-4`,
        icon: "size-8 shrink-0 [&_svg:not([class*='size-'])]:size-4",
        "icon-sm": "size-7 shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        "icon-xs": "size-6 shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        "icon-2xs": "size-5 shrink-0 rounded-sm [&_svg:not([class*='size-'])]:size-3",
        tile: "min-h-24 gap-2 px-4 py-6 text-ui font-medium [&_svg:not([class*='size-'])]:size-4",
        tab: `${BOX} px-3 py-2 text-xs [&_svg:not([class*='size-'])]:size-3.5`,
        inline: "gap-1 rounded-sm [&_svg:not([class*='size-'])]:size-3",
      },
      variant: {
        default: "bg-foreground text-background motion-press hover:bg-foreground/85",
        outline: "border border-border bg-card text-foreground motion-press hover:bg-muted data-popup-open:bg-muted",
        ghost:
          "text-muted-foreground motion-press-subtle hover:bg-muted hover:text-foreground aria-pressed:bg-muted aria-pressed:text-foreground data-popup-open:bg-muted data-popup-open:text-foreground",
        danger: "text-destructive motion-press-subtle hover:bg-destructive/10",
        close: "close-icon-btn",
        chip: "border border-border bg-card text-muted-foreground motion-press-subtle hover:border-foreground/30 hover:text-foreground aria-pressed:border-foreground aria-pressed:bg-foreground aria-pressed:text-background aria-[current=page]:border-foreground aria-[current=page]:bg-foreground aria-[current=page]:text-background",
        toggle:
          "border border-border bg-card text-muted-foreground motion-press-subtle hover:border-foreground/30 hover:text-foreground data-popup-open:border-foreground/30 data-popup-open:bg-muted data-popup-open:text-foreground aria-pressed:border-foreground/30 aria-pressed:bg-muted aria-pressed:text-foreground aria-[current=page]:border-foreground/30 aria-[current=page]:bg-muted aria-[current=page]:text-foreground",
        // The ring goes inside: tab rows scroll sideways and would clip it.
        tab: "-mb-px rounded-t-sm rounded-b-none border-b-2 border-transparent text-muted-foreground motion-press-subtle hover:text-foreground focus-visible:-outline-offset-2 aria-pressed:border-foreground aria-pressed:text-foreground aria-selected:border-foreground aria-selected:text-foreground",
        link: "font-medium text-primary underline-offset-4 motion-press-subtle hover:underline",
        text: "underline underline-offset-2 motion-press-subtle hover:text-foreground",
        add: "rounded-2xl border border-dashed border-border text-muted-foreground motion-press-subtle hover:border-primary/60 hover:bg-primary/[0.04] hover:text-foreground",
        sort: "justify-start motion-press-subtle hover:text-foreground in-aria-[sort=ascending]:text-foreground in-aria-[sort=descending]:text-foreground",
      },
      touch: {
        grow: "pointer-coarse:min-h-11 pointer-coarse:min-w-11",
        area: "relative pointer-coarse:after:absolute pointer-coarse:after:left-1/2 pointer-coarse:after:top-1/2 pointer-coarse:after:size-full pointer-coarse:after:min-h-11 pointer-coarse:after:min-w-11 pointer-coarse:after:-translate-1/2",
      },
    },
    defaultVariants: { variant: "default", size: "md", touch: "grow" },
  },
);

export type ButtonVariantProps = VariantProps<typeof styles>;

const OWN_SIZE: Partial<Record<NonNullable<ButtonVariantProps["variant"]>, ButtonVariantProps["size"]>> = {
  chip: "sm",
  toggle: "sm",
  tab: "tab",
  link: "inline",
  text: "inline",
  sort: "inline",
  add: "tile",
  close: "icon",
};

export function buttonVariants({
  variant,
  size,
  touch,
  className,
}: ButtonVariantProps & { className?: string } = {}): string {
  return cn(styles({ variant, size: size ?? (variant ? OWN_SIZE[variant] : undefined), touch }), className);
}

/** A <button> (type="button" unless set) in one of the looks above. */
export function Button({
  className,
  variant,
  size,
  touch,
  type = "button",
  ...props
}: React.ComponentProps<"button"> & ButtonVariantProps) {
  return <button type={type} className={buttonVariants({ variant, size, touch, className })} {...props} />;
}
