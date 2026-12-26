import assert from "node:assert/strict";
import { describe, it, type TestContext } from "node:test";
import { MobileApiError } from "./api.ts";
import {
  createNotesStore,
  keepNotesSent,
  MAX_NOTE_LENGTH,
  MAX_NOTES,
  NoteLimitError,
  parseNotesState,
  type NoteRequest,
  type NotesState,
  type ServerNote,
} from "./notesStore.ts";

const KEY = "notes";
const T = "2026-12-26T10:00:00.000Z";

function memoryStorage(initial: string | null = null) {
  const disk = {
    value: initial,
    failReads: false,
    failWrites: false,
    async getItem() {
      if (disk.failReads) throw new Error("read failed");
      return disk.value;
    },
    async setItem(_key: string, value: string) {
      if (disk.failWrites) throw new Error("disk full");
      disk.value = value;
    },
  };
  return disk;
}

/** Same rules as `routers_me.py`: version check, 409 bodies, replay by Idempotency-Key. */
function fakeServer() {
  const notes = new Map<string, ServerNote>();
  const receipts = new Map<string, { payload: string; body: unknown }>();
  const calls: string[] = [];
  const fail = (status: number, code?: string, current?: unknown) =>
    new MobileApiError(status, "x", status === 0 ? "network" : "http", { apiCode: code, current });
  const server = {
    notes,
    calls,
    offline: false,
    /** Applies the next write but loses its answer. */
    dropNextAnswer: false,
    /** Error for writes of one ticker. */
    errors: new Map<string, MobileApiError>(),
    beforeAnswer: null as null | (() => Promise<void>),
    put(ticker: string, text: string) {
      notes.set(ticker, { ticker, text, version: (notes.get(ticker)?.version ?? 0) + 1, updated_at: T });
    },
    request: (async (path, options = {}) => {
      const method = options.method ?? "GET";
      calls.push(`${method} ${path}`);
      if (server.offline) throw fail(0);
      if (method === "GET") return [...notes.values()];
      const url = new URL(path, "http://x");
      const ticker = url.pathname.split("/").pop() as string;
      const error = server.errors.get(ticker);
      if (error) throw error;
      const payload = JSON.stringify([method, path, options.body]);
      const id = options.idempotencyKey as string;
      const receipt = receipts.get(id);
      if (receipt && receipt.payload !== payload) throw fail(409, "request_conflict");
      let body: unknown = receipt?.body ?? null;
      if (!receipt) {
        const existing = notes.get(ticker) ?? null;
        if (method === "PUT") {
          const { text, base_version } = options.body as { text: string; base_version: number | null };
          if ((existing?.version ?? null) !== base_version) throw fail(409, "version_conflict", existing);
          server.put(ticker, text);
          body = notes.get(ticker);
        } else if (existing) {
          const base = url.searchParams.get("base_version");
          if (base !== null && Number(base) !== existing.version) throw fail(409, "version_conflict", existing);
          notes.delete(ticker);
        }
        receipts.set(id, { payload, body });
      }
      const hook = server.beforeAnswer;
      server.beforeAnswer = null;
      await hook?.();
      if (server.dropNextAnswer) {
        server.dropNextAnswer = false;
        throw fail(0);
      }
      return body;
    }) as NoteRequest,
  };
  return server;
}

function setup(options: { disk?: ReturnType<typeof memoryStorage>; server?: ReturnType<typeof fakeServer> } = {}) {
  const disk = options.disk ?? memoryStorage();
  const server = options.server ?? fakeServer();
  let ids = 0;
  let clock = Date.parse(T);
  const prefix = Math.random().toString(36).slice(2);
  const store = createNotesStore({
    storage: disk,
    storageKey: KEY,
    request: server.request,
    newId: () => `${prefix}-${(ids += 1)}`,
    now: () => clock,
  });
  return {
    disk,
    server,
    store,
    /** Another start of the app on the same phone. */
    restart: () => setup({ disk, server }),
    text: (ticker: string) => store.getView().state.notes[ticker]?.text ?? null,
    change: (ticker: string) => store.getView().state.changes[ticker],
    onDisk: () => JSON.parse(disk.value ?? "null") as NotesState,
    tick: (ms: number) => {
      clock += ms;
    },
  };
}

