import type { MetadataRoute } from "next";
import { absUrl, siteOrigin } from "../lib/schema.ts";

/**
 * Public read endpoints the pages load their content from. Search engines run
 * the pages' scripts and obey robots.txt while doing so: with all of /api/
 * closed they would see stock and market pages without any data.
 */
const PAGE_DATA = [
  "companies",
  "data",
  "events",
  "financials",
  "fundamentals",
  "macro",
  "market",
  "news",
  "prices",
  "technical",
];

/** Read SITE_URL when asked, not at build time (same as the sitemap). */
export const dynamic = "force-dynamic";

/**
 * Personal pages (/alarmlar, /sayfalarim) and /offline are not listed: they carry
 * a noindex tag, which a crawler can only obey if it is allowed to read the page.
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: ["/", ...PAGE_DATA.map((name) => `/api/${name}`)], disallow: "/api/" },
    sitemap: absUrl(siteOrigin(), "/sitemap.xml"),
  };
}
