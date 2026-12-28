import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

/**
 * One look for the whole app: fields, floating surfaces, dialogs, focus rings, row highlights and
 * motion each come from one place. These patterns are how a second version of one of them starts.
 */
const SRC = path.resolve(import.meta.dirname, "../..");

const RULES: { pattern: RegExp; instead: string; allowed?: string[] }[] = [
  { pattern: /border-input/, instead: "Input, Select, Textarea, SearchField or fieldClass() (ui/input.tsx)", allowed: ["components/ui/input.tsx"] },
  { pattern: /focus-visible:ring-/, instead: "the focus ring every element has, or a focus-… class that places it (globals.css)", allowed: ["components/widgets/WidgetFrame.tsx"] },
  { pattern: /focus(-visible|-within)?:(after:|before:)?-?outline|\boutline-(ring|offset)|-outline-offset/, instead: "the focus ring every element has, or a focus-… class that places it (globals.css)" },
  { pattern: /type="checkbox"/, instead: "Checkbox (ui/input.tsx)", allowed: ["components/ui/input.tsx", "components/ui/filter-bar.tsx"] },
  { pattern: /<(Popover|Menu)\.Popup/, instead: "MotionPopoverPopup or MotionMenuPopup (ui/motion-surface.tsx)", allowed: ["components/ui/motion-surface.tsx"] },
  { pattern: /bg-black\/|backdrop:/, instead: "dialog-backdrop (globals.css); a native <dialog> has it already" },
  { pattern: /shadow-(\[var\(--shadow|(xs|sm|md|lg|xl|2xl)\b)/, instead: "popover-surface or dialog-surface (globals.css)" },
  { pattern: /close-icon-btn/, instead: 'variant "close" (ui/button.tsx)', allowed: ["components/ui/button.tsx"] },
  { pattern: /hover:bg-(muted|surface)\/|hover:bg-surface\b/, instead: "hover:bg-row-hover, or hover:bg-muted inside a popup" },
  { pattern: /rounded-\[(?![12]px\])/, instead: "rounded-sm (tags), -md (controls), -lg (popups), -2xl (cards, dialogs)" },
  { pattern: /\bduration-|\bease-|\banimate-/, instead: "the motion-* classes (globals.css) and tokens (lib/motion.ts)" },
  { pattern: /transition-transform|transition-all/, instead: "motion-turn (globals.css)" },
  // Hairlines: a rule stands between two items (AGENTS.md, Design).
  { pattern: /divide-y[^"`]*(?<![\w:-])border-[ytb](?![\w-])|(?<![\w:-])border-[ytb](?![\w-])[^"`]*divide-y/, instead: "divide-y alone: no line before the first row or after the last" },
  { pattern: /<(h[1-6]|Dialog\.Title)\b[^>]*(?<![\w:-])border-b(?![\w-])/, instead: "no line under a heading; a body that scrolls gets scroll-edge (globals.css)" },
  { pattern: /<(tr|li)\b[^>]*\bkey=[^>]*(?<![\w:-])border-b(?![\w-])(?![^"`]*last:border)/, instead: "last:border-b-0 on the row" },
  {
    pattern: /(?<![\w:-])border-[ytb] [^"`]*\bbg-(muted|warn|surface)\b/,
    instead: "the tint alone: a band needs no line beside it",
    // The line under a table's column names stays.
    allowed: ["components/discovery/DiscoveryStockTable.tsx", "components/events/EventContent.tsx"],
  },
  { pattern: /transition-colors[^"`]*motion-press|motion-press[^"`]*transition-colors/, instead: "motion-press(-subtle) alone: it moves the colours too" },
];

const files = fs
  .readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .map((file) => file.split(path.sep).join("/"))
  .filter((file) => file.endsWith(".tsx") && file !== "app/global-error.tsx");

const withoutComments = (source: string) =>
  source.replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, "")).replace(/^\s*\/\/.*$/gm, "");

describe("shared design", () => {
  for (const { pattern, instead, allowed = [] } of RULES) {
    it(`${pattern.source} → ${instead}`, () => {
      const found = files
        .filter((file) => !allowed.includes(file))
        .flatMap((file) =>
          withoutComments(fs.readFileSync(path.join(SRC, file), "utf8"))
            .split("\n")
            .flatMap((line, index) => (pattern.test(line) ? [`${file}:${index + 1}`] : [])),
        );
      assert.deepEqual(found, []);
    });
  }
});
