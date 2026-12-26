import type { ReactNode } from "react";
import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Column cells shared by the index and sector lists, so both read as the same table. */
export const HUB_HEAD = "whitespace-nowrap border-b border-border px-3 py-2 text-right text-2xs font-medium text-muted-foreground";
export const HUB_CELL = "whitespace-nowrap px-3 py-2.5 text-right font-mono text-ui tabular-nums text-foreground";
export const HUB_ROW_HEAD = "py-2.5 pl-4 pr-3 text-left font-normal";

/** Links to the neighbouring lists, at the end of the page title row. */
export function HubLinks({ links }: { links: ReadonlyArray<{ href: string; label: string }> }) {
  return (
    <div className="flex flex-wrap gap-2">
      {links.map((link) => (
        <Link key={link.href} href={link.href} className={buttonVariants({ variant: "outline" })}>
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
        "text-ui font-medium text-foreground after:absolute after:inset-0 after:content-[''] group-hover:text-primary focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring",
        className,
      )}
    >
      {children}
    </Link>
  );
}
