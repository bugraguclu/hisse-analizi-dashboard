import type { ReactNode } from "react";
import { FOCUS_RING, FOCUS_RING_INSET } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** A whole card that is one link. */
export const CARD_LINK = `group card-surface transition-colors hover:border-foreground/30 ${FOCUS_RING}`;

/** One of several cards to pick from (a widget, a template): stays a raw <button>. */
export const OPTION_CARD = `group flex w-full items-start gap-3 rounded-lg border border-border bg-card p-3 text-left motion-press-subtle hover:border-foreground/30 hover:bg-row-hover disabled:pointer-events-none disabled:opacity-40 ${FOCUS_RING_INSET}`;

/**
 * Title row of every card: the title (with an optional line under it) on the left, actions on the
 * right. Actions wrap under the title when the card is narrow and then start at its edge.
 * No rule under it: a rule stands between two items, never under a heading. A body that scrolls
 * shows one while its content passes under the title (`scroll-edge`).
 */
export function CardHeader({
  id,
  title,
  subtitle,
  actions,
  level = 2,
  className,
}: {
  /** id of the heading, for the card's aria-labelledby. */
  id?: string;
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  level?: 2 | 3;
  className?: string;
}) {
  const Heading = level === 3 ? "h3" : "h2";
  return (
    <header className={cn("flex min-h-10 shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-4 pb-2 pt-3", className)}>
      <div className="min-w-0">
        <Heading id={id} className="text-ui font-semibold leading-5 text-foreground">
          {title}
        </Heading>
        {subtitle ? <div className="text-2xs leading-4 text-muted-foreground">{subtitle}</div> : null}
      </div>
      {actions ? <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2 text-xs">{actions}</div> : null}
    </header>
  );
}

/** Small print under a card's content: source, date, method. */
export const CARD_NOTE = "shrink-0 border-t border-border px-4 py-2.5 text-2xs leading-relaxed text-muted-foreground";
