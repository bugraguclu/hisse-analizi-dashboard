/**
 * Browser side of the outbox: enqueue, flush (foreground), Background Sync
 * registration and change notifications across tabs and the service worker.
 *
 * Two Web Locks, both shared with the service worker. "hisse-outbox" covers each
 * read-modify-write of the queue, so a merge can never interleave with taking the
 * entry it merges into. "hisse-outbox-replay" allows one replay at a time. The
 * request itself is sent without the first one: on a stalled connection a new
 * change must still reach the queue at once, before the tab is closed.
 */

import {
  outboxCounts,
  planEnqueue,
  replayOutbox,
  resolveEntry,
  type AppliedResult,
  type OutboxDraft,
  type OutboxEntry,
  type ReplaySummary,
  type Resolution,
} from "./core.ts";
import { createIndexedDbOutboxStore, type OutboxStore } from "./store.ts";

export const OUTBOX_LOCK = "hisse-outbox";
export const OUTBOX_REPLAY_LOCK = "hisse-outbox-replay";
export const OUTBOX_CHANNEL = "hisse-outbox";
export const OUTBOX_SYNC_TAG = "hisse-outbox";
const RETRY_DELAYS_MS = [5_000, 15_000, 30_000, 60_000, 120_000, 300_000];

export type OutboxMessage = { type: "changed" } | { type: "applied"; applied: AppliedResult[] };

let store: OutboxStore | null = null;
function getStore(): OutboxStore {
  store ??= createIndexedDbOutboxStore();
  return store;
}

const localChains = new Map<string, Promise<unknown>>();
function withLock<T>(name: string, task: () => Promise<T>): Promise<T> {
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  if (locks?.request) return locks.request(name, task) as Promise<T>;
  const next = (localChains.get(name) ?? Promise.resolve()).then(task, task);
  localChains.set(name, next.catch(() => undefined));
  return next;
}

const withQueueLock = <T>(task: () => Promise<T>) => withLock(OUTBOX_LOCK, task);

// --- Notifications ----------------------------------------------------------------------

const listeners = new Set<(message: OutboxMessage) => void>();
let channel: BroadcastChannel | null = null;

function ensureChannel(): void {
  if (channel || typeof BroadcastChannel === "undefined") return;
  channel = new BroadcastChannel(OUTBOX_CHANNEL);
  channel.onmessage = (event: MessageEvent<OutboxMessage>) => {
    if (event.data.type === "applied") rememberVersions(event.data.applied);
    for (const listener of listeners) listener(event.data);
  };
}

function emit(message: OutboxMessage): void {
  for (const listener of listeners) listener(message);
  ensureChannel();
  channel?.postMessage(message);
}

