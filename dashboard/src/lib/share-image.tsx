import { readFile } from "node:fs/promises";
import path from "node:path";
import { ImageResponse } from "next/og";
import { SHARE_IMAGE_SIZE } from "./page-metadata";
import { siteOrigin } from "./schema";

/**
 * The picture shown when a link to the site is shared: paper background, ink
 * text and the site's own typefaces (assets/og, see OFL.txt there). It carries
 * no price: apps keep a preview for days, so any figure on it would be old.
 */

// Light theme of globals.css, as hex: the renderer does not read oklch().
const PAPER = "#f7f6f3";
const INK = "#1d1b18";
const MUTED = "#62605c";
const RULE = "#e0ddd8";

/** What the bundled fonts contain. For anything else the renderer would ask Google Fonts at runtime. */
const UNSUPPORTED = /[^\u0020-\u007e\u00a0-\u017f\u2013\u2014\u2018\u2019\u201c\u201d\u2026]/g;

let fonts: Promise<Array<{ name: string; data: Buffer; weight: 400; style: "normal" }>> | null = null;

function loadFonts() {
  fonts ??= Promise.all([
    readFile(path.join(process.cwd(), "assets/og/og-serif.ttf")),
    readFile(path.join(process.cwd(), "assets/og/og-sans.ttf")),
    readFile(path.join(process.cwd(), "assets/og/og-mono.ttf")),
  ]).then(([serif, sans, mono]) => [
    { name: "serif", data: serif, weight: 400, style: "normal" },
    { name: "sans", data: sans, weight: 400, style: "normal" },
    { name: "mono", data: mono, weight: 400, style: "normal" },
  ]);
  return fonts;
}

export async function shareImage({
  ticker,
  title,
  text,
  maxAge,
}: {
  /** Set above the title on stock images. */
  ticker?: string;
  title?: string;
  text: string;
  /** Seconds the image may be cached. */
  maxAge: number;
}): Promise<Response> {
  const heading = title?.replace(UNSUPPORTED, "").trim();
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "64px 72px 56px",
          background: PAPER,
          color: INK,
          fontFamily: "sans",
        }}
      >
        <div style={{ display: "flex", fontFamily: "serif", fontSize: 40, letterSpacing: "-0.015em" }}>
          {ticker ? "Hisse Analizi" : ""}
        </div>
        <div style={{ display: "flex", flexDirection: "column" }}>
          {ticker ? (
            <div style={{ display: "flex", fontFamily: "mono", fontSize: heading ? 132 : 168, lineHeight: 1, letterSpacing: "-0.02em" }}>{ticker}</div>
          ) : null}
          {heading ? (
            <div
              style={{
                // Short names in the list, full legal names when it comes from our own database.
                display: "block",
                lineClamp: 2,
                marginTop: ticker ? 28 : 0,
                fontFamily: "serif",
                fontSize: !ticker ? 148 : heading.length > 34 ? 48 : 68,
                lineHeight: 1.1,
                letterSpacing: "-0.015em",
              }}
            >
              {heading}
            </div>
          ) : null}
        </div>
        <div
          style={{
            display: "flex",
            alignItems: "flex-end",
            justifyContent: "space-between",
            paddingTop: 28,
            borderTop: `2px solid ${RULE}`,
            color: MUTED,
            fontSize: 27,
            lineHeight: 1.4,
          }}
        >
          <div style={{ display: "flex", width: 680 }}>{text}</div>
          <div style={{ display: "flex" }}>{new URL(siteOrigin()).host}</div>
        </div>
      </div>
    ),
    { ...SHARE_IMAGE_SIZE, fonts: await loadFonts(), headers: { "cache-control": `public, max-age=${maxAge}` } },
  );
}
