import assert from "node:assert/strict";
import { test } from "node:test";
import { openGraph, pageMetadata } from "./page-metadata.ts";

const PAGE = { locale: "tr", title: "Hisse Tarama", description: "Açıklama", path: "/tarama" } as const;

test("every page repeats the fields Next would otherwise drop", () => {
  const meta = pageMetadata(PAGE);
  assert.deepEqual(meta.alternates, { canonical: "/tarama" });
  assert.deepEqual(meta.openGraph, {
    type: "website",
    siteName: "Hisse Analizi",
    locale: "tr_TR",
    title: "Hisse Tarama",
    description: "Açıklama",
    url: "/tarama",
    images: [{ url: "/opengraph-image", alt: "Hisse Analizi", type: "image/png", width: 1200, height: 630 }],
  });
});

test("a page can name another canonical address but is shared as itself", () => {
  const meta = pageMetadata({
    ...PAGE,
    locale: "en",
    path: "/analiz/THYAO",
    canonical: "/hisse/THYAO",
    image: { path: "/hisse/THYAO/opengraph-image", alt: "THYAO" },
  });
  assert.deepEqual(meta.alternates, { canonical: "/hisse/THYAO" });
  const og = meta.openGraph as { url: string; locale: string; images: Array<{ url: string; alt: string }> };
  assert.equal(og.url, "/analiz/THYAO");
  assert.equal(og.locale, "en_US");
  assert.equal(og.images[0].url, "/hisse/THYAO/opengraph-image");
  assert.equal(og.images[0].alt, "THYAO");
});

test("without a path no address is claimed (site-wide default)", () => {
  assert.equal("url" in (openGraph({ locale: "fr", title: "x", description: "y" }) ?? {}), false);
});
