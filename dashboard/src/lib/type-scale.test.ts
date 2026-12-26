import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { MIN_PX, STEP_NAMES, checkTypeScale, problemsIn, replacement, rewrite } from "../../scripts/type-scale.mjs";
import { cn } from "./utils.ts";

const css = fs.readFileSync(path.resolve(import.meta.dirname, "../app/globals.css"), "utf8");

describe("type scale", () => {
  it("has no size outside the scale in src/", () => {
    assert.deepEqual(checkTypeScale(), []);
  });

  it("defines the script's steps in globals.css, the smallest at 11px", () => {
    const defined = [...css.matchAll(/^\s*--text-([a-z0-9]+): ([\d.]+rem|clamp\([^;]+\));/gm)];
    assert.deepEqual(defined.map(([, name]) => name), STEP_NAMES);
    assert.equal(parseFloat(defined[0][2]) * 16, MIN_PX);
  });

  it("maps every old size to a step", () => {
    const expected: Record<string, string> = {
      "8px": "2xs", "9px": "2xs", "10px": "2xs", "11px": "2xs", "11.5px": "xs", "12px": "xs", "13px": "ui", "14px": "sm",
      "15px": "base", "17px": "lg", "19px": "lg", "22px": "xl", "28px": "title", "32px": "title", "34px": "title", "0.8rem": "ui",
    };
    for (const [size, step] of Object.entries(expected)) assert.equal(replacement(`text-[${size}]`), `text-${step}`, size);
    assert.equal(replacement("text-2xl"), "text-xl");
    assert.equal(replacement("text-3xl"), "text-title");
    assert.equal(replacement("text-[clamp(1rem,2vw,2rem)]"), null);
  });

  it("rewrites classes with their variants, drops repeats and leaves the rest alone", () => {
    assert.equal(rewrite('"h-9 text-base sm:text-[13px]"'), '"h-9 text-base sm:text-ui"');
    assert.equal(rewrite('"font-display text-[28px] md:text-[32px]"'), '"font-display text-title"');
    assert.equal(rewrite('"text-[10px] pointer-coarse:text-[11px] px-1"'), '"text-2xs px-1"');
    const untouched = '"text-[var(--up)] text-[#123456] w-[11px] md:text-xs text-xs/5"';
    assert.equal(rewrite(untouched), untouched);
  });

  it("reports small and off-scale sizes however they are written", () => {
    const found = (source: string, options?: { css: boolean }) => problemsIn(source, options).length;
    assert.equal(found('className="text-[11px]"'), 1);
    assert.equal(found('className="text-[length:var(--x)] [font-size:9px]"'), 2);
    assert.equal(found("`text-[${size}px]`"), 1);
    assert.equal(found("tick={{ fontSize: 10 }}"), 1);
    assert.equal(found("<text fontSize={9}>"), 1);
    assert.equal(found("context.font = `600 ${single ? 8 : 9}px ${family}`;"), 2);
    assert.equal(found("context.font = `600 ${px(15)} ${family}`; tick={{ fontSize: 11 }}"), 0);
    assert.equal(found("font-size: 13px;", { css: true }), 1);
    assert.equal(found("font-size: var(--text-ui);", { css: true }), 0);
  });
});

describe("cn with the type scale", () => {
  it("keeps the size and the colour side by side", () => {
    for (const step of STEP_NAMES) {
      assert.equal(cn(`text-${step}`, "text-foreground"), `text-${step} text-foreground`);
      assert.equal(cn("text-muted-foreground", `text-${step}`), `text-muted-foreground text-${step}`);
    }
  });

  it("lets the last size win, also with a variant", () => {
    for (const step of STEP_NAMES.filter((name) => name !== "xs")) {
      assert.equal(cn(`text-${step}`, "text-xs"), "text-xs");
      assert.equal(cn("text-xs", `text-${step}`), `text-${step}`);
      assert.equal(cn("md:text-xs", `md:text-${step}`), `md:text-${step}`);
    }
  });
});
