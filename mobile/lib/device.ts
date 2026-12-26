import AsyncStorage from "@react-native-async-storage/async-storage";
import { uuid } from "expo";
import { requestJson, type JsonRequestOptions } from "./api";
import { createDeviceKeyReader } from "./deviceKey";

/** Kept apart from the app state blob so resetting settings never loses alerts and notes. */
const DEVICE_KEY_STORAGE_KEY = "hisse_analizi_device_key_v1";

/** This installation's key for `/me/...`; created on first use. */
export const getDeviceKey = createDeviceKeyReader(AsyncStorage, DEVICE_KEY_STORAGE_KEY, () => uuid.v4());

/** Identifies one write: reuse the same key when retrying that write, never for another one. */
export function newIdempotencyKey(): string {
  return `ios-${uuid.v4()}`;
}

export interface DeviceRequestOptions extends JsonRequestOptions {
  /** Pass the original key when retrying a write; a new one is made otherwise. */
  idempotencyKey?: string;
}

/** `requestJson` for the anonymous-device API (`/me/alerts`, `/me/notes`, ...). */
export async function deviceRequest<T>(path: string, options: DeviceRequestOptions = {}): Promise<T> {
  const { idempotencyKey, headers, ...rest } = options;
  const isWrite = (rest.method ?? "GET") !== "GET";
  return requestJson<T>(path, {
    ...rest,
    headers: {
      ...headers,
      "X-Device-Key": await getDeviceKey(),
      ...(isWrite ? { "Idempotency-Key": idempotencyKey ?? newIdempotencyKey() } : null),
    },
  });
}
