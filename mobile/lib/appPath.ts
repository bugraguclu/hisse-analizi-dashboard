import { readExternalAppUrl, routeForAction, type ResolvedRoute } from "./externalLinking.ts";

export const SITE_ORIGIN = "https://hisse-analizi.duckdns.org";

export type AppPathTarget = { kind: "route"; route: ResolvedRoute } | { kind: "browser"; url: string };

/**
 * Where a link written for the website ("/atlas/rsi", "/hisse/THYAO", a full URL) should open:
 * the app's own screen when there is one, otherwise the browser. `null` for anything that is
 * not a site path or an http(s) address.
 */
export function resolveAppPath(webPath: string): AppPathTarget | null {
  const raw = webPath.trim();
  // Plain concatenation keeps "//host" and "/\host" on the site instead of another origin.
  const absolute = raw.startsWith("/") ? `${SITE_ORIGIN}${raw}` : raw;
  let url: URL;
  try {
    url = new URL(absolute);
  } catch {
    return null;
  }
  const reading = readExternalAppUrl(absolute);
  if (reading && "action" in reading) return { kind: "route", route: routeForAction(reading.action) };
  if (url.protocol !== "https:" && url.protocol !== "http:") return null;
  return { kind: "browser", url: url.toString() };
}
