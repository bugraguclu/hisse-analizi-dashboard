import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { askAgain } from "./ask-again.ts";
import { motionCss, motionDuration } from "./motion.ts";
import { NOTICE, TYPING, WAIT } from "./timing.ts";

const SRC = path.resolve(import.meta.dirname, "..");
const files = fs
  .readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .filter((file) => /\.tsx?$/.test(file) && !file.endsWith(".test.ts"));
const read = (file: string) => fs.readFileSync(path.join(SRC, file), "utf8");

describe("timing standard", () => {
  it("keeps the order the research gives", () => {
    assert.ok(motionDuration.press <= 150);
    assert.ok(motionDuration.reveal <= 400, "an entrance over 400 ms feels slow");
    assert.ok(WAIT.indicator >= 200 && WAIT.indicator < 1_000);
    assert.ok(WAIT.slow < WAIT.long && WAIT.long <= 10_000);
    assert.ok(TYPING.localFilter < TYPING.search && TYPING.search > 240, "longer than one keystroke");
    assert.ok(NOTICE.copied < NOTICE.info && NOTICE.info < NOTICE.error && NOTICE.error < NOTICE.action);
    assert.equal(motionCss["--wait-indicator"], `${WAIT.indicator}ms`);
  });

  it("toasts go through lib/toast.ts, so they stay long enough to read", () => {
    const direct = files.filter((file) => /from "sonner"/.test(read(file)));
    assert.deepEqual(direct.sort(), ["components/ui/sonner.tsx", "lib/toast.ts"]);
  });

  it("no toast sets its own number of milliseconds", () => {
    const own = files.filter((file) => /toast[^;]*duration: *[\d_]+/.test(read(file)));
    assert.deepEqual(own, []);
  });
});

describe("askAgain", () => {
  const query = (refreshing: boolean, dataUpdateCount: number) => ({
    state: { data: { meta: { refreshing } }, dataUpdateCount },
  });

  it("keeps the usual interval for a finished answer", () => {
    assert.equal(askAgain()(query(false, 1)), false);
    assert.equal(askAgain(60_000)(query(false, 1)), 60_000);
    assert.equal(askAgain(60_000)({ state: { data: undefined, dataUpdateCount: 0 } }), 60_000);
    assert.equal(askAgain()({ state: { data: { meta: null }, dataUpdateCount: 1 } }), false);
  });

  it("asks again soon, a few times, then stops", () => {
    const q = query(true, 40);
    const interval = askAgain();
    const asked = [];
    for (; interval(q) !== false; q.state.dataUpdateCount += 1) asked.push(interval(q));
    assert.deepEqual(asked, Array(5).fill(WAIT.askAgain));
  });

  it("starts over after a finished answer", () => {
    const q = query(true, 1);
    const interval = askAgain();
    interval(q);
    q.state = { data: { meta: { refreshing: false } }, dataUpdateCount: 9 };
    interval(q);
    q.state = { data: { meta: { refreshing: true } }, dataUpdateCount: 20 };
    assert.equal(interval(q), WAIT.askAgain);
  });
});
