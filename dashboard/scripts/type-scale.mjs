#!/usr/bin/env node
/**
 * One type scale for the web app. The steps live in src/app/globals.css (`--text-*`);
 * this script keeps every other font size out of src/.
 *
 *   node scripts/type-scale.mjs --check           lists sizes outside the scale, exits 1 (also run by check:content)
 *   node scripts/type-scale.mjs --write           replaces them with the nearest step
 *   ... --src <folder>                            works on another folder, e.g. a scratch copy
 */

import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/* ----------------------------------------------------------------------------
 * NOT CHECKED YET — these folders are being edited on other branches.
 * When they are merged: empty this list, run --write, then --check.
 * ------------------------------------------------------------------------- */
export const EXCLUDED = ["components/stock", "components/charts", "components/news", "components/widgets"];

/** The largest size (px) each step takes over; a size between two steps goes up, never down. */
const STEPS = [
  [11, "2xs"],
  [12, "xs"],
  [13, "ui"],
  [14, "sm"],
  [16, "base"],
  [19, "lg"],
  [24, "xl"],
  [36, "title"],
];
export const MIN_PX = STEPS[0][0];
export const STEP_NAMES = STEPS.map(([, name]) => name);

/** Tailwind's own names above the scale. */
const NAMED = { "2xl": 24, "3xl": 30, "4xl": 36 };

const SRC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../src");

// `text-[11px]`, `md:text-[0.8rem]`, `text-[clamp(...)]`, `text-[length:...]`, `text-(length:...)`, `text-[${size}px]`,
// `[font-size:9px]` and `text-2xl`…`text-9xl`. Colours such as `text-[#fff]` or `text-[var(--x)]` do not match.
const SIZE_CLASS = /(?<![\w-])(?:text-(?:\[(?:length:|clamp\(|calc\(|min\(|max\(|[\d.]|\$\{)[^\]\s]*\]|\(length:[^)\s]*\)|[2-9]xl\b)|\[font-size:[^\]\s]*\])/g;
// `font-size: 10px`, `fontSize: 10`, `fontSize={10}`, `fontSize: "0.6rem"`.
const SIZE_VALUE = /(?<!\[)(?:font-size\s*:|\bfontSize\s*[:=])\s*[{"'`\s]*([\d.]+)(px|rem)?/g;
// Canvas text: `context.font = `500 10px ${family}``, also through a `px(10)` helper or a `? 8 : 9` choice.
const CANVAS_FONT = /\.font\s*=\s*(.*)$/;
const CANVAS_SIZE = /(?<![\d.])(\d+(?:\.\d+)?)(?=\s*(?:\}?px\b|\)|:))/g;

function toPx(value, unit) {
  return Number(value) * (unit === "rem" || unit === "em" ? 16 : 1);
}

/** The class that replaces an off-scale one; null when a person has to choose. */
export function replacement(className) {
  const named = /^text-([2-9]xl)$/.exec(className);
  const sized = /^text-\[(?:length:)?([\d.]+)(px|rem|em)\]$/.exec(className);
  const px = named ? NAMED[named[1]] : sized ? toPx(sized[1], sized[2]) : undefined;
  const step = px === undefined ? undefined : STEPS.find(([max]) => px <= max);
  return step ? `text-${step[1]}` : null;
}

const STEP_CLASS = new RegExp(`^((?:\\S+:)?)text-(${STEP_NAMES.join("|")})$`);

/** "text-title md:text-title" → "text-title": two old sizes can end up on the same step. */
function dropRepeats(classList) {
  const sizes = classList.split(/\s+/).map((name) => STEP_CLASS.exec(name)).filter(Boolean);
  const oneStep = sizes.length > 1 && sizes.some(([, variant]) => !variant) && new Set(sizes.map(([, , step]) => step)).size === 1;
  if (!oneStep) return classList;
  const repeats = new Set(sizes.filter(([, variant]) => variant).map(([name]) => name));
  return classList.split(" ").filter((name) => !repeats.has(name)).join(" ");
}

export function rewrite(source) {
  const lines = source.split("\n").map((line) => {
    const next = line.replace(SIZE_CLASS, (found) => replacement(found) ?? found);
    return next === line ? line : next.replace(/(?<=")[^"]*(?=")/g, dropRepeats);
  });
  return lines.join("\n");
}

/** Every off-scale size in one file: [{ line, found, detail }]. */
export function problemsIn(source, { css = false } = {}) {
  const problems = [];
  source.split("\n").forEach((text, index) => {
    for (const [found] of text.matchAll(SIZE_CLASS)) {
      const next = replacement(found);
      problems.push({ line: index + 1, found, detail: next ? `yerine ${next}` : "yerine ölçekteki bir adım seçilmeli" });
    }
    for (const [found, value, unit] of text.matchAll(SIZE_VALUE)) {
      if (toPx(value, unit) < MIN_PX) problems.push({ line: index + 1, found, detail: `en küçük yazı ${MIN_PX}px` });
      else if (css) problems.push({ line: index + 1, found, detail: "yerine var(--text-…) kullanılmalı" });
    }
    for (const [, value] of (CANVAS_FONT.exec(text)?.[1] ?? "").matchAll(CANVAS_SIZE)) {
      if (Number(value) < MIN_PX) problems.push({ line: index + 1, found: `font ${value}px`, detail: `en küçük yazı ${MIN_PX}px` });
    }
  });
  return problems;
}

function* sourceFiles(root, folder = "") {
  for (const entry of readdirSync(path.join(root, folder), { withFileTypes: true })) {
    const file = path.posix.join(folder, entry.name);
    if (entry.isDirectory()) {
      if (!EXCLUDED.includes(file)) yield* sourceFiles(root, file);
    } else if (/\.(tsx?|css)$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) {
      yield file;
    }
  }
}

export function checkTypeScale(root = SRC) {
  return [...sourceFiles(root)].flatMap((file) =>
    problemsIn(readFileSync(path.join(root, file), "utf8"), { css: file.endsWith(".css") }).map((problem) => ({ file, ...problem })),
  );
}

export function writeTypeScale(root = SRC) {
  return [...sourceFiles(root)].filter((file) => {
    const full = path.join(root, file);
    const before = readFileSync(full, "utf8");
    const after = rewrite(before);
    if (after !== before) writeFileSync(full, after);
    return after !== before;
  });
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const srcIndex = args.indexOf("--src");
  const root = srcIndex === -1 ? SRC : path.resolve(args[srcIndex + 1]);
  if (args.includes("--write")) {
    console.log(`[type-scale] ${writeTypeScale(root).length} dosya güncellendi.`);
  } else if (!args.includes("--check")) {
    console.error("Kullanım: node scripts/type-scale.mjs --check | --write [--src <klasör>]");
    process.exit(2);
  }
  const problems = checkTypeScale(root);
  for (const { file, line, found, detail } of problems) console.error(`${file}:${line}  ${found} — ${detail}`);
  if (problems.length > 0) {
    console.error(`\n[type-scale] ${problems.length} ölçek dışı yazı boyutu.`);
    process.exit(1);
  }
  console.log(`[type-scale] OK${EXCLUDED.length > 0 ? ` · henüz denetlenmeyen klasörler: ${EXCLUDED.join(", ")}` : ""}`);
}
