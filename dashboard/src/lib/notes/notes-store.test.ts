import assert from "node:assert/strict";
import { beforeEach, describe, test } from "node:test";
import "../testing/alias-hooks.ts";
import { createMemoryStorage } from "../local-store/storage.ts";
import { NOTES_STORAGE_KEY, type ServerNote } from "./notes-cache.ts";

const T = "2026-11-23T10:00:00.000Z";
const storage = createMemoryStorage();
const localStorage = Object.assign(storage, { key: (index: number) => storage.keys()[index] ?? null });
(globalThis as { window?: unknown }).window = Object.assign(new EventTarget(), { localStorage });
// An open channel would keep the test process running.
(globalThis as { BroadcastChannel?: unknown }).BroadcastChannel = undefined;

const { adoptServerNote, applyNoteResults, getNotesSnapshot, reconcileWithServer, saveNote } = await import("./notes-store.ts");
const { flushOutbox, listOutbox, resolveOutboxEntry, subscribeOutbox } = await import("../offline-outbox/runtime.ts");

// What OutboxManager does on the site.
subscribeOutbox((message) => {
  if (message.type === "applied") void listOutbox().then((remaining) => applyNoteResults(message.applied, remaining));
});

/** PUT /me/notes/{ticker} as in routers_me.py; `gate` holds the answers back. */
let notes = new Map<string, ServerNote>();
let requests: Array<{ text: string; base: number | null; status: number }> = [];
let gate: Promise<void> = Promise.resolve();
globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
  const ticker = String(input).split("/").pop()!;
  const body = JSON.parse(String(init!.body)) as { text: string; base_version: number | null };
  await gate;
  const current = notes.get(ticker) ?? null;
  const stale = body.base_version !== (current?.version ?? null);
  const status = stale ? 409 : 200;
  requests.push({ text: body.text, base: body.base_version, status });
  if (stale) return Response.json({ detail: "Değişti", code: "version_conflict", current }, { status });
  const saved = { ticker, text: body.text, version: (current?.version ?? 0) + 1, updated_at: T };
  notes.set(ticker, saved);
  return Response.json(saved);
}) as typeof fetch;

async function settled() {
  for (let run = 0; run < 5; run += 1) await flushOutbox();
  await new Promise((resolve) => setTimeout(resolve, 5));
}

beforeEach(() => {
  storage.removeItem(NOTES_STORAGE_KEY);
  notes = new Map();
  requests = [];
  gate = Promise.resolve();
});

describe("saving a note while an earlier save is under way", () => {
  test("the new text is queued at once, even when the first request is never answered", async () => {
    let answer = () => {};
    gate = new Promise<void>((resolve) => (answer = resolve));
    await saveNote("THYAO", "eski");
    await new Promise((resolve) => setTimeout(resolve, 5));
    await saveNote("THYAO", "yeni"); // would hang here if it waited for the request
    assert.deepEqual((await listOutbox()).map((entry) => entry.payload?.text), ["eski", "yeni"]);

    // A server list from before must not replace text that is still queued.
    await reconcileWithServer([{ ticker: "THYAO", text: "eski", version: 1, updated_at: T }], await listOutbox());
    assert.equal(getNotesSnapshot().THYAO.text, "yeni");

    answer();
    await settled();
    assert.deepEqual(requests, [
      { text: "eski", base: null, status: 200 },
      { text: "yeni", base: 1, status: 200 },
    ]);
    assert.deepEqual([getNotesSnapshot().THYAO.text, getNotesSnapshot().THYAO.version], ["yeni", 2]);
  });
});

test("a note deleted on another device can be written afresh", async () => {
  await saveNote("GARAN", "ilk");
  await settled();
  notes.delete("GARAN");
  await reconcileWithServer([], []);
  assert.equal(getNotesSnapshot().GARAN, undefined);
  await saveNote("GARAN", "yeniden");
  await settled();
  assert.deepEqual(requests.map((request) => [request.base, request.status]), [[null, 200], [null, 200]]);
});

test("a note deleted elsewhere can be written afresh after another tab removed the local copy", async () => {
  await saveNote("ASELS", "ilk");
  await settled();
  notes.delete("ASELS");
  storage.removeItem(NOTES_STORAGE_KEY);
  await reconcileWithServer([], []);
  await saveNote("ASELS", "yeniden");
  await settled();
  assert.deepEqual(requests.map((request) => [request.base, request.status]), [[null, 200], [null, 200]]);
});

test("after taking the server's copy the next save is based on that copy, even with a lower version", async () => {
  await saveNote("SISE", "bir");
  await settled();
  await saveNote("SISE", "iki");
  await settled();
  // Deleted and written anew on another device: the version starts over.
  const theirs = { ticker: "SISE", text: "onlarınki", version: 1, updated_at: T };
  notes.set("SISE", theirs);
  await saveNote("SISE", "üç");
  await settled();
  const [conflict] = await listOutbox();
  assert.equal(conflict.status, "conflict");
  await resolveOutboxEntry(conflict.id, "use-server");
  adoptServerNote("SISE", { ...theirs });
  await saveNote("SISE", "dört");
  await settled();
  assert.deepEqual(requests.at(-1), { text: "dört", base: 1, status: 200 });
});
