"use client";

import { SEVERITY_RULE_CLASS, type SeverityKey } from "@/components/shared/SeverityBadge";
import { cn } from "@/lib/utils";

/** 2px vertical marker echoing the row-edge severity rule (INFO gets a neutral one). */
export function SeverityMarker({ level, className }: { level: SeverityKey; className?: string }) {
  return <span aria-hidden="true" className={cn("inline-block h-3 w-0.5 shrink-0", SEVERITY_RULE_CLASS[level] ?? "bg-muted-foreground/40", className)} />;
}
