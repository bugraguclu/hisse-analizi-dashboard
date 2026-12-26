"use client";

import { useCallback, useState } from "react";

/** Whether an element is at least `min` px wide: `[ref, wide]` (false until it is measured). */
export function useMinWidth(min: number): [(element: HTMLElement | null) => (() => void) | undefined, boolean] {
  const [wide, setWide] = useState(false);
  const ref = useCallback(
    (element: HTMLElement | null) => {
      if (!element) return undefined;
      const observer = new ResizeObserver(([entry]) => setWide(entry.contentRect.width >= min));
      observer.observe(element);
      return () => observer.disconnect();
    },
    [min],
  );
  return [ref, wide];
}
