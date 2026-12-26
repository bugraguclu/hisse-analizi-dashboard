/**
 * Stock notes: saved on the phone first, then sent to `/me/notes` under this device's key.
 *
 * - A note with an entry in `changes` differs from the server (or may do so); the local
 *   text stays authoritative until that change is sent or the user decides.
 * - A request that got no answer may still have been applied. Its `attempt` is stored
 *   before sending and repeated unchanged (same Idempotency-Key, text and base) before
 *   anything newer goes out, so our own write never comes back as a conflict.
 * - Text is never dropped without the user: a conflict, a refusal or a note missing on
 *   the server keeps the local copy and asks.
 *
 * Pure module: storage, transport and ids are passed in (`notes.ts` supplies them).
 */

import {
  MAX_NOTE_LENGTH,
  MAX_NOTES,
  sanitizeNotes,
  type NotesMap,
  type ServerNote,
} from "../../dashboard/src/lib/notes/notes-cache.ts";
import { MobileApiError } from "./api.ts";

export { MAX_NOTE_LENGTH, MAX_NOTES };
export type { ServerNote };

const TICKER_RE = /^[A-Z0-9]{2,10}$/;
/** Opening several stocks in a row reads the server list once. */
const PULL_INTERVAL_MS = 60_000;
/** Wait before sending unsent notes again; doubles after each failed run up to the maximum. */
const FIRST_RETRY_MS = 10_000;
const MAX_RETRY_MS = 120_000;

/** One request as it was sent; `text: null` is a delete. */
export interface NoteAttempt {
  id: string;
  text: string | null;
  base: number | null;
}

export interface NoteChange {
  /** Server version the local text is based on; null = not on the server. */
  base: number | null;
  status: "pending" | "conflict" | "rejected";
  attempt: NoteAttempt | null;
  /** Conflict only: the server copy, null when it is not there. */
  current: ServerNote | null;
  /** Rejected only: a sentence for the user. */
  error: string | null;
}

export interface NotesState {
  notes: NotesMap;
  /** Unsent changes by ticker; one without a note is a delete. */
  changes: Record<string, NoteChange>;
}

export const EMPTY_NOTES_STATE: NotesState = { notes: {}, changes: {} };

