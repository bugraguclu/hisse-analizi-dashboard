import assert from "node:assert/strict";
import test from "node:test";
import type { OutboxEntry } from "../offline-outbox/core.ts";
import type { AlertRule } from "./model.ts";
import { applyAlertResults, overlayAlerts } from "./overlay.ts";

const rule = (id: string, threshold: number, version = 1) =>
  ({ id, ticker: "THYAO", kind: "price_above", threshold, enabled: true, version, created_at: "2026-11-23T10:00:00Z" }) as unknown as AlertRule;
const entry = (kind: string, target: string, entity = `alert:${target}`) => ({ id: `ob-${target}`, entity, kind, target, status: "pending", seq: 1 }) as unknown as OutboxEntry;
const answer = (value: AlertRule) => value as unknown as Record<string, unknown>;

test("a synced alert stays in the list after it leaves the queue", () => {
  const server = applyAlertResults([], [{ entry: entry("alert.create", "a"), data: answer(rule("a", 350)) }]);
  assert.deepEqual(overlayAlerts(server, [], "").map((item) => [item.id, item.sync]), [["a", "synced"]]);
});

test("an update replaces the rule and a delete removes it", () => {
  const updated = applyAlertResults([rule("a", 350), rule("b", 10)], [{ entry: entry("alert.update", "a"), data: answer(rule("a", 400, 2)) }]);
  assert.deepEqual(updated.map((item) => [item.id, item.threshold]), [["a", 400], ["b", 10]]);
  assert.deepEqual(applyAlertResults(updated, [{ entry: entry("alert.delete", "a"), data: null }]).map((item) => item.id), ["b"]);
});

test("notes and answers without a rule leave the list alone", () => {
  const list = [rule("a", 350)];
  assert.deepEqual(applyAlertResults(list, [{ entry: entry("note.put", "a", "note:a"), data: { id: "a" } }, { entry: entry("alert.update", "a"), data: null }]), list);
});
