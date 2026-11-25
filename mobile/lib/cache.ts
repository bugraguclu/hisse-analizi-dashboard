/**
 * Lightweight, corruption-tolerant snapshot cache backed by AsyncStorage (or an
 * injected store in unit tests). Each entry carries an explicit `savedAt` ISO
 * timestamp so stale fallback banners always show when the cached record was saved.
 */

export interface CacheEntry<T> {
  savedAt: string;
  data: T;
}

export interface KeyValueStore {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem(key: string): Promise<void>;
}

const CACHE_PREFIX = "hisse_analizi_cache_v1:";

let defaultStorePromise: Promise<KeyValueStore> | null = null;

async function resolveDefaultStore(): Promise<KeyValueStore> {
  if (!defaultStorePromise) {
    defaultStorePromise = import("@react-native-async-storage/async-storage")
      .then((mod) => mod.default as KeyValueStore)
      .catch(() => {
        const mem = new Map<string, string>();
        return {
          async getItem(key: string) {
            return mem.get(key) ?? null;
          },
          async setItem(key: string, value: string) {
            mem.set(key, value);
          },
          async removeItem(key: string) {
            mem.delete(key);
          },
        };
      });
  }
  return defaultStorePromise;
}

/** Index key written by older builds (which capped the cache at 48 entries); removed once. */
const LEGACY_INDEX_KEY = `${CACHE_PREFIX}__index`;

/**
 * Every snapshot is kept on the device with no entry cap: one key per ticker/period,
 * and a newer write to the same key simply replaces the older one.
 */
export function createSnapshotCache(store?: KeyValueStore) {
  const getStore = async () => store ?? resolveDefaultStore();
  let legacyCleanup: Promise<void> | null = null;
  const dropLegacyIndex = () => {
    legacyCleanup ??= getStore()
      .then((kv) => kv.removeItem(LEGACY_INDEX_KEY))
      .catch(() => {
        // Best effort; a leftover index key is harmless.
      });
    return legacyCleanup;
  };

  return {
    async read<T>(key: string): Promise<CacheEntry<T> | null> {
      try {
        const kv = await getStore();
        const raw = await kv.getItem(`${CACHE_PREFIX}${key}`);
        if (!raw) return null;
        const parsed = JSON.parse(raw) as unknown;
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
        const record = parsed as Record<string, unknown>;
        if (typeof record.savedAt !== "string" || !("data" in record)) return null;
        return { savedAt: record.savedAt, data: record.data as T };
      } catch {
        return null;
      }
    },

    async write<T>(key: string, data: T, savedAt = new Date().toISOString()): Promise<CacheEntry<T>> {
      const entry: CacheEntry<T> = { savedAt, data };
      try {
        const kv = await getStore();
        await kv.setItem(`${CACHE_PREFIX}${key}`, JSON.stringify(entry));
        await dropLegacyIndex();
      } catch {
        // Storage quota / availability failures never block live UI rendering.
      }
      return entry;
    },

    async clear(key: string): Promise<void> {
      try {
        const kv = await getStore();
        await kv.removeItem(`${CACHE_PREFIX}${key}`);
      } catch {
        // Ignore cleanup failures.
      }
    },
  };
}

export const snapshotCache = createSnapshotCache();
