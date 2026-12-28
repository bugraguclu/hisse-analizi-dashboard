"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { WAIT } from "@/lib/timing";

/**
 * Whether to show a progress cue for `active`: not for a background refresh that is over in a
 * blink, at once after a press (`begin`), and never for less than `WAIT.busyMin`.
 */
export function useBusyIndicator(active: boolean): readonly [shown: boolean, begin: () => void] {
  const [shown, setShown] = useState(false);
  const since = useRef(0);
  useEffect(() => {
    if (active === shown) return;
    const wait = active ? WAIT.indicator : Math.max(0, since.current + WAIT.busyMin - performance.now());
    const timer = setTimeout(() => {
      if (active) since.current = performance.now();
      setShown(active);
    }, wait);
    return () => clearTimeout(timer);
  }, [active, shown]);
  const begin = useCallback(() => {
    since.current = performance.now();
    setShown(true);
  }, []);
  return [shown, begin];
}

export type WaitStage = "short" | "slow" | "long";

/** How long the component has been waiting (since it mounted). */
export function useWaitStage(): WaitStage {
  const [stage, setStage] = useState<WaitStage>("short");
  useEffect(() => {
    const slow = setTimeout(() => setStage("slow"), WAIT.slow);
    const long = setTimeout(() => setStage("long"), WAIT.long);
    return () => {
      clearTimeout(slow);
      clearTimeout(long);
    };
  }, []);
  return stage;
}

/** Seconds since the component mounted, or null until there is something worth counting (`WAIT.slow`). */
export function useWaitSeconds(): number | null {
  const [seconds, setSeconds] = useState<number | null>(null);
  useEffect(() => {
    const started = performance.now();
    const timer = setInterval(() => {
      const waited = performance.now() - started;
      if (waited >= WAIT.slow) setSeconds(Math.round(waited / 1_000));
    }, 1_000);
    return () => clearInterval(timer);
  }, []);
  return seconds;
}

/** `value`, but each one shown stays at least `minMs`; what comes and goes faster is skipped. */
export function useSteadyValue<T>(value: T, minMs: number): T {
  const [shown, setShown] = useState(value);
  const since = useRef<number | null>(null);
  useEffect(() => {
    if (Object.is(value, shown)) return;
    const wait = since.current === null ? 0 : Math.max(0, since.current + minMs - performance.now());
    const timer = setTimeout(() => {
      since.current = performance.now();
      setShown(value);
    }, wait);
    return () => clearTimeout(timer);
  }, [value, shown, minMs]);
  return shown;
}

/**
 * For a stand-in that another placeholder replaces (a card whose code is still loading). The next
 * one starts visible if this one already was: its invisible first moment (`skeleton-wait` in
 * globals.css) would be a gap between the two, seen as a flash. One timer per stand-in, set on the
 * root, because a page holds hundreds of placeholders.
 */
export function useIndicatorHandover() {
  useEffect(() => {
    const root = document.documentElement.style;
    const shown = setTimeout(() => root.setProperty("--indicator-delay", "0ms"), WAIT.indicator);
    return () => {
      clearTimeout(shown);
      setTimeout(() => root.removeProperty("--indicator-delay"), 1_000);
    };
  }, []);
}
