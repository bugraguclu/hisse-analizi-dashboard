/** Fired when the browser refused to store a personal change (storage full or blocked). */
export const UNSAVED_EVENT = "hisse:unsaved";

/** The change lives on in memory only; <UnsavedNotice> tells the visitor, wherever they made it. */
export function reportUnsaved(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(UNSAVED_EVENT));
}
