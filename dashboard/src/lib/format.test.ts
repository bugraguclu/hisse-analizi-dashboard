import assert from "node:assert/strict";
import { afterEach, describe, test } from "node:test";
import { formatRelativeDay, formatRelativeTime, setFormatLocale } from "./format.ts";

/** Istanbul wall-clock time → epoch ms. */
const at = (stamp: string) => Date.parse(`${stamp}:00+03:00`);
const relative = (value: string, now: string) => formatRelativeTime(at(value), at(now));
const relativeDay = (value: string, now: string) => formatRelativeDay(at(value), at(now));

afterEach(() => setFormatLocale("tr"));

describe("formatRelativeTime", () => {
  test("minutes and hours", () => {
    assert.equal(relative("2026-12-26T14:00", "2026-12-26T14:20"), "20 dakika önce");
    assert.equal(relative("2026-12-26T11:00", "2026-12-26T14:00"), "3 saat önce");
    assert.equal(relative("2026-12-25T20:00", "2026-12-26T10:00"), "14 saat önce");
  });

  test("a time from today never reads as yesterday", () => {
    assert.equal(relative("2026-12-26T00:30", "2026-12-26T23:30"), "23 saat önce");
  });

  test("day words follow Istanbul calendar days", () => {
    assert.equal(relative("2026-12-25T10:00", "2026-12-26T14:00"), "dün");
    assert.equal(relative("2026-12-24T23:00", "2026-12-26T10:00"), "evvelsi gün");
    assert.equal(relative("2026-12-28T00:00", "2026-12-26T14:00"), "öbür gün");
    assert.equal(relative("2026-12-16T18:00", "2026-12-26T10:00"), "10 gün önce");
  });

  test("months and years are counted, not named", () => {
    assert.equal(relative("2026-12-01T10:00", "2026-12-28T10:00"), "1 ay önce");
    assert.equal(relative("2026-01-20T10:00", "2026-12-26T10:00"), "11 ay önce");
    assert.equal(relative("2025-12-30T10:00", "2026-12-26T10:00"), "11 ay önce");
    assert.equal(relative("2025-12-20T10:00", "2026-12-26T10:00"), "1 yıl önce");
    assert.equal(relative("2027-03-11T10:00", "2026-12-26T10:00"), "2 ay sonra");
    setFormatLocale("en");
    assert.equal(relative("2026-01-20T10:00", "2026-12-26T10:00"), "11 months ago");
    setFormatLocale("fr");
    assert.equal(relative("2026-01-20T10:00", "2026-12-26T10:00"), "il y a 11 mois");
  });
});

describe("formatRelativeDay", () => {
  test("a date without a clock time is compared by calendar day", () => {
    assert.equal(relativeDay("2026-12-26T00:00", "2026-12-26T14:00"), "bugün");
    assert.equal(relativeDay("2026-12-27T00:00", "2026-12-26T14:00"), "yarın");
    assert.equal(relativeDay("2026-12-25T00:00", "2026-12-26T01:00"), "dün");
    assert.equal(relativeDay("2026-12-31T00:00", "2026-12-26T14:00"), "5 gün sonra");
    assert.equal(relativeDay("2027-03-11T00:00", "2026-12-26T14:00"), "2 ay sonra");
    assert.equal(formatRelativeDay(null), "—");
  });
});
