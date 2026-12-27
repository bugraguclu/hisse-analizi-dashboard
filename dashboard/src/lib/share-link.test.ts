import assert from "node:assert/strict";
import { test } from "node:test";
import { shareLink } from "./share-link.ts";

const LINK = { title: "THYAO", url: "https://example.com/hisse/THYAO" };

function rejects(name: string) {
  return () => Promise.reject(new DOMException("no", name));
}

test("uses the share sheet when there is one, and copies otherwise", async () => {
  const copied: string[] = [];
  const copy = async (text: string) => void copied.push(text);
  assert.equal(await shareLink(LINK, { share: async () => {}, copy }), "shared");
  assert.deepEqual(copied, []);
  assert.equal(await shareLink(LINK, { copy }), "copied");
  assert.deepEqual(copied, [LINK.url]);
});

test("closing the sheet does nothing; a sheet that cannot open falls back to copying", async () => {
  const copied: string[] = [];
  const copy = async (text: string) => void copied.push(text);
  assert.equal(await shareLink(LINK, { share: rejects("AbortError"), copy }), "dismissed");
  assert.equal(await shareLink(LINK, { share: rejects("InvalidStateError"), copy }), "dismissed");
  assert.deepEqual(copied, []);
  assert.equal(await shareLink(LINK, { share: rejects("NotAllowedError"), copy }), "copied");
});

test("reports a refused or missing clipboard as a failure", async () => {
  assert.equal(await shareLink(LINK, { copy: rejects("NotAllowedError") }), "failed");
  assert.equal(await shareLink(LINK, {}), "failed");
});
