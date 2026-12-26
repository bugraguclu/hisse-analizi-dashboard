/**
 * Anonymous device identity (no accounts), same contract as the web app: a random
 * secret of 43 base64url characters, sent in `X-Device-Key`. The server keeps only
 * its SHA-256, so a lost key cannot be recovered.
 *
 * Pure module: storage and randomness are passed in, `device.ts` supplies the native ones.
 */

const DEVICE_KEY_RE = /^[A-Za-z0-9_-]{43}$/;
const KEY_BYTES = 32;
const BASE64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";

export function isValidDeviceKey(value: unknown): value is string {
  return typeof value === "string" && DEVICE_KEY_RE.test(value);
}

/** Unpadded base64url (RFC 4648 §5). */
export function base64UrlEncode(bytes: Uint8Array): string {
  let out = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const left = Math.min(3, bytes.length - i);
    const chunk = (bytes[i] << 16) | ((bytes[i + 1] ?? 0) << 8) | (bytes[i + 2] ?? 0);
    for (let j = 0; j <= left; j += 1) out += BASE64URL[(chunk >> (18 - 6 * j)) & 63];
  }
  return out;
}

/** The 14 fully random bytes of a v4 UUID; bytes 6 and 8 carry the fixed version and variant bits. */
export function randomBytesFromUuid(uuid: string): number[] {
  const hex = uuid.replace(/-/g, "");
  if (!/^[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}$/i.test(hex)) throw new Error("Expected a v4 UUID");
  const bytes: number[] = [];
  for (let i = 0; i < 16; i += 1) {
    if (i !== 6 && i !== 8) bytes.push(Number.parseInt(hex.slice(i * 2, i * 2 + 2), 16));
  }
  return bytes;
}

/** 256 random bits taken from three v4 UUIDs. */
export function generateDeviceKey(uuidv4: () => string): string {
  const bytes = [uuidv4(), uuidv4(), uuidv4()].flatMap(randomBytesFromUuid);
  return base64UrlEncode(Uint8Array.from(bytes.slice(0, KEY_BYTES)));
}

export interface DeviceKeyStorage {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
}

/**
 * Returns a reader for the one stored key, created on first use. Concurrent callers share a
 * single read, so two first requests never create two devices. A storage failure rejects
 * (and is retried on the next call) instead of handing out a key that would be lost: alerts
 * and notes saved with it could never be reached again.
 */
export function createDeviceKeyReader(
  storage: DeviceKeyStorage,
  storageKey: string,
  uuidv4: () => string,
): () => Promise<string> {
  let pending: Promise<string> | null = null;

  const load = async () => {
    const stored = await storage.getItem(storageKey);
    if (isValidDeviceKey(stored)) return stored;
    const created = generateDeviceKey(uuidv4);
    await storage.setItem(storageKey, created);
    return created;
  };

  return () => {
    pending ??= load().catch((error: unknown) => {
      pending = null;
      throw error;
    });
    return pending;
  };
}