/** Queue changes in this tab, other tabs and the service worker's background replays. */
export function subscribeOutbox(listener: (message: OutboxMessage) => void): () => void {
  ensureChannel();
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Versions the server answered with, by entity (see `confirmedVersion` in planEnqueue). */
const confirmedVersions = new Map<string, number>();

function rememberVersions(applied: readonly AppliedResult[]): void {
  for (const { entry, data } of applied) {
    if (typeof data?.version === "number") confirmedVersions.set(entry.entity, data.version);
    else confirmedVersions.delete(entry.entity);
  }
}

/** The local copy follows the server's again, which may have a lower version (deleted and written anew elsewhere). */
export function forgetVersion(entity: string): void {
  confirmedVersions.delete(entity);
}

/** Items gone on the server: one written afresh must not be sent with its old version. */
export function forgetMissingVersions(prefix: string, present: ReadonlySet<string>): void {
  for (const entity of [...confirmedVersions.keys()]) {
    if (entity.startsWith(prefix) && !present.has(entity)) confirmedVersions.delete(entity);
  }
}

// --- Queue operations -------------------------------------------------------------------

export function listOutbox(): Promise<OutboxEntry[]> {
  return getStore().list();
}

export function outboxIsDurable(): boolean {
  return getStore().durable;
}

let lastSeq = 0;
function nextSeq(existing: readonly OutboxEntry[]): number {
  const highest = existing.reduce((max, entry) => Math.max(max, entry.seq), 0);
  lastSeq = Math.max(Date.now() * 1000, highest + 1, lastSeq + 1);
  return lastSeq;
}

export function newOutboxId(): string {
  return `ob-${crypto.randomUUID()}`;
}

export type DraftInput = Omit<OutboxDraft, "id" | "seq" | "createdAt">;

export async function enqueueMutation(input: DraftInput): Promise<void> {
  await withQueueLock(async () => {
    const existing = await getStore().list();
    const draft: OutboxDraft = { ...input, id: newOutboxId(), seq: nextSeq(existing), createdAt: Date.now() };
    await getStore().apply(planEnqueue(existing, draft, confirmedVersions.get(draft.entity)));
  });
  emit({ type: "changed" });
  void registerBackgroundSync();
  void flushOutbox();
}

export async function resolveOutboxEntry(entryId: string, resolution: Resolution): Promise<OutboxEntry | null> {
  let resolved: OutboxEntry | null = null;
  await withQueueLock(async () => {
    const entries = await getStore().list();
    resolved = entries.find((entry) => entry.id === entryId) ?? null;
    await getStore().apply(resolveEntry(entries, entryId, resolution, newOutboxId()));
  });
  emit({ type: "changed" });
  if (resolution === "keep-mine") void flushOutbox();
  return resolved;
}

// --- Replay -----------------------------------------------------------------------------

let retryTimer: ReturnType<typeof setTimeout> | null = null;
let retryStep = 0;
let flushing: Promise<ReplaySummary | null> | null = null;
/** A flush was asked for during a replay that may already have read the queue for the last time. */
let flushAgain = false;

function scheduleRetry(): void {
  if (retryTimer !== null || typeof window === "undefined") return;
  const delay = RETRY_DELAYS_MS[Math.min(retryStep, RETRY_DELAYS_MS.length - 1)];
  retryStep += 1;
  retryTimer = setTimeout(() => {
    retryTimer = null;
    void flushOutbox();
  }, delay);
}

/** Replay now (foreground). Coalesces concurrent calls; never throws. */
export function flushOutbox(): Promise<ReplaySummary | null> {
  if (flushing) {
    flushAgain = true;
    return flushing;
  }
  if (typeof navigator !== "undefined" && navigator.onLine === false) {
    return Promise.resolve(null);
  }
  flushAgain = false;
  flushing = withLock(OUTBOX_REPLAY_LOCK, () =>
    replayOutbox(getStore(), fetch.bind(globalThis), {
      exclusive: withQueueLock,
      // Before the queue lock is free: the next enqueue may need the version.
      onApplied: (result) => {
        rememberVersions([result]);
        emit({ type: "applied", applied: [result] });
      },
    }),
  )
    .then((summary) => {
      if (summary.sent || summary.conflicts || summary.rejected || summary.transient) emit({ type: "changed" });
      if (summary.transient) {
        flushAgain = false;
        scheduleRetry();
      } else retryStep = 0;
      return summary;
    })
    .catch(() => {
      scheduleRetry();
      return null;
    })
    .finally(() => {
      flushing = null;
      if (flushAgain) void flushOutbox();
    });
  return flushing;
}

/** Ask the browser to replay even if every tab is closed (Chromium); no-op elsewhere. */
export async function registerBackgroundSync(): Promise<void> {
  try {
    if (typeof navigator === "undefined" || !navigator.serviceWorker?.controller) return;
    const registration = (await navigator.serviceWorker.ready) as ServiceWorkerRegistration & {
      sync?: { register(tag: string): Promise<void> };
    };
    await registration.sync?.register(OUTBOX_SYNC_TAG);
  } catch {
    // Not supported or not permitted: the foreground triggers still replay.
  }
}

export async function outboxSummary(): Promise<{ entries: OutboxEntry[]; pending: number; conflicts: number; rejected: number }> {
  const entries = await listOutbox();
  return { entries, ...outboxCounts(entries) };
}
