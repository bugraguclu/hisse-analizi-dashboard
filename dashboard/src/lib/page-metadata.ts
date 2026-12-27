import type { Metadata } from "next";
import { IS_DEMO } from "./demo.ts";
import type { Locale } from "./i18n";

const SITE_NAME = "Hisse Analizi";

const OPEN_GRAPH_LOCALES: Record<Locale, string> = { tr: "tr_TR", en: "en_US", fr: "fr_FR" };

/** Size of every generated share image (lib/share-image.tsx). */
export const SHARE_IMAGE_SIZE = { width: 1200, height: 630 };

export interface PageMetadataInput {
  locale: Locale;
  title: string;
  description: string;
  /** Address of this page, without query. */
  path: string;
  /** Address search engines should index instead, when another page shows the same content. */
  canonical?: string;
  type?: "website" | "article";
  /** Share image; the site-wide one (app/opengraph-image.ts) when omitted. */
  image?: { path: string; alt: string };
}

/**
 * Next replaces a parent's `openGraph` instead of merging into it, so every page
 * that sets one has to repeat the site name, language and image: build it here.
 * The twitter tags need nothing of their own, Next fills them from these.
 */
export function openGraph({ locale, title, description, path, type = "website", image }: Omit<PageMetadataInput, "path"> & { path?: string }): Metadata["openGraph"] {
  return {
    type,
    siteName: SITE_NAME,
    locale: OPEN_GRAPH_LOCALES[locale],
    title,
    description,
    ...(path ? { url: path } : {}),
    // The static demo has no route handlers, so no generated images either.
    ...(IS_DEMO
      ? {}
      : {
          images: [
            {
              url: image?.path ?? "/opengraph-image",
              alt: image?.alt ?? SITE_NAME,
              type: "image/png",
              ...SHARE_IMAGE_SIZE,
            },
          ],
        }),
  };
}

/** Title, description, canonical address and share preview of an indexable page. */
export function pageMetadata(input: PageMetadataInput): Metadata {
  return {
    title: input.title,
    description: input.description,
    alternates: { canonical: input.canonical ?? input.path },
    openGraph: openGraph(input),
  };
}
