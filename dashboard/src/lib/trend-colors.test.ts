import assert from "node:assert/strict";
import fs from "node:fs";
import { afterEach, describe, test } from "node:test";
import { TREND_COLORS_STORAGE_KEY } from "./local-store/schema.ts";
import { emitWorkspaceStorageChange } from "./local-store/storage.ts";
import {
  TREND_COLORS_ATTRIBUTE,
  getTrendColors,
  installTrendColors,
  setTrendColors,
  subscribeTrendColors,
  trendColorsBootstrapScript,
} from "./trend-colors.ts";

// ---------------------------------------------------------------------------
// Palette: contrast and colour-blind separation, measured from globals.css
// ---------------------------------------------------------------------------

type Triple = readonly [number, number, number];

const css = fs.readFileSync(new URL("../app/globals.css", import.meta.url), "utf8");

/** Tokens of one rule, as linear sRGB. */
function tokens(selector: string): Record<string, Triple> {
  const start = css.indexOf(`\n${selector} {`);
  assert.ok(start >= 0, `${selector} not found in globals.css`);
  const out: Record<string, Triple> = {};
  for (const [, name, l, c, h] of css.slice(start, css.indexOf("\n}", start)).matchAll(/--([\w-]+): oklch\(([\d.]+) ([\d.]+) ([\d.]+)\);/g)) {
    out[name] = oklchToLinear(Number(l), Number(c), Number(h));
  }
  return out;
}

const clamp = (value: Triple): Triple => value.map((x) => Math.min(1, Math.max(0, x))) as unknown as Triple;

function oklchToLinear(L: number, C: number, H: number): Triple {
  const a = C * Math.cos((H * Math.PI) / 180);
  const b = C * Math.sin((H * Math.PI) / 180);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return clamp([
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]);
}

function linearToOklab([r, g, b]: Triple): Triple {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

const encode = (x: number) => (x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055);
const decode = (x: number) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4);
/** `bg-up/10` over a surface, blended in sRGB as the browser does. */
const tint = (color: Triple, surface: Triple, alpha: number): Triple =>
  color.map((x, i) => decode(encode(x) * alpha + encode(surface[i]) * (1 - alpha))) as unknown as Triple;

function contrast(a: Triple, b: Triple): number {
  const [x, y] = [a, b].map(([r, g, bl]) => 0.2126 * r + 0.7152 * g + 0.0722 * bl);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/** Machado et al. (2009), full severity, on linear sRGB. */
const VISION: Record<string, readonly Triple[]> = {
  normal: [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
  deuteranopia: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
  protanopia: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
};

/** Oklab distance ×100 as seen with the given vision. */
function separation(a: Triple, b: Triple, vision: string): number {
  const [x, y] = [a, b].map((color) =>
    linearToOklab(clamp(VISION[vision].map((row) => row[0] * color[0] + row[1] * color[1] + row[2] * color[2]) as unknown as Triple)),
  );
  return 100 * Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]);
}

const BLUE_ORANGE = '[data-trend-colors="blue-orange"]';
const light = tokens(":root");
const dark = tokens(".dark");
const PALETTES = {
  "green/red light": light,
  "green/red dark": dark,
  "blue/orange light": { ...light, ...tokens(`html${BLUE_ORANGE}`) },
  "blue/orange dark": { ...dark, ...tokens(`html.dark${BLUE_ORANGE}`) },
};

describe("rise/fall palettes", () => {
  for (const [name, palette] of Object.entries(PALETTES)) {
    test(`${name}: text contrast is at least 4.5:1 on every surface and its own tint`, (t) => {
      for (const token of ["up", "down"]) {
        for (const surface of ["card", "background", "muted"]) {
          const plain = contrast(palette[token], palette[surface]);
          const chip = contrast(palette[token], tint(palette[token], palette[surface], 0.1));
          t.diagnostic(`--${token} on --${surface}: ${plain.toFixed(2)}, on its 10% tint: ${chip.toFixed(2)}`);
          assert.ok(plain >= 4.5 && chip >= 4.5, `--${token} on --${surface}: ${plain.toFixed(2)} / ${chip.toFixed(2)}`);
        }
      }
    });
  }

  for (const name of ["blue/orange light", "blue/orange dark"] as const) {
    test(`${name}: stays apart for colour-blind viewers, also from --chart-1/2`, (t) => {
      const palette = PALETTES[name];
      const pairs: Array<[string, string, number]> = [
        ["up", "down", 25],
        ["up", "chart-1", 15],
        ["up", "chart-2", 15],
        ["down", "chart-1", 15],
        ["down", "chart-2", 8],
        ["down", "warn", 8],
        ["chart-1", "chart-2", 15],
      ];
      for (const [a, b, minimum] of pairs) {
        for (const vision of Object.keys(VISION)) {
          const distance = separation(palette[a], palette[b], vision);
          t.diagnostic(`--${a} / --${b}, ${vision}: ${distance.toFixed(1)}`);
          assert.ok(distance >= minimum, `--${a} / --${b}, ${vision}: ${distance.toFixed(1)} < ${minimum}`);
        }
      }
    });
  }
});