export function isNoteTicker(ticker: string): boolean {
  return TICKER_RE.test(ticker);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isVersion(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value > 0;
}

export function parseServerNote(raw: unknown): ServerNote | null {
  if (!isRecord(raw)) return null;
  const { ticker, text, version, updated_at } = raw;
  if (typeof ticker !== "string" || !isNoteTicker(ticker)) return null;
  if (typeof text !== "string" || !isVersion(version) || typeof updated_at !== "string") return null;
  return { ticker, text, version, updated_at };
}

function pendingChange(base: number | null, attempt: NoteAttempt | null = null): NoteChange {
  return { base, status: "pending", attempt, current: null, error: null };
}

function without<T>(map: Record<string, T>, key: string): Record<string, T> {
  const next = { ...map };
  delete next[key];
  return next;
}

function pendingTickers(state: NotesState): string[] {
  return Object.keys(state.changes).filter((ticker) => state.changes[ticker].status === "pending");
}

function localText(state: NotesState, ticker: string): string | null {
  return state.notes[ticker]?.text ?? null;
}

/** The note now matches the server: take its copy and forget the change. */
function adoptServer(state: NotesState, ticker: string, server: ServerNote | null): NotesState {
  return {
    notes: server
      ? { ...state.notes, [ticker]: { text: server.text, version: server.version, updatedAt: server.updated_at } }
      : without(state.notes, ticker),
    changes: without(state.changes, ticker),
  };
}

function withChange(state: NotesState, ticker: string, change: NoteChange): NotesState {
  const note = state.notes[ticker];
  return {
    notes: note ? { ...state.notes, [ticker]: { ...note, version: change.base } } : state.notes,
    changes: { ...state.changes, [ticker]: change },
  };
}

// --- Storage format ------------------------------------------------------------------

function parseAttempt(raw: unknown): NoteAttempt | null {
  if (!isRecord(raw) || typeof raw.id !== "string" || !raw.id) return null;
  if (raw.text !== null && typeof raw.text !== "string") return null;
  return { id: raw.id, text: raw.text, base: isVersion(raw.base) ? raw.base : null };
}

function parseChange(raw: unknown): NoteChange | null {
  if (!isRecord(raw)) return null;
  const base = isVersion(raw.base) ? raw.base : null;
  if (raw.status === "conflict") {
    return { ...pendingChange(base), status: "conflict", current: parseServerNote(raw.current) };
  }
  if (raw.status === "rejected") {
    return { ...pendingChange(base), status: "rejected", error: typeof raw.error === "string" ? raw.error : null };
  }
  return raw.status === "pending" ? pendingChange(base, parseAttempt(raw.attempt)) : null;
}

export function parseNotesState(serialized: string | null): NotesState {
  if (!serialized) return EMPTY_NOTES_STATE;
  let raw: unknown;
  try {
    raw = JSON.parse(serialized);
  } catch {
    return EMPTY_NOTES_STATE;
  }
  if (!isRecord(raw)) return EMPTY_NOTES_STATE;
  const notes = sanitizeNotes(raw.notes)?.items ?? {};
  const changes: Record<string, NoteChange> = {};
  for (const [ticker, value] of Object.entries(isRecord(raw.changes) ? raw.changes : {})) {
    const change = isNoteTicker(ticker) ? parseChange(value) : null;
    if (change) changes[ticker] = change;
  }
  // The server has never confirmed these, so they must be waiting to be sent.
  for (const [ticker, note] of Object.entries(notes)) {
    if (note.version === null && !changes[ticker]) changes[ticker] = pendingChange(null);
  }
  return { notes, changes };
}

// --- Transitions ---------------------------------------------------------------------

/**
 * The user saved `text` (null = deleted). `openedText` is what the editor showed when it
 * opened: if the stored note was replaced by a server copy meanwhile, the user has not
 * seen that copy, so it becomes a conflict instead of being overwritten.
 */
export function applyLocalEdit(
  state: NotesState,
  ticker: string,
  text: string | null,
  openedText: string | null,
  nowIso: string,
): NotesState {
  const note = state.notes[ticker];
  const existing = state.changes[ticker];
  const stored = localText(state, ticker);
  if (text === stored && existing?.status !== "rejected") return state;

  let change: NoteChange;
  if (existing?.status === "conflict") {
    if (text === (existing.current?.text ?? null)) return adoptServer(state, ticker, existing.current);
    change = existing;
  } else if (existing) {
    // Never reached the server, and never will: nothing to delete there.
    if (text === null && existing.base === null && !existing.attempt) return adoptServer(state, ticker, null);
    change = pendingChange(existing.base, existing.attempt);
  } else {
    if (text === null && !note) return state;
    change = pendingChange(note?.version ?? null);
    if (note && isVersion(note.version) && stored !== openedText) {
      const current = { ticker, text: note.text, version: note.version, updated_at: note.updatedAt };
      change = { ...change, status: "conflict", current };
    }
  }
  return {
    notes: text === null ? without(state.notes, ticker) : { ...state.notes, [ticker]: { text, version: change.base, updatedAt: nowIso } },
    changes: { ...state.changes, [ticker]: change },
  };
}

export type NoteSendResult =
  /** `server` is null after a delete. */
  | { kind: "sent"; server: ServerNote | null }
  | { kind: "conflict"; current: ServerNote | null }
  | { kind: "rejected"; error: string }
  /** No usable answer: repeat the same attempt later. `offline` stops the whole run. */
  | { kind: "retry"; offline: boolean };

/** Records the answer to `attempt`; the user may have edited the note while it was on its way. */
export function applySendResult(
  state: NotesState,
  ticker: string,
  attempt: NoteAttempt,
  result: Exclude<NoteSendResult, { kind: "retry" }>,
): NotesState {
  const change = state.changes[ticker];
  if (!change || change.attempt?.id !== attempt.id) return state;
  const wanted = localText(state, ticker);

  if (result.kind === "sent") {
    if (wanted === attempt.text) return adoptServer(state, ticker, result.server);
    return withChange(state, ticker, pendingChange(result.server?.version ?? null));
  }
  if (result.kind === "conflict") {
    // Both sides already say the same thing: nothing to decide.
    if (wanted === (result.current?.text ?? null)) return adoptServer(state, ticker, result.current);
    if (result.current && result.current.text === attempt.text) {
      return withChange(state, ticker, pendingChange(result.current.version));
    }
    return withChange(state, ticker, { ...pendingChange(change.base), status: "conflict", current: result.current });
  }
  if (wanted !== attempt.text) return withChange(state, ticker, pendingChange(change.base));
  return withChange(state, ticker, { ...pendingChange(change.base), status: "rejected", error: result.error });
}

export type NoteChoice = "mine" | "server";

export function resolveConflict(state: NotesState, ticker: string, choice: NoteChoice): NotesState {
  const change = state.changes[ticker];
  if (change?.status !== "conflict") return state;
  if (choice === "server") return adoptServer(state, ticker, change.current);
  return withChange(state, ticker, pendingChange(change.current?.version ?? null));
}

/** Follow the server list, except where an unsent change is waiting. */
export function applyServerList(state: NotesState, server: readonly ServerNote[]): NotesState {
  const notes = { ...state.notes };
  const changes = { ...state.changes };
  let changed = false;
  const onServer = new Set(server.map((note) => note.ticker));
  for (const remote of server) {
    const mine = state.notes[remote.ticker];
    if (state.changes[remote.ticker] || (mine?.version === remote.version && mine.text === remote.text)) continue;
    changed = true;
    notes[remote.ticker] = { text: remote.text, version: remote.version, updatedAt: remote.updated_at };
  }
  // Deleted from another copy of this device, or the server lost it: we cannot tell which.
  for (const ticker of Object.keys(state.notes)) {
    if (onServer.has(ticker) || state.changes[ticker]) continue;
    changed = true;
    changes[ticker] = { ...pendingChange(state.notes[ticker].version), status: "conflict" };
  }
  return changed ? { notes, changes } : state;
}

// --- Transport -----------------------------------------------------------------------

export type NoteRequest = (
  path: string,
  options?: { method?: "GET" | "PUT" | "DELETE"; body?: unknown; idempotencyKey?: string },
) => Promise<unknown>;

export async function sendNoteAttempt(request: NoteRequest, ticker: string, attempt: NoteAttempt): Promise<NoteSendResult> {
  const path = `/me/notes/${encodeURIComponent(ticker)}`;
  try {
    if (attempt.text === null) {
      const query = attempt.base === null ? "" : `?base_version=${attempt.base}`;
      await request(`${path}${query}`, { method: "DELETE", idempotencyKey: attempt.id });
      return { kind: "sent", server: null };
    }
    const server = parseServerNote(
      await request(path, {
        method: "PUT",
        body: { text: attempt.text, base_version: attempt.base },
        idempotencyKey: attempt.id,
      }),
    );
    return server ? { kind: "sent", server } : { kind: "retry", offline: false };
  } catch (error) {
    // Anything else is local (e.g. the device key could not be read).
    if (!(error instanceof MobileApiError)) return { kind: "retry", offline: true };
    const { status, apiCode } = error;
    if (status === 409 && apiCode === "version_conflict") {
      const current = parseServerNote(error.current);
      if (current || error.current === null) return { kind: "conflict", current };
      return { kind: "retry", offline: false };
    }
    if (status === 0 || status === 429) return { kind: "retry", offline: true };
    if (status < 400 || status >= 500 || status === 408) return { kind: "retry", offline: false };
    if (apiCode === "limit_reached") return { kind: "rejected", error: "Not sayısı sınırına ulaşıldı." };
    if (status === 404) return { kind: "rejected", error: "Bu hisse sunucuda bulunamadı." };
    return { kind: "rejected", error: "Sunucu bu notu kabul etmedi." };
  }
}

// --- Store ---------------------------------------------------------------------------

export interface NotesView {
  /** Reading the phone's copy; "error" keeps every write blocked so nothing is overwritten. */
  phase: "loading" | "ready" | "error";
  state: NotesState;
  sending: boolean;
  /** The last run left something unsent. */
  sendFailed: boolean;
  /** The server list could not be read the last time it was tried. */
  pullFailed: boolean;
}

export interface NotesStoreDeps {
  storage: { getItem(key: string): Promise<string | null>; setItem(key: string, value: string): Promise<void> };
  storageKey: string;
  request: NoteRequest;
  newId: () => string;
  now?: () => number;
}

export class NoteLimitError extends Error {}

export type NotesStore = ReturnType<typeof createNotesStore>;

export function createNotesStore({ storage, storageKey, request, newId, now = Date.now }: NotesStoreDeps) {
  let view: NotesView = {
    phase: "loading",
    state: EMPTY_NOTES_STATE,
    sending: false,
    sendFailed: false,
    pullFailed: false,
  };
  const listeners = new Set<() => void>();
  let loading: Promise<void> | null = null;
  let writes: Promise<unknown> = Promise.resolve();
  let running: Promise<void> | null = null;
  let runAgain = false;
  let forcePull = false;
  let lastPullAt: number | null = null;

  const update = (patch: Partial<NotesView>) => {
    view = { ...view, ...patch };
    listeners.forEach((listener) => listener());
  };

  /** Reads the phone's copy once; a failed read is repeated on the next call. */
  const load = (): Promise<void> => {
    loading ??= (async () => {
      if (view.phase === "error") update({ phase: "loading" });
      try {
        update({ state: parseNotesState(await storage.getItem(storageKey)), phase: "ready" });
      } catch (error) {
        loading = null;
        update({ phase: "error" });
        throw error;
      }
    })();
    return loading;
  };

  /** One write at a time; the view changes only after the phone has stored it. */
  const commit = (change: (state: NotesState) => NotesState): Promise<void> => {
    const write = writes.then(async () => {
      const next = change(view.state);
      if (next === view.state) return;
      await storage.setItem(storageKey, JSON.stringify(next));
      update({ state: next });
    });
    writes = write.catch(() => undefined);
    return write;
  };

  /** False when the run should stop (no connection, or too many requests). */
  const pushTicker = async (ticker: string): Promise<boolean> => {
    for (;;) {
      await commit((state) => {
        const change = state.changes[ticker];
        if (change?.status !== "pending" || change.attempt) return state;
        const attempt = { id: newId(), text: localText(state, ticker), base: change.base };
        return { ...state, changes: { ...state.changes, [ticker]: { ...change, attempt } } };
      });
      const change = view.state.changes[ticker];
      if (change?.status !== "pending" || !change.attempt) return true;
      const { attempt } = change;
      const result = await sendNoteAttempt(request, ticker, attempt);
      if (result.kind === "retry") {
        update({ sendFailed: true });
        return !result.offline;
      }
      await commit((state) => applySendResult(state, ticker, attempt, result));
    }
  };

  const runOnce = async () => {
    const pending = pendingTickers(view.state);
    if (pending.length > 0 || view.sendFailed) update({ sending: pending.length > 0, sendFailed: false });
    try {
      for (const ticker of pending) {
        if (!(await pushTicker(ticker))) return;
      }
    } catch {
      update({ sendFailed: true });
      return;
    } finally {
      if (view.sending) update({ sending: false });
    }

    if (!forcePull && lastPullAt !== null && now() - lastPullAt < PULL_INTERVAL_MS) return;
    try {
      const raw = await request("/me/notes");
      if (!Array.isArray(raw)) throw new Error("Unexpected note list");
      const notes = raw.map(parseServerNote);
      // A half-read list would make the unread notes look deleted.
      if (notes.some((note) => note === null)) throw new Error("Unexpected note in the list");
      await commit((state) => applyServerList(state, notes as ServerNote[]));
      lastPullAt = now();
      forcePull = false;
      if (view.pullFailed) update({ pullFailed: false });
    } catch {
      if (!view.pullFailed) update({ pullFailed: true });
    }
  };

  /** Sends what is waiting, then reads the server list. Never rejects. */
  const sync = (options: { force?: boolean } = {}): Promise<void> => {
    runAgain = true;
    if (options.force) forcePull = true;
    running ??= (async () => {
      try {
        await load();
        while (runAgain) {
          runAgain = false;
          await runOnce();
        }
      } catch {
        // The failed read is already in the view.
      } finally {
        running = null;
      }
    })();
    return running;
  };

  /** `sync` without a request when the phone has nothing to send and no failed read to repeat. */
  const syncPending = async (): Promise<void> => {
    try {
      await load();
    } catch {
      return;
    }
    if (pendingTickers(view.state).length > 0 || view.pullFailed) await sync();
  };

  const edit = async (ticker: string, text: string | null, openedText: string | null): Promise<void> => {
    if (!isNoteTicker(ticker)) throw new Error("Invalid ticker");
    await load();
    await commit((state) => {
      if (text !== null && !state.notes[ticker] && Object.keys(state.notes).length >= MAX_NOTES) throw new NoteLimitError();
      return applyLocalEdit(state, ticker, text, openedText, new Date(now()).toISOString());
    });
    void sync();
  };

  return {
    getView: () => view,
    subscribe: (listener: () => void) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    sync,
    syncPending,
    /** Resolves once the note is stored on the phone; sending goes on in the background. */
    save: (ticker: string, text: string, openedText: string | null) =>
      edit(ticker, text.trim() ? text.slice(0, MAX_NOTE_LENGTH) : null, openedText),
    remove: (ticker: string, openedText: string | null) => edit(ticker, null, openedText),
    resolve: async (ticker: string, choice: NoteChoice): Promise<void> => {
      await commit((state) => resolveConflict(state, ticker, choice));
      void sync();
    },
    /** Tries a refused note again. */
    retry: async (ticker: string): Promise<void> => {
      await commit((state) => {
        const change = state.changes[ticker];
        return change?.status === "rejected" ? withChange(state, ticker, pendingChange(change.base)) : state;
      });
      void sync();
    },
  };
}

/**
 * Sends waiting notes now, whenever the app comes to the front, and again with growing waits
 * while a run leaves something unsent. `watchActive` reports the app moving to the front (true)
 * or away (false). Returns the stop function.
 */
export function keepNotesSent(
  store: NotesStore,
  watchActive: (onChange: (active: boolean) => void) => () => void,
): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let failedRuns = 0;
  let active = true;

  const cancel = () => {
    if (timer !== null) clearTimeout(timer);
    timer = null;
  };
  const schedule = () => {
    const { sending, sendFailed, state } = store.getView();
    if (!active || sending || !sendFailed || pendingTickers(state).length === 0) {
      cancel();
      if (!sending && !sendFailed) failedRuns = 0;
      return;
    }
    if (timer !== null) return;
    timer = setTimeout(
      () => {
        timer = null;
        void store.syncPending();
      },
      Math.min(FIRST_RETRY_MS * 2 ** failedRuns, MAX_RETRY_MS),
    );
    failedRuns += 1;
  };

  const unsubscribe = store.subscribe(schedule);
  const unwatch = watchActive((next) => {
    active = next;
    cancel();
    if (!active) return;
    failedRuns = 0;
    void store.syncPending();
  });
  void store.syncPending();

  return () => {
    active = false;
    cancel();
    unsubscribe();
    unwatch();
  };
}
