import { TREND_COLORS_STORAGE_KEY, sanitizeTrendColorsValue, type TrendColors } from "./local-store/schema.ts";
import { WORKSPACE_STORAGE_EVENT } from "./local-store/storage.ts";

/**
 * Which colour pair marks rising and falling prices: green/red, or blue/orange for
 * people who cannot tell green from red. The choice is an attribute on <html> that
 * globals.css answers with other --up/--down values, so every page and chart follows.
 */

export type { TrendColors };

export const DEFAULT_TREND_COLORS: TrendColors = "green-red";
export const TREND_COLORS_ATTRIBUTE = "data-trend-colors";

/** Inline <head> script: a stored choice applies before the first paint. */
export function trendColorsBootstrapScript(): string {
  return `(function(){try{if(localStorage.getItem(${JSON.stringify(TREND_COLORS_STORAGE_KEY)})==="blue-orange")document.documentElement.setAttribute(${JSON.stringify(TREND_COLORS_ATTRIBUTE)},"blue-orange");}catch(e){}})();`;
}

const listeners = new Set<() => void>();

/** What the page shows now (the attribute, so it also holds when storage is blocked). */
export function getTrendColors(): TrendColors {
  return sanitizeTrendColorsValue(document.documentElement.getAttribute(TREND_COLORS_ATTRIBUTE)) ?? DEFAULT_TREND_COLORS;
}

function apply(next: TrendColors) {
  if (next === getTrendColors()) return;
  if (next === DEFAULT_TREND_COLORS) document.documentElement.removeAttribute(TREND_COLORS_ATTRIBUTE);
  else document.documentElement.setAttribute(TREND_COLORS_ATTRIBUTE, next);
  listeners.forEach((listener) => listener());
}

export function setTrendColors(next: TrendColors): void {
  try {
    window.localStorage.setItem(TREND_COLORS_STORAGE_KEY, next);
  } catch {
    // Private mode / blocked storage: the choice lasts for this page view.
  }
  apply(next);
}

export function subscribeTrendColors(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Follow the stored choice: changes in other tabs and workspace restores. */
export function installTrendColors(): () => void {
  const sync = () => {
    try {
      apply(sanitizeTrendColorsValue(window.localStorage.getItem(TREND_COLORS_STORAGE_KEY)) ?? DEFAULT_TREND_COLORS);
    } catch {
      // Blocked storage: keep what the page shows.
    }
  };
  const onStorage = (event: StorageEvent) => {
    if (event.key === TREND_COLORS_STORAGE_KEY || event.key === null) sync();
  };
  sync();
  window.addEventListener("storage", onStorage);
  window.addEventListener(WORKSPACE_STORAGE_EVENT, sync);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(WORKSPACE_STORAGE_EVENT, sync);
  };
}
