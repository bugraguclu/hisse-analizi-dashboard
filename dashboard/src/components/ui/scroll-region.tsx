import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/**
 * A box that scrolls by itself and is reached with Tab, so the arrow keys can scroll it. Its focus
 * ring is drawn on a frame around the box: on the box itself, sticky rows and columns would cover
 * the ring and an edge fade would wash it out. `frameClassName` places the frame (margins, corners).
 */
export function ScrollRegion({ className, frameClassName, ...props }: ComponentProps<"div"> & { frameClassName?: string }) {
  return (
    <div className={cn("focus-frame min-w-0 rounded-2xl", frameClassName)}>
      <div role="region" tabIndex={0} className={cn("scrollbar-thin", className)} {...props} />
    </div>
  );
}
