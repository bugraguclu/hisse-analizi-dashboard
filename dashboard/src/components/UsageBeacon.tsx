"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { IS_DEMO } from "@/lib/demo";
import { PING_INTERVAL_MS, sendHit, trackingAllowed } from "@/lib/usage-beacon";

// Last page view sent: effects can run twice for one navigation (React Strict Mode,
// remounts), which must not count as two views.
let lastView: { path: string; at: number } | null = null;
const REPEAT_WINDOW_MS = 2_000;

/** Counts page views and visible minutes (see lib/usage-beacon.ts). Renders nothing. */
export function UsageBeacon() {
  const pathname = usePathname();

  useEffect(() => {
    if (IS_DEMO || !pathname || !trackingAllowed(navigator)) return;
    const now = Date.now();
    if (lastView && lastView.path === pathname && now - lastView.at < REPEAT_WINDOW_MS) return;
    lastView = { path: pathname, at: now };
    sendHit("pageview", pathname);
  }, [pathname]);

  useEffect(() => {
    if (IS_DEMO || !trackingAllowed(navigator)) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") sendHit("ping", window.location.pathname);
    }, PING_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, []);

  return null;
}
