import assert from "node:assert/strict";
import { describe, test as it } from "node:test";
import { localDay, nextVisitState, randomVisitorId, trackingAllowed } from "./usage-beacon.ts";

const ID_A = "a".repeat(32);
const ID_B = "b".repeat(32);

describe("nextVisitState", () => {
  it("starts a first-time visitor", () => {
    assert.deepEqual(nextVisitState(null, "2026-12-09", () => ID_A), { day: "2026-12-09", visitor: ID_A, returning: false });
  });

  it("keeps the same id within a day", () => {
    const stored = JSON.stringify({ day: "2026-12-09", visitor: ID_A, returning: false });
    assert.equal(nextVisitState(stored, "2026-12-09", () => ID_B).visitor, ID_A);
  });

  it("makes a new id on a new day and marks the visitor as returning", () => {
    const stored = JSON.stringify({ day: "2026-12-08", visitor: ID_A, returning: false });
    assert.deepEqual(nextVisitState(stored, "2026-12-09", () => ID_B), { day: "2026-12-09", visitor: ID_B, returning: true });
  });

  it("treats a corrupt entry as a first visit", () => {
    assert.equal(nextVisitState("{nope", "2026-12-09", () => ID_A).returning, false);
    assert.equal(nextVisitState(JSON.stringify({ day: "2026-12-09", visitor: "x" }), "2026-12-09", () => ID_A).visitor, ID_A);
  });
});

describe("helpers", () => {
  it("formats the local day and makes 32-hex ids", () => {
    assert.equal(localDay(new Date(2026, 0, 5, 23, 59)), "2026-01-05");
    assert.match(randomVisitorId(), /^[0-9a-f]{32}$/);
  });

  it("respects privacy signals and automation", () => {
    const nav = (extra: object) => ({ doNotTrack: null, webdriver: false, ...extra }) as unknown as Navigator;
    assert.equal(trackingAllowed(nav({})), true);
    assert.equal(trackingAllowed(nav({ globalPrivacyControl: true })), false);
    assert.equal(trackingAllowed(nav({ doNotTrack: "1" })), false);
    assert.equal(trackingAllowed(nav({ webdriver: true })), false);
    assert.equal(trackingAllowed(undefined), false);
  });
});
