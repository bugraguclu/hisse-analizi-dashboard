import assert from "node:assert/strict";
import { randomBytes, randomUUID } from "node:crypto";
import { describe, it } from "node:test";
import {
  base64UrlEncode,
  createDeviceKeyReader,
  generateDeviceKey,
  isValidDeviceKey,
  randomBytesFromUuid,
} from "./deviceKey.ts";

function memoryStorage(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial));
  let writes = 0;
  return {
    values,
    writes: () => writes,
    async getItem(key: string) {
      return values.get(key) ?? null;
    },
    async setItem(key: string, value: string) {
      writes += 1;
      values.set(key, value);
    },
  };
}

describe("device key", () => {
  it("encodes like the standard base64url encoder at every length", () => {
    for (let length = 0; length <= 40; length += 1) {
      const bytes = randomBytes(length);
      assert.equal(base64UrlEncode(bytes), bytes.toString("base64url"));
    }
    assert.equal(base64UrlEncode(Uint8Array.from([255, 255, 254])), "___-");
  });

  it("drops the UUID bytes with fixed bits and refuses anything that is not v4", () => {
    assert.deepEqual(
      randomBytesFromUuid("00010203-0405-4607-8809-0A0B0C0D0E0F"),
      [0, 1, 2, 3, 4, 5, 7, 9, 10, 11, 12, 13, 14, 15],
    );
    assert.throws(() => randomBytesFromUuid("00010203-0405-1607-8809-0a0b0c0d0e0f"));
    assert.throws(() => randomBytesFromUuid(""));
  });

  it("generates distinct keys in the format the server accepts", () => {
    const keys = new Set(Array.from({ length: 200 }, () => generateDeviceKey(randomUUID)));
    assert.equal(keys.size, 200);
    for (const key of keys) assert.match(key, /^[A-Za-z0-9_-]{43}$/);
  });

  it("creates the key once for concurrent first callers and keeps it afterwards", async () => {
    const storage = memoryStorage();
    const read = createDeviceKeyReader(storage, "k", randomUUID);
    const keys = await Promise.all([read(), read(), read()]);
    assert.equal(new Set(keys).size, 1);
    assert.equal(storage.writes(), 1);
    assert.equal(storage.values.get("k"), keys[0]);
    assert.equal(await createDeviceKeyReader(storage, "k", randomUUID)(), keys[0]);
    assert.equal(storage.writes(), 1);
  });

  it("replaces a corrupted stored value", async () => {
    const storage = memoryStorage({ k: "bozuk" });
    const key = await createDeviceKeyReader(storage, "k", randomUUID)();
    assert.ok(isValidDeviceKey(key));
    assert.equal(storage.values.get("k"), key);
  });

  it("rejects when the key cannot be read or kept, then retries", async () => {
    const storage = memoryStorage();
    let failing = true;
    const read = createDeviceKeyReader(
      {
        getItem: storage.getItem,
        async setItem(key, value) {
          if (failing) throw new Error("disk full");
          await storage.setItem(key, value);
        },
      },
      "k",
      randomUUID,
    );
    await assert.rejects(read(), /disk full/);
    failing = false;
    assert.equal(await read(), storage.values.get("k"));
  });
});
