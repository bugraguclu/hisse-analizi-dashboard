import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";

/** A rule stands between two rows, never after the last one (dashboard/AGENTS.md, Design). */
const ROOT = path.resolve(import.meta.dirname, "..");
const files = ["app", "components"].flatMap((dir) =>
  fs
    .readdirSync(path.join(ROOT, dir), { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".tsx"))
    .map((file) => path.join(dir, file)),
);

test("a row that draws a line below itself drops it when it is the last", () => {
  const problems = files.flatMap((file) =>
    fs
      .readFileSync(path.join(ROOT, file), "utf8")
      .split("\n")
      .flatMap((line, index, lines) => {
        if (!/borderBottomColor:/.test(line) || /tableHeader|const line =/.test(line)) return [];
        // The condition may sit a few lines further down in the same style array.
        return /last/i.test(lines.slice(index, index + 6).join("\n")) ? [] : [`${file}:${index + 1}`];
      }),
  );
  assert.deepEqual(problems, []);
});
