import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { changeFromMeeting, heldAtMeeting } from "./meetings.ts";

const change = (date: string) => ({ date, rate: 39.5, previous: 40.5, change_bp: -100 });

describe("what the last MPC meeting did", () => {
  test("a change effective the next business day belongs to the meeting", () => {
    // Thursday decision, Friday effective.
    assert.equal(changeFromMeeting([change("2026-10-22"), change("2026-11-20")], "2026-11-19")?.date, "2026-11-20");
    assert.equal(heldAtMeeting([change("2026-11-20")], "2026-11-19", "2026-11-25"), false);
  });

  test("no hold is claimed before the CBRT table could list the change", () => {
    const earlier = [change("2026-10-23")];
    assert.equal(heldAtMeeting(earlier, "2026-11-19", "2026-11-19"), false, "decision day");
    assert.equal(heldAtMeeting(earlier, "2026-11-19", "2026-11-20"), false, "effective day");
    assert.equal(heldAtMeeting(earlier, "2026-11-19", "2026-11-21"), true);
    assert.equal(heldAtMeeting(earlier, "2026-11-20", "2026-11-23"), false, "a Friday decision is effective on Monday");
    assert.equal(heldAtMeeting(earlier, "2026-11-20", "2026-11-24"), true);
  });

  test("nothing is claimed without the table or the date", () => {
    assert.equal(heldAtMeeting(undefined, "2026-11-19", "2026-12-01"), false);
    assert.equal(heldAtMeeting([], undefined, "2026-12-01"), false);
    assert.equal(heldAtMeeting([], "2026-11-19", null), false);
  });
});
