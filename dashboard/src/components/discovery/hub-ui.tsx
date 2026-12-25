import type { ReactNode } from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";

/** Column cells shared by the index and sector lists, so both read as the same table. */
export const HUB_HEAD = "whitespace-nowrap border-b border-border px-3 py-2 text-right text-[11px] font-medium text-muted-foreground";
export const HUB_CELL = "whitespace-nowrap px-3 py-2.5 text-right font-mono text-[13px] tabular-nums text-foreground";
export const HUB_ROW_HEAD = "py-2.5 pl-4 pr-3 text-left font-normal";

const HEADER_LINK =
  "motion-press-subtle inline-flex items-center rounded-md border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring pointer-coarse:min-h-11";

/** Links to the neighbouring lists, at the end of the page title row. */
export function HubLinks({ links }: { links: ReadonlyArray<{ href: string; label: string }> }) {
  return (
    <div className="flex flex-wrap gap-2">
      {links.map((link) => (
        <Link key={link.href} href={link.href} className={HEADER_LINK}>
          {link.label}
        </Link>
      ))}
    </div>
  );
}

/** Row title: the only link of the row, stretched over it so the whole row is one target. */
export function HubRowLink({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  return (
    <Link
      href={href}
      className={cn(
        "text-[13px] font-medium text-foreground after:absolute after:inset-0 after:content-[''] group-hover:text-primary focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring",
        className,
      )}
    >
      {children}
    </Link>
  );
}
