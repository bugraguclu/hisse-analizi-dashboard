import type { MetadataRoute } from "next";
import { ATLAS_CONCEPTS, atlasHref } from "../lib/atlas.ts";
import { companyNames } from "../lib/company-directory.ts";
import { allCanonicalSectorKeys, DISCOVERY_INDICES, indexPageHref, sectorPageHref } from "../lib/discovery.ts";
import { absUrl, siteOrigin } from "../lib/schema.ts";

/** Built per request: the company list comes from the API, which a build cannot reach. */
export const dynamic = "force-dynamic";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const origin = siteOrigin();

  const coreRoutes: MetadataRoute.Sitemap = [
    { url: absUrl(origin, "/"), changeFrequency: "hourly", priority: 1 },
    { url: absUrl(origin, "/tarama"), changeFrequency: "hourly", priority: 0.9 },
    { url: absUrl(origin, "/makro"), changeFrequency: "daily", priority: 0.8 },
    { url: absUrl(origin, "/events"), changeFrequency: "hourly", priority: 0.8 },
    { url: absUrl(origin, "/atlas"), changeFrequency: "weekly", priority: 0.85 },
    { url: absUrl(origin, "/rehber"), changeFrequency: "monthly", priority: 0.6 },
    { url: absUrl(origin, "/endeks"), changeFrequency: "daily", priority: 0.85 },
    { url: absUrl(origin, "/sektor"), changeFrequency: "daily", priority: 0.85 },
    { url: absUrl(origin, "/gizlilik"), changeFrequency: "monthly", priority: 0.3 },
  ];

  const atlasRoutes: MetadataRoute.Sitemap = ATLAS_CONCEPTS.map((concept) => ({
    url: absUrl(origin, atlasHref(concept.slug)),
    changeFrequency: "monthly",
    priority: 0.75,
  }));

  const indexRoutes: MetadataRoute.Sitemap = DISCOVERY_INDICES.map((item) => ({
    url: absUrl(origin, indexPageHref(item.slug)),
    changeFrequency: "daily",
    priority: 0.8,
  }));

  const sectorRoutes: MetadataRoute.Sitemap = allCanonicalSectorKeys().map((key) => ({
    url: absUrl(origin, sectorPageHref(key)),
    changeFrequency: "daily",
    priority: 0.75,
  }));

  // One address per stock. The overview links to /temel and /teknik; /analiz repeats
  // their cards and points to the overview as canonical. Empty while the API is down.
  const stockRoutes: MetadataRoute.Sitemap = [...(await companyNames(5000)).keys()].sort().map((ticker) => ({
    url: absUrl(origin, `/hisse/${ticker}`),
    changeFrequency: "daily",
    priority: 0.7,
  }));

  return [...coreRoutes, ...atlasRoutes, ...indexRoutes, ...sectorRoutes, ...stockRoutes];
}