describe("notes store", () => {
  it("stores a note on the phone while offline and sends it later, also after a restart", async () => {
    const first = setup();
    first.server.offline = true;
    await first.store.save("THYAO", "bilanço sonrası bak", null);
    assert.equal(first.onDisk().notes.THYAO.text, "bilanço sonrası bak");
    await first.store.sync();
    assert.equal(first.change("THYAO").status, "pending");
    assert.equal(first.store.getView().sendFailed, true);

    const second = first.restart();
    first.server.offline = false;
    await second.store.sync();
    assert.equal(first.server.notes.get("THYAO")?.text, "bilanço sonrası bak");
    assert.deepEqual(second.onDisk(), {
      notes: { THYAO: { text: "bilanço sonrası bak", version: 1, updatedAt: T } },
      changes: {},
    });
    assert.equal(second.store.getView().sendFailed, false);
    assert.equal(second.store.getView().sending, false);
  });

  it("updates and deletes with the version it is based on", async () => {
    const app = setup();
    await app.store.save("GARAN", "a", null);
    await app.store.sync();
    await app.store.save("GARAN", "b", "a");
    await app.store.sync();
    assert.equal(app.server.notes.get("GARAN")?.version, 2);
    await app.store.remove("GARAN", "b");
    assert.equal(app.text("GARAN"), null);
    await app.store.sync();
    assert.ok(app.server.calls.includes("DELETE /me/notes/GARAN?base_version=2"));
    assert.equal(app.server.notes.size, 0);
    assert.deepEqual(app.onDisk(), { notes: {}, changes: {} });
  });

  it("a note deleted before it was ever sent makes no request", async () => {
    const app = setup();
    app.server.notes.clear();
    const disk = memoryStorage(JSON.stringify({ notes: { SISE: { text: "x", version: null, updatedAt: T } }, changes: {} }));
    const offline = setup({ disk, server: app.server });
    assert.equal(parseNotesState(disk.value).changes.SISE.status, "pending", "never confirmed, so still waiting");
    await offline.store.remove("SISE", "x");
    await offline.store.sync();
    assert.deepEqual(app.server.calls, ["GET /me/notes"]);
  });

  it("our own write with a lost answer never becomes a conflict, even when edited meanwhile", async () => {
    const app = setup();
    app.server.dropNextAnswer = true;
    await app.store.save("THYAO", "bir", null);
    await app.store.sync();
    // The run started by save lost its answer; the server did apply it.
    const lost = app.restart();
    app.server.offline = true;
    await lost.store.save("THYAO", "iki", "bir");
    await lost.store.sync();
    app.server.offline = false;
    await lost.store.sync();
    assert.equal(lost.change("THYAO"), undefined);
    assert.deepEqual([app.server.notes.get("THYAO")?.text, app.server.notes.get("THYAO")?.version], ["iki", 2]);
  });

  it("a note whose create got no answer can be deleted", async () => {
    const app = setup();
    app.server.offline = true;
    await app.store.save("THYAO", "bir", null);
    await app.store.sync();
    app.server.offline = false;
    app.server.dropNextAnswer = true;
    await app.store.sync();
    assert.equal(app.server.notes.get("THYAO")?.text, "bir");
    await app.store.remove("THYAO", "bir");
    await app.store.sync();
    assert.equal(app.server.notes.size, 0);
    assert.equal(app.change("THYAO"), undefined);
  });

  it("text typed while the previous one is on its way is sent next", async () => {
    const app = setup();
    app.server.beforeAnswer = () => app.store.save("KCHOL", "ikinci", "ilk");
    await app.store.save("KCHOL", "ilk", null);
    await app.store.sync();
    assert.equal(app.text("KCHOL"), "ikinci");
    assert.equal(app.server.notes.get("KCHOL")?.text, "ikinci");
    assert.equal(app.change("KCHOL"), undefined);
  });

  describe("conflict", () => {
    async function conflicted() {
      const app = setup();
      await app.store.save("ASELS", "ortak", null);
      await app.store.sync();
      app.server.put("ASELS", "sunucudaki");
      await app.store.save("ASELS", "bendeki", "ortak");
      await app.store.sync();
      assert.equal(app.change("ASELS").status, "conflict");
      assert.equal(app.change("ASELS").current?.text, "sunucudaki");
      assert.equal(app.text("ASELS"), "bendeki", "the local text stays until the user decides");
      return app;
    }

    it("is remembered after a restart and not sent again by itself", async () => {
      const app = (await conflicted()).restart();
      app.server.calls.length = 0;
      await app.store.sync();
      assert.equal(app.change("ASELS").current?.text, "sunucudaki");
      assert.deepEqual(app.server.calls, ["GET /me/notes"]);
    });

    it("keep mine overwrites the server copy", async () => {
      const app = await conflicted();
      await app.store.resolve("ASELS", "mine");
      await app.store.sync();
      assert.equal(app.server.notes.get("ASELS")?.text, "bendeki");
      assert.equal(app.change("ASELS"), undefined);
    });

    it("use the server's replaces the local copy", async () => {
      const app = await conflicted();
      await app.store.resolve("ASELS", "server");
      await app.store.sync();
      assert.equal(app.text("ASELS"), "sunucudaki");
      assert.equal(app.server.notes.get("ASELS")?.text, "sunucudaki");
      assert.equal(app.change("ASELS"), undefined);
    });

    it("saving the server's own text settles it", async () => {
      const app = await conflicted();
      await app.store.save("ASELS", "sunucudaki", "bendeki");
      assert.equal(app.change("ASELS"), undefined);
    });

    it("the same text on both sides is not a conflict", async () => {
      const app = setup();
      app.server.put("ASELS", "aynı");
      app.server.offline = true;
      await app.store.save("ASELS", "aynı", null);
      await app.store.sync();
      app.server.offline = false;
      await app.store.sync();
      assert.equal(app.change("ASELS"), undefined);
      assert.equal(app.onDisk().notes.ASELS.version, 1);
    });

    it("a delete against a changed note asks instead of deleting", async () => {
      const app = setup();
      await app.store.save("ASELS", "ortak", null);
      await app.store.sync();
      app.server.put("ASELS", "sunucudaki");
      await app.store.remove("ASELS", "ortak");
      await app.store.sync();
      assert.equal(app.change("ASELS").status, "conflict");
      assert.equal(app.server.notes.get("ASELS")?.text, "sunucudaki");
      await app.store.resolve("ASELS", "mine");
      await app.store.sync();
      assert.equal(app.server.notes.size, 0);
    });

    it("a server copy that arrived while the editor was open is not overwritten unseen", async () => {
      const app = setup();
      await app.store.save("ASELS", "eski", null);
      await app.store.sync();
      app.server.put("ASELS", "yeni");
      await app.store.sync({ force: true });
      assert.equal(app.text("ASELS"), "yeni");
      await app.store.save("ASELS", "taslak", "eski");
      await app.store.sync();
      assert.equal(app.change("ASELS").current?.text, "yeni");
      assert.equal(app.server.notes.get("ASELS")?.text, "yeni");
    });
  });

  it("a note missing on the server is kept and asked about, never dropped", async () => {
    const app = setup();
    await app.store.save("TUPRS", "önemli", null);
    await app.store.sync();
    app.server.notes.clear();
    await app.store.sync({ force: true });
    assert.equal(app.text("TUPRS"), "önemli");
    assert.deepEqual([app.change("TUPRS").status, app.change("TUPRS").current], ["conflict", null]);
    await app.store.resolve("TUPRS", "mine");
    await app.store.sync();
    assert.equal(app.server.notes.get("TUPRS")?.text, "önemli");
  });

  it("reads notes from the server at most once a minute unless asked", async () => {
    const app = setup();
    app.server.put("EREGL", "başka telefondan");
    await app.store.sync();
    assert.equal(app.text("EREGL"), "başka telefondan");
    await app.store.sync();
    assert.equal(app.server.calls.length, 1);
    app.tick(61_000);
    await app.store.sync();
    await app.store.sync({ force: true });
    assert.equal(app.server.calls.length, 3);
  });

  it("an unreadable list changes nothing", async () => {
    const app = setup();
    await app.store.save("EREGL", "not", null);
    await app.store.sync();
    app.server.notes.set("EREGL", { ticker: "EREGL" } as ServerNote);
    await app.store.sync({ force: true });
    assert.equal(app.text("EREGL"), "not");
    assert.equal(app.change("EREGL"), undefined);
    assert.equal(app.store.getView().pullFailed, true);
  });

  it("a refused note stays on the phone until it is retried", async () => {
    const app = setup();
    app.server.errors.set("THYAO", new MobileApiError(409, "x", "http", { apiCode: "limit_reached" }));
    await app.store.save("THYAO", "not", null);
    await app.store.sync();
    assert.equal(app.change("THYAO").error, "Not sayısı sınırına ulaşıldı.");
    const again = app.restart();
    app.server.errors.clear();
    await again.store.sync();
    assert.equal(app.server.notes.size, 0);
    assert.equal(again.text("THYAO"), "not");
    await again.store.retry("THYAO");
    await again.store.sync();
    assert.equal(app.server.notes.get("THYAO")?.text, "not");
  });

  it("a server error on one note does not hold back the others", async () => {
    const app = setup();
    app.server.errors.set("AKBNK", new MobileApiError(500, "x"));
    app.server.offline = true;
    await app.store.save("AKBNK", "a", null);
    await app.store.save("GARAN", "b", null);
    await app.store.sync();
    app.server.offline = false;
    await app.store.sync();
    assert.equal(app.change("AKBNK").status, "pending");
    assert.equal(app.server.notes.get("GARAN")?.text, "b");
    assert.equal(app.store.getView().sendFailed, true);
  });

  it("stops a run when the server asks to slow down", async () => {
    const app = setup();
    app.server.offline = true;
    await app.store.save("AKBNK", "a", null);
    await app.store.save("GARAN", "b", null);
    await app.store.sync();
    app.server.offline = false;
    app.server.errors.set("AKBNK", new MobileApiError(429, "x", "http", { retryAfter: 30 }));
    app.server.calls.length = 0;
    await app.store.sync();
    assert.deepEqual(app.server.calls, ["PUT /me/notes/AKBNK"]);
  });

  it("a failed phone write rejects and shows nothing as saved", async () => {
    const app = setup();
    await app.store.sync();
    app.disk.failWrites = true;
    await assert.rejects(app.store.save("THYAO", "not", null));
    assert.equal(app.text("THYAO"), null);
    app.disk.failWrites = false;
    await app.store.save("THYAO", "not", null);
    assert.equal(app.text("THYAO"), "not");
  });

  it("a failed phone read blocks saving instead of overwriting the notes, and can be retried", async () => {
    const disk = memoryStorage(JSON.stringify({ notes: { THYAO: { text: "eski", version: 1, updatedAt: T } }, changes: {} }));
    const app = setup({ disk });
    app.server.offline = true;
    disk.failReads = true;
    await app.store.sync();
    assert.equal(app.store.getView().phase, "error");
    await assert.rejects(app.store.save("GARAN", "yeni", null));
    disk.failReads = false;
    await app.store.sync();
    assert.equal(app.store.getView().phase, "ready");
    assert.equal(app.text("THYAO"), "eski");
  });

  it("keeps the length and count limits and treats blank text as no note", async () => {
    const app = setup();
    app.server.offline = true;
    await app.store.save("THYAO", "a".repeat(MAX_NOTE_LENGTH + 10), null);
    assert.equal(app.text("THYAO")?.length, MAX_NOTE_LENGTH);
    await app.store.save("GARAN", "  \n", null);
    assert.equal(app.text("GARAN"), null);
    await assert.rejects(app.store.save("../x", "a", null));

    const notes = Object.fromEntries(
      Array.from({ length: MAX_NOTES }, (_, i) => [`T${i + 10}`, { text: "a", version: 1, updatedAt: T }]),
    );
    const full = setup({ disk: memoryStorage(JSON.stringify({ notes, changes: {} })), server: app.server });
    await assert.rejects(full.store.save("THYAO", "a", null), NoteLimitError);
    await full.store.save("T10", "b", "a");
    assert.equal(full.text("T10"), "b");
  });

  describe("sending in the background", () => {
    const settle = async () => {
      for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setImmediate(resolve));
    };

    /** An app start with a note left unsent by the previous run; `writes` counts the attempts. */
    async function started(t: TestContext) {
      t.mock.timers.enable({ apis: ["setTimeout"] });
      const before = setup();
      before.server.offline = true;
      await before.store.save("THYAO", "not", null);
      await before.store.sync();
      before.server.calls.length = 0;
      const app = before.restart();
      let onChange: (active: boolean) => void = () => assert.fail("not watched");
      let watching = true;
      const stop = keepNotesSent(app.store, (listener) => {
        onChange = listener;
        return () => {
          watching = false;
        };
      });
      await settle();
      return {
        ...app,
        stop,
        isWatching: () => watching,
        writes: () => app.server.calls.filter((call) => call.startsWith("PUT")).length,
        setActive: async (active: boolean) => {
          onChange(active);
          await settle();
        },
        wait: async (ms: number) => {
          t.mock.timers.tick(ms);
          await settle();
        },
      };
    }

    it("sends a note left from the previous run without a note screen", async (t) => {
      const app = await started(t);
      assert.equal(app.writes(), 1);
      app.server.offline = false;
      await app.wait(10_000);
      assert.equal(app.server.notes.get("THYAO")?.text, "not");
      assert.equal(app.change("THYAO"), undefined);
      const calls = app.server.calls.length;
      await app.wait(600_000);
      assert.equal(app.server.calls.length, calls, "nothing left to send, so no more requests");
      app.stop();
    });

    it("waits longer after each failure, up to two minutes", async (t) => {
      const app = await started(t);
      let writes = 1;
      for (const seconds of [10, 20, 40, 80, 120, 120]) {
        await app.wait(seconds * 1000 - 1);
        assert.equal(app.writes(), writes, `before ${seconds} s`);
        await app.wait(1);
        writes += 1;
        assert.equal(app.writes(), writes, `after ${seconds} s`);
      }
      app.stop();
    });

    it("pauses in the background and tries at once when the app returns", async (t) => {
      const app = await started(t);
      await app.wait(10_000);
      await app.setActive(false);
      await app.wait(600_000);
      assert.equal(app.writes(), 2);
      await app.setActive(true);
      assert.equal(app.writes(), 3);
      await app.wait(10_000);
      assert.equal(app.writes(), 4, "the waits start over");
      app.stop();
    });

    it("stops for good", async (t) => {
      const app = await started(t);
      app.stop();
      await app.wait(600_000);
      assert.equal(app.writes(), 1);
      assert.equal(app.isWatching(), false);
    });

    it("makes no request when nothing is waiting or a note needs the user", async () => {
      const conflict = { base: 1, status: "conflict", attempt: null, current: null, error: null };
      const notes = { THYAO: { text: "a", version: 1, updatedAt: T } };
      for (const changes of [{}, { THYAO: conflict }]) {
        const app = setup({ disk: memoryStorage(JSON.stringify({ notes, changes })) });
        const stop = keepNotesSent(app.store, () => () => undefined);
        await settle();
        assert.equal(app.store.getView().phase, "ready");
        assert.deepEqual(app.server.calls, []);
        stop();
      }
    });
  });

  it("starts empty from a damaged record and ignores damaged entries", () => {
    for (const raw of [null, "", "{", "[]", "3"]) assert.deepEqual(parseNotesState(raw), { notes: {}, changes: {} });
    const state = parseNotesState(
      JSON.stringify({ notes: { THYAO: { text: "a", version: 2, updatedAt: T }, "?": 1 }, changes: { THYAO: { status: "nope" }, x: {} } }),
    );
    assert.deepEqual(state, { notes: { THYAO: { text: "a", version: 2, updatedAt: T } }, changes: {} });
  });
});
