/**
 * Fired alerts the user has not looked at yet. The server keeps the last 30 days of
 * notifications per device; this browser remembers up to when they were seen.
 */

import type { AlertDelivery } from "./model.ts";

export const ALERTS_SEEN_KEY = "hisse.alerts.seen.v1";

/** Announce only what just happened: an older one is already behind the bell's count. */
const ANNOUNCE_WITHIN_MS = 15 * 60_000;

const isAlert = (delivery: AlertDelivery) => delivery.kind !== "test";

export function isUnseen(delivery: AlertDelivery, seenAt: string | null): boolean {
  if (!isAlert(delivery)) return false;
  return seenAt === null || Date.parse(delivery.created_at) > Date.parse(seenAt);
}

export function unseenCount(deliveries: readonly AlertDelivery[], seenAt: string | null): number {
  return deliveries.filter((delivery) => isUnseen(delivery, seenAt)).length;
}

/** The mark that covers every listed notification; null when there is nothing newer than `seenAt`. */
export function nextSeenMark(deliveries: readonly AlertDelivery[], seenAt: string | null): string | null {
  const newest = deliveries.reduce<string | null>(
    (latest, { created_at }) => (latest === null || Date.parse(created_at) > Date.parse(latest) ? created_at : latest),
    null,
  );
  return newest !== null && (seenAt === null || Date.parse(newest) > Date.parse(seenAt)) ? newest : null;
}

/**
 * New alerts the page itself has to announce: the ones this browser got no notification for.
 * `known` are the ids seen in earlier answers.
 */
export function toAnnounce(deliveries: readonly AlertDelivery[], known: ReadonlySet<string>, now: number): AlertDelivery[] {
  return deliveries.filter(
    (delivery) =>
      isAlert(delivery) &&
      !known.has(delivery.id) &&
      (delivery.status === "skipped" || delivery.status === "failed") &&
      now - Date.parse(delivery.created_at) < ANNOUNCE_WITHIN_MS,
  );
}
