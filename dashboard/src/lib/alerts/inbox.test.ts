import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { isUnseen, nextSeenMark, toAnnounce, unseenCount } from "./inbox.ts";
import type { AlertDelivery } from "./model.ts";

const at = (minute: number) => `2026-12-24T14:${String(minute).padStart(2, "0")}:00+03:00`;
const delivery = (id: string, minute: number, extra: Partial<AlertDelivery> = {}): AlertDelivery => ({
  id, rule_id: null, kind: "price_above", ticker: "THYAO", title: id, body: "", url: "/hisse/THYAO",
  status: "sent", sent_count: 1, created_at: at(minute), sent_at: null, ...extra,
});

describe("fired alerts the user has not seen", () => {
  test("counts what came after the last visit, without test notifications", () => {
    const list = [delivery("c", 30), delivery("t", 25, { kind: "test" }), delivery("b", 20), delivery("a", 10)];
    assert.equal(unseenCount(list, at(15)), 2);
    assert.equal(unseenCount(list, null), 3, "nothing seen yet");
    assert.equal(isUnseen(list[3], at(10)), false, "the mark itself is seen");
  });

  test("the marks compare as moments, not as text", () => {
    assert.equal(isUnseen(delivery("a", 10), "2026-12-24T11:10:00Z"), false);
  });

  test("the mark only moves forward", () => {
    const list = [delivery("b", 20), delivery("a", 10)];
    assert.equal(nextSeenMark(list, at(15)), at(20));
    assert.equal(nextSeenMark(list, at(20)), null);
    assert.equal(nextSeenMark([], null), null);
  });

  test("the page announces only fresh alerts that got no notification", () => {
    const now = Date.parse(at(31));
    const list = [
      delivery("no-permission", 30, { status: "skipped" }),
      delivery("refused", 30, { status: "failed" }),
      delivery("notified", 30),
      delivery("known", 30, { status: "skipped" }),
      delivery("old", 5, { status: "skipped" }),
      delivery("test", 30, { status: "failed", kind: "test" }),
    ];
    assert.deepEqual(toAnnounce(list, new Set(["known"]), now).map(({ id }) => id), ["no-permission", "refused"]);
  });
});
