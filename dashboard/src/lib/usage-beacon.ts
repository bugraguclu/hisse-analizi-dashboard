/**
 * Cookieless usage counter (server side: src/api/routers_stats.py).
 *
 * The browser keeps one random id per local calendar day in localStorage and makes a
 * new one when the day changes, so the server can count daily visitors without being
 * able to link one day to the next. `returning` only tells whether this browser had
 * an id from an earlier day. Nothing is sent when the visitor asks not to be tracked
 * (Global Privacy Control / Do Not Track), in automated browsers, or in the demo.
 */

export const VISIT_STORAGE_KEY = "hisse:visit";
export const PING_INTERVAL_MS = 60_000;
const ENDPOINT = "/api/stats/hit";

export type VisitState = { day: string; visitor: string; returning: boolean };
export type HitKind = "pageview" | "ping";

/** Local calendar day, YYYY-MM-DD. */
export function localDay(now: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function randomVisitorId(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function parseState(raw: string | null): VisitState | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as Partial<VisitState>;
    if (typeof value.day === "string" && typeof value.visitor === "string" && /^[0-9a-f]{32}$/.test(value.visitor)) {
      return { day: value.day, visitor: value.visitor, returning: value.returning === true };
    }
  } catch {
    // corrupt entry: start over
  }
  return null;
}

/** Today's state: the stored one when it is from today, else a fresh id. */
export function nextVisitState(storedRaw: string | null, today: string, makeId: () => string = randomVisitorId): VisitState {
  const stored = parseState(storedRaw);
  if (stored && stored.day === today) return stored;
  return { day: today, visitor: makeId(), returning: stored !== null };
}

export function trackingAllowed(nav: Navigator | undefined): boolean {
  if (!nav) return false;
  const extra = nav as Navigator & { globalPrivacyControl?: boolean };
  if (extra.globalPrivacyControl === true) return false;
  if (nav.doNotTrack === "1") return false;
  if (nav.webdriver) return false;
  return true;
}

function currentState(): VisitState | null {
  try {
    const state = nextVisitState(localStorage.getItem(VISIT_STORAGE_KEY), localDay(new Date()));
    localStorage.setItem(VISIT_STORAGE_KEY, JSON.stringify(state));
    return state;
  } catch {
    return null; // storage blocked (private mode, policy): count nothing
  }
}

export function sendHit(kind: HitKind, path: string): void {
  const state = currentState();
  if (!state) return;
  const body = JSON.stringify({ visitor: state.visitor, returning: state.returning, kind, path });
  try {
    const blob = new Blob([body], { type: "application/json" });
    if (navigator.sendBeacon?.(ENDPOINT, blob)) return;
  } catch {
    // fall through to fetch
  }
  void fetch(ENDPOINT, { method: "POST", body, keepalive: true, headers: { "content-type": "application/json" } }).catch(() => {});
}
