/**
 * Web Push in the browser: capability checks, permission and the subscription
 * registered with the API under the device key.
 */

import type { Locale } from "@/lib/i18n";
import type { AlertDelivery } from "@/lib/alerts/model";
import { deviceRequest } from "@/lib/device/device-api";
import { createBrowserStorage } from "@/lib/local-store/storage";
import { activeRegistration, serviceWorkerEnabled } from "./registration";

export interface PushConfig {
  enabled: boolean;
  vapid_public_key: string | null;
  price_delay_minutes: number;
}

export type PushSupport =
  | { supported: true; ios: boolean; standalone: boolean }
  | { supported: false; reason: "no-service-worker" | "development" | "no-push" | "ios-needs-install"; ios: boolean; standalone: boolean };

export function isIosDevice(): boolean {
  if (typeof navigator === "undefined") return false;
  // iPadOS 13+ reports itself as a Mac; touch points give it away.
  return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

export function isStandaloneDisplay(): boolean {
  if (typeof window === "undefined") return false;
  const nav = navigator as Navigator & { standalone?: boolean };
  return window.matchMedia?.("(display-mode: standalone)").matches === true || nav.standalone === true;
}

export function pushSupport(): PushSupport {
  const ios = isIosDevice();
  const standalone = isStandaloneDisplay();
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) return { supported: false, reason: "no-service-worker", ios, standalone };
  if (!serviceWorkerEnabled()) return { supported: false, reason: "development", ios, standalone };
  // iOS/iPadOS expose PushManager only to sites opened from the home screen (16.4+).
  if (!("PushManager" in window) || !("Notification" in window)) {
    return { supported: false, reason: ios && !standalone ? "ios-needs-install" : "no-push", ios, standalone };
  }
  return { supported: true, ios, standalone };
}

export function notificationPermission(): NotificationPermission | "unsupported" {
  return typeof Notification === "undefined" ? "unsupported" : Notification.permission;
}

export function urlBase64ToUint8Array(base64: string): Uint8Array<ArrayBuffer> {
  const padded = (base64 + "=".repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
  return out;
}

export function fetchPushConfig(): Promise<PushConfig> {
  return deviceRequest<PushConfig>("/push/config");
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  const registration = await activeRegistration();
  return registration ? registration.pushManager.getSubscription() : null;
}

function subscriptionBody(subscription: PushSubscription, locale: Locale) {
  const json = subscription.toJSON();
  return { endpoint: json.endpoint, keys: { p256dh: json.keys?.p256dh ?? "", auth: json.keys?.auth ?? "" }, locale };
}

function sameKey(subscription: PushSubscription, vapidKey: Uint8Array): boolean {
  const current = subscription.options.applicationServerKey;
  if (!current) return false;
  const bytes = new Uint8Array(current);
  return bytes.length === vapidKey.length && bytes.every((value, index) => value === vapidKey[index]);
}

async function register(subscription: PushSubscription, deviceKey: string, locale: Locale): Promise<void> {
  await deviceRequest("/me/push/subscription", { method: "PUT", deviceKey, body: subscriptionBody(subscription, locale) });
  writeSyncMark({ endpoint: subscription.endpoint, deviceKey, locale, at: Date.now() });
}

/** The working subscription for the server's current key, made again if it is missing or belongs to an old key. */
async function subscribeWith(registration: ServiceWorkerRegistration, vapidPublicKey: string): Promise<PushSubscription> {
  const vapidKey = urlBase64ToUint8Array(vapidPublicKey);
  const existing = await registration.pushManager.getSubscription();
  if (existing && sameKey(existing, vapidKey)) return existing;
  // Server keys were rotated: the old subscription can never receive our pushes.
  await existing?.unsubscribe().catch(() => false);
  return registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: vapidKey });
}

/** Last registration with the API. Its presence also says that the user turned notifications on here. */
const SYNC_MARK_KEY = "hisse.push.sync.v1";
const SYNC_EVERY_MS = 24 * 60 * 60_000;

interface SyncMark {
  endpoint: string;
  deviceKey: string;
  locale: Locale;
  at: number;
}

function readSyncMark(): SyncMark | null {
  try {
    const raw = createBrowserStorage()?.getItem(SYNC_MARK_KEY);
    return raw ? (JSON.parse(raw) as SyncMark) : null;
  } catch {
    return null;
  }
}

function writeSyncMark(mark: SyncMark | null): void {
  try {
    if (mark) createBrowserStorage()?.setItem(SYNC_MARK_KEY, JSON.stringify(mark));
    else createBrowserStorage()?.removeItem(SYNC_MARK_KEY);
  } catch {
    // Without storage the subscription is simply registered again on the next visit.
  }
}

/** Must run from a user gesture (permission prompt). Returns the permission outcome. */
export async function enablePush(deviceKey: string, locale: Locale): Promise<NotificationPermission> {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return permission;
  const config = await fetchPushConfig();
  if (!config.enabled || !config.vapid_public_key) throw new Error("push-disabled");
  const registration = await activeRegistration();
  if (!registration) throw new Error("no-service-worker");
  await register(await subscribeWith(registration, config.vapid_public_key), deviceKey, locale);
  return permission;
}

export async function disablePush(deviceKey: string): Promise<void> {
  writeSyncMark(null);
  const subscription = await currentSubscription();
  if (!subscription) return;
  const endpoint = subscription.endpoint;
  await subscription.unsubscribe().catch(() => false);
  await deviceRequest("/me/push/subscription", { method: "DELETE", deviceKey, body: { endpoint } }).catch(() => undefined);
}

/**
 * Keeps notifications working without the user noticing: registers this browser's subscription
 * again after a language change, a restored backup (another device key) or once a day, and
 * replaces one the browser dropped or that belongs to an old server key. Never asks for
 * permission. Returns whether notifications are on.
 */
export async function syncPush(deviceKey: string, locale: Locale): Promise<boolean> {
  if (!pushSupport().supported || notificationPermission() !== "granted") return false;
  const registration = await activeRegistration();
  if (!registration) return false;
  const current = await registration.pushManager.getSubscription();
  const mark = readSyncMark();
  if (!current && !mark) return false; // never turned on here, or turned off
  const upToDate =
    current !== null &&
    mark?.endpoint === current.endpoint &&
    mark.deviceKey === deviceKey &&
    mark.locale === locale &&
    Date.now() - mark.at < SYNC_EVERY_MS;
  if (upToDate) return true;
  const config = await fetchPushConfig();
  if (!config.enabled || !config.vapid_public_key) return current !== null;
  await register(await subscribeWith(registration, config.vapid_public_key), deviceKey, locale);
  return true;
}

export function sendTestPush(deviceKey: string): Promise<{ delivery_id: string; subscriptions: number }> {
  return deviceRequest("/me/push/test", { method: "POST", deviceKey });
}

const TEST_POLL_MS = 1_000;
const TEST_POLLS = 12;

/** What became of the test: accepted by the browser's push service, refused, or still queued. */
export async function testPushOutcome(deviceKey: string, deliveryId: string): Promise<"sent" | "failed" | "waiting"> {
  for (let attempt = 0; attempt < TEST_POLLS; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, TEST_POLL_MS));
    const recent = await deviceRequest<AlertDelivery[]>("/me/alerts/deliveries?limit=5", { deviceKey }).catch(() => []);
    const status = recent.find((delivery) => delivery.id === deliveryId)?.status;
    if (status === "sent") return "sent";
    if (status === "failed" || status === "skipped") return "failed";
  }
  return "waiting";
}
