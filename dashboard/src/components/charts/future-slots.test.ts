import assert from "node:assert/strict";
import { test } from "node:test";
import { futureSlots } from "./future-slots.ts";

const at = (iso: string) => Date.parse(iso) / 1000;
const days = (slots: readonly number[]) => slots.map((slot) => new Date(slot * 1000).toISOString().slice(0, 10));

test("monthly slots from the 31st skip no month", () => {
  assert.deepEqual(days(futureSlots("monthly", at("2026-10-31T10:00:00Z"), 5)), ["2026-11-30", "2026-12-31", "2027-01-31", "2027-02-28", "2027-03-31"]);
});

test("daily slots skip weekends, weekly ones step seven days, all keep the bar's hour", () => {
  const friday = at("2026-11-20T18:00:00Z");
  assert.deepEqual(days(futureSlots("daily", friday, 3)), ["2026-11-23", "2026-11-24", "2026-11-25"]);
  assert.deepEqual(days(futureSlots("weekly", friday, 2)), ["2026-11-27", "2026-12-04"]);
  assert.ok(futureSlots("monthly", friday, 3).every((slot) => slot % 86_400 === friday % 86_400));
});

test("no slots on intraday charts or without bars", () => {
  assert.deepEqual(futureSlots("intraday", 1, 5), []);
  assert.deepEqual(futureSlots("daily", undefined, 5), []);
});
