"use client";

import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

/**
 * useState that comes back with the Back button: opening a stock from a sorted, filtered
 * list and returning shows the list as it was left. A normal visit starts fresh, and nothing
 * outlives the tab, so there is nothing to clear and nothing to mismatch on the server.
 */
const memory = new Map<string, unknown>();
const RETURN_WINDOW_MS = 3_000;
let returnedAt = Number.NEGATIVE_INFINITY;

if (typeof window !== "undefined") {
  window.addEventListener("popstate", () => {
    returnedAt = performance.now();
  });
}

export function useViewMemory<T>(key: string, initial: T): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() =>
    memory.has(key) && performance.now() - returnedAt < RETURN_WINDOW_MS ? (memory.get(key) as T) : initial,
  );
  useEffect(() => {
    memory.set(key, value);
  }, [key, value]);
  return [value, setValue];
}