// ---------------------------------------------------------------------------
// The choice: stored, applied to <html>, followed across tabs
// ---------------------------------------------------------------------------

function fakeBrowser(stored: string | null, { blocked = false } = {}) {
  const values = new Map<string, string>(stored === null ? [] : [[TREND_COLORS_STORAGE_KEY, stored]]);
  const attributes = new Map<string, string>();
  const localStorage = {
    getItem: (key: string) => {
      if (blocked) throw new Error("blocked");
      return values.get(key) ?? null;
    },
    setItem: (key: string, value: string) => {
      if (blocked) throw new Error("blocked");
      values.set(key, value);
    },
  };
  const document = {
    documentElement: {
      getAttribute: (name: string) => attributes.get(name) ?? null,
      setAttribute: (name: string, value: string) => void attributes.set(name, value),
      removeAttribute: (name: string) => void attributes.delete(name),
    },
  };
  const window = Object.assign(new EventTarget(), { localStorage });
  Object.assign(globalThis, { window, document });
  return { values, attributes, window, document, localStorage };
}

describe("rise/fall colour choice", () => {
  afterEach(() => {
    Reflect.deleteProperty(globalThis, "window");
    Reflect.deleteProperty(globalThis, "document");
  });

  test("the head script applies a stored blue/orange and nothing else", () => {
    for (const [stored, expected] of [["blue-orange", "blue-orange"], ["green-red", undefined], ["junk", undefined], [null, undefined]] as const) {
      const { document, localStorage, attributes } = fakeBrowser(stored);
      new Function("localStorage", "document", trendColorsBootstrapScript())(localStorage, document);
      assert.equal(attributes.get(TREND_COLORS_ATTRIBUTE), expected);
    }
    const { document, localStorage } = fakeBrowser(null, { blocked: true });
    assert.doesNotThrow(() => new Function("localStorage", "document", trendColorsBootstrapScript())(localStorage, document));
  });

  test("a choice is stored, shown and announced once", () => {
    const { values } = fakeBrowser(null);
    let calls = 0;
    const unsubscribe = subscribeTrendColors(() => (calls += 1));
    setTrendColors("blue-orange");
    setTrendColors("blue-orange");
    assert.equal(getTrendColors(), "blue-orange");
    assert.equal(values.get(TREND_COLORS_STORAGE_KEY), "blue-orange");
    assert.equal(calls, 1);
    setTrendColors("green-red");
    assert.equal(getTrendColors(), "green-red");
    assert.equal(calls, 2);
    unsubscribe();
  });

  test("blocked storage keeps the choice for the page view", () => {
    fakeBrowser(null, { blocked: true });
    const uninstall = installTrendColors();
    setTrendColors("blue-orange");
    emitWorkspaceStorageChange();
    assert.equal(getTrendColors(), "blue-orange");
    uninstall();
  });

  test("follows other tabs and workspace restores until uninstalled", () => {
    const { values, window } = fakeBrowser(null);
    const uninstall = installTrendColors();
    const fromOtherTab = (key: string | null) => window.dispatchEvent(Object.assign(new Event("storage"), { key }));

    values.set(TREND_COLORS_STORAGE_KEY, "blue-orange");
    fromOtherTab("theme");
    assert.equal(getTrendColors(), "green-red");
    fromOtherTab(TREND_COLORS_STORAGE_KEY);
    assert.equal(getTrendColors(), "blue-orange");

    values.set(TREND_COLORS_STORAGE_KEY, "green-red");
    emitWorkspaceStorageChange();
    assert.equal(getTrendColors(), "green-red");

    uninstall();
    values.set(TREND_COLORS_STORAGE_KEY, "blue-orange");
    fromOtherTab(TREND_COLORS_STORAGE_KEY);
    assert.equal(getTrendColors(), "green-red");
  });
});
