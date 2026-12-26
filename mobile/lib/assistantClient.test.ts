import assert from "node:assert/strict";
import { createServer, type RequestListener } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, test } from "node:test";
import type { AssistantEvent } from "../../dashboard/src/components/assistant/model.ts";
import {
  askAssistant,
  assistantErrorMessage,
  AssistantRequestError,
  citationTarget,
  createConversation,
  getAssistantStatus,
  progressLabel,
  settledAnnouncement,
  splitCitations,
  waitText,
  type AskBody,
} from "./assistantClient.ts";

const originalFetch = globalThis.fetch;
const originalApiUrl = process.env.EXPO_PUBLIC_API_URL;
afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalApiUrl === undefined) delete process.env.EXPO_PUBLIC_API_URL;
  else process.env.EXPO_PUBLIC_API_URL = originalApiUrl;
});

const CONTEXT = { locale: "tr" as const, page: "/", ticker: null, watchlist: ["thyao", "THYAO"] };
const BODY: AskBody = { question: "F/K nedir?", locale: "tr", page: "/", ticker: null, watchlist: [], history: [] };
const sse = (event: string, data: object) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
const DONE: AssistantEvent = { type: "done", citations: [], disclaimer: "Not.", refused: false };
const tick = () => new Promise((resolve) => setImmediate(resolve));

/** Runs `check` against a throwaway local server, so the real fetch and its stream are used. */
async function withServer(handler: RequestListener, check: () => Promise<void>) {
  const server = createServer(handler);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  process.env.EXPO_PUBLIC_API_URL = `http://127.0.0.1:${(server.address() as AddressInfo).port}/api`;
  try {
    await check();
  } finally {
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
  }
}

test("assistant status is enabled only when the server says so", async () => {
  let payload: unknown = { enabled: true, model: "m", max_question_chars: 400 };
  globalThis.fetch = async () => Response.json(payload);
  assert.deepEqual(await getAssistantStatus(), { enabled: true, maxQuestionChars: 400 });
  payload = { enabled: false, model: null };
  assert.deepEqual(await getAssistantStatus(), { enabled: false, maxQuestionChars: 500 });
  payload = { enabled: true, max_question_chars: 900 };
  assert.equal((await getAssistantStatus()).maxQuestionChars, 500);
  payload = null;
  assert.equal((await getAssistantStatus()).enabled, false);
});

test("the stream is read as it arrives, even when a letter is split between chunks", async () => {
  const bytes = Buffer.from(
    `: ping\n\n${sse("status", { tool: "ratios" })}${sse("delta", { text: "Şirketin ığüşöç" })}${sse("done", { citations: [], disclaimer: "d", refused: false })}`,
  );
  let request: { method?: string; url?: string; body: string } | null = null;
  await withServer(
    (req, res) => {
      let body = "";
      req.on("data", (chunk) => (body += chunk));
      req.on("end", async () => {
        request = { method: req.method, url: req.url, body };
        res.writeHead(200, { "Content-Type": "text/event-stream; charset=utf-8" });
        // 7-byte pieces cut through both SSE lines and two-byte Turkish letters.
        for (let i = 0; i < bytes.length; i += 7) {
          res.write(bytes.subarray(i, i + 7));
          await tick();
        }
        res.end();
      });
    },
    async () => {
      const events: AssistantEvent[] = [];
      await askAssistant(BODY, { signal: new AbortController().signal, onEvent: (event) => events.push(event) });
      assert.deepEqual(events, [
        { type: "status", tool: "ratios" },
        { type: "delta", text: "Şirketin ığüşöç" },
        { type: "done", citations: [], disclaimer: "d", refused: false },
      ]);
      assert.equal(request?.method, "POST");
      assert.equal(request?.url, "/api/assistant/ask");
      assert.deepEqual(JSON.parse(request?.body ?? ""), BODY);
    },
  );
});

test("HTTP failures keep their kind and wait time", async () => {
  const cases = [
    { status: 429, headers: { "Retry-After": "42" }, body: { detail: "x" }, code: "rate_limited", retryAfter: 42 },
    { status: 429, headers: {}, body: {}, code: "rate_limited", retryAfter: null },
    { status: 503, headers: { "Retry-After": "15" }, body: { code: "assistant_busy" }, code: "busy", retryAfter: 15 },
    { status: 503, headers: {}, body: { code: "assistant_not_configured" }, code: "not_configured", retryAfter: null },
    { status: 503, headers: {}, body: "<html>", code: "server", retryAfter: null },
    { status: 422, headers: {}, body: { code: "invalid_question" }, code: "invalid", retryAfter: null },
    { status: 500, headers: {}, body: {}, code: "server", retryAfter: null },
    // A proxy page answered instead of the stream.
    { status: 200, headers: { "Content-Type": "text/html" }, body: "<html>", code: "server", retryAfter: null },
  ];
  for (const { status, headers, body, code, retryAfter } of cases) {
    globalThis.fetch = async () =>
      new Response(typeof body === "string" ? body : JSON.stringify(body), { status, headers: headers as HeadersInit });
    await assert.rejects(
      askAssistant(BODY, { signal: new AbortController().signal, onEvent: () => {} }),
      (error: unknown) => {
        assert.ok(error instanceof AssistantRequestError);
        assert.deepEqual([error.code, error.retryAfter], [code, retryAfter]);
        return true;
      },
    );
  }
});

test("no connection, a cut stream and a silent stream are all network errors", async () => {
  const ask = (idleTimeoutMs?: number) =>
    askAssistant(BODY, { signal: new AbortController().signal, onEvent: () => {}, idleTimeoutMs });
  const isNetwork = (error: unknown) => error instanceof AssistantRequestError && error.code === "network";

  globalThis.fetch = async () => {
    throw new TypeError("offline");
  };
  await assert.rejects(ask(), isNetwork);
  globalThis.fetch = originalFetch;

  await withServer(
    (_req, res) => {
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      res.write(sse("delta", { text: "yarım" }));
      setTimeout(() => res.destroy(), 20);
    },
    () => assert.rejects(ask(), isNetwork),
  );
  await withServer(
    (_req, res) => {
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      res.write(": ping\n\n");
    },
    () => assert.rejects(ask(60), isNetwork),
  );
});

test("stopping closes the connection and keeps the text so far", async () => {
  let closed = false;
  await withServer(
    (_req, res) => {
      res.on("close", () => (closed = true));
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      res.write(sse("delta", { text: "İlk cümle" }));
    },
    async () => {
      const chat = createConversation();
      const firstText = new Promise<void>((resolve) => {
        chat.subscribe(() => {
          if (chat.getTurns().at(-1)?.answer) resolve();
        });
      });
      assert.equal(chat.ask("F/K nedir?", CONTEXT), true);
      await firstText;
      chat.stop();
      assert.equal(chat.getTurns()[0].state, "stopped");
      for (let i = 0; i < 100 && !closed; i++) await new Promise((resolve) => setTimeout(resolve, 10));
      assert.equal(closed, true);
      assert.deepEqual(
        [chat.getTurns()[0].state, chat.getTurns()[0].answer, chat.getTurns()[0].error],
        ["stopped", "İlk cümle", null],
      );
    },
  );
});

/** A conversation whose requests are answered by hand. */
function scripted() {
  const calls: Array<{
    body: AskBody;
    signal: AbortSignal;
    emit: (event: AssistantEvent) => void;
    end: () => void;
    fail: (error: unknown) => void;
  }> = [];
  const chat = createConversation(
    (body, { signal, onEvent }) =>
      new Promise<void>((resolve, reject) => {
        calls.push({ body, signal, emit: onEvent, end: resolve, fail: reject });
      }),
  );
  return { chat, calls };
}

test("a discarded draft is dropped and the checked text replaces the streamed one", () => {
  const { chat, calls } = scripted();
  chat.ask("  F/K nedir?  ", CONTEXT);
  const { emit, body } = calls[0];
  assert.equal(body.question, "F/K nedir?");
  assert.deepEqual(body.watchlist, ["THYAO"]);
  emit({ type: "delta", text: "Bakayım" });
  emit({ type: "discard" });
  assert.equal(chat.getTurns()[0].answer, "");
  emit({ type: "delta", text: "F/K 5" });
  emit({ type: "status", tool: "verify" });
  assert.deepEqual([chat.getTurns()[0].answer, chat.getTurns()[0].tool], ["F/K 5", "verify"]);
  emit({ type: "replace", text: "F/K 5 [1]" });
  assert.equal(settledAnnouncement(chat.getTurns()[0]), null);
  emit(DONE);
  const turn = chat.getTurns()[0];
  assert.equal(settledAnnouncement(turn), "Yanıt hazır.");
  assert.deepEqual([turn.answer, turn.state, turn.tool, turn.disclaimer], ["F/K 5 [1]", "done", null, "Not."]);
});

test("history carries completed answers only, and a retry takes the failed turn's place", async () => {
  const { chat, calls } = scripted();
  chat.ask("Birinci soru", CONTEXT);
  assert.equal(chat.ask("Araya giren", CONTEXT), false);
  calls[0].emit({ type: "delta", text: "Birinci yanıt" });
  calls[0].emit(DONE);

  chat.ask("Öneri ver", CONTEXT);
  calls[1].emit({ type: "delta", text: "Öneri veremem" });
  calls[1].emit({ ...DONE, refused: true });
  assert.equal(chat.getTurns()[1].state, "refused");

  chat.ask("Üçüncü soru", CONTEXT);
  calls[2].fail(new AssistantRequestError("rate_limited", 30));
  await tick();
  assert.equal(chat.getTurns()[2].error, "Soru sınırına ulaşıldı. 30 saniye sonra tekrar deneyin.");

  assert.equal(chat.retry(chat.getTurns()[2].id, CONTEXT), true);
  assert.deepEqual(chat.getTurns().map((turn) => turn.question), ["Birinci soru", "Öneri ver", "Üçüncü soru"]);
  assert.deepEqual(calls[3].body.history, [
    { role: "user", content: "Birinci soru" },
    { role: "assistant", content: "Birinci yanıt" },
  ]);
});

test("a stream that ends without a result is an error; a late failure does not spoil an answer", async () => {
  const { chat, calls } = scripted();
  chat.ask("Bir soru", CONTEXT);
  calls[0].emit({ type: "delta", text: "yarım" });
  calls[0].end();
  await tick();
  assert.equal(chat.getTurns()[0].state, "error");

  chat.ask("İki soru", CONTEXT);
  calls[1].emit(DONE);
  calls[1].fail(new AssistantRequestError("network"));
  await tick();
  assert.deepEqual([chat.getTurns()[1].state, chat.getTurns()[1].error], ["done", null]);

  chat.ask("Üç soru", CONTEXT);
  calls[2].emit({ type: "error", code: "timeout", detail: "Yanıt süre sınırını aştı." });
  assert.equal(chat.getTurns()[2].error, "Yanıt süre sınırını aştı.");
  assert.equal(settledAnnouncement(chat.getTurns()[2]), "Yanıt süre sınırını aştı.");
});

test("a new chat aborts the running answer and ignores what still arrives", async () => {
  const { chat, calls } = scripted();
  assert.equal(chat.ask(" a ", CONTEXT), false);
  chat.ask("Bir soru", CONTEXT);
  chat.reset();
  assert.equal(calls[0].signal.aborted, true);
  calls[0].emit({ type: "delta", text: "geç" });
  calls[0].fail(new Error("aborted"));
  await tick();
  assert.deepEqual(chat.getTurns(), []);
  assert.equal(chat.ask("Yeni soru", CONTEXT), true);
  assert.deepEqual(calls[1].body.history, []);
});

test("messages and labels", () => {
  assert.equal(waitText(45), "45 saniye");
  assert.equal(waitText(600), "10 dakika");
  assert.equal(waitText(40_000), "12 saat");
  assert.equal(
    assistantErrorMessage(new AssistantRequestError("busy")),
    "Asistan şu an yoğun. Biraz sonra tekrar deneyin.",
  );
  assert.equal(assistantErrorMessage(new Error("x")), "Yanıt alınamadı. Lütfen tekrar deneyin.");
  assert.equal(progressLabel(null), "Soru inceleniyor…");
  assert.equal(progressLabel("kap"), "KAP bildirimleri aranıyor…");
  assert.equal(progressLabel("constructor"), "Veri alınıyor…");
});

test("sources open in the app when it has the page", () => {
  assert.equal(citationTarget("/temel/THYAO")?.kind, "route");
  assert.equal(citationTarget("/atlas/fk-orani")?.kind, "route");
  assert.equal(citationTarget("/events?ticker=THYAO&range=custom")?.kind, "route");
  assert.deepEqual(citationTarget("/events?event=12"), {
    kind: "browser",
    url: "https://hisse-analizi.duckdns.org/events?event=12",
  });
  // The app's list has no date filter: it would show other disclosures than the cited ones.
  for (const path of [
    "/events?ticker=THYAO&range=custom&since=2026-11-01&until=2026-11-15",
    "/events?range=custom&since=2026-11-01&until=2026-11-15",
    "/events?until=2026-11-15",
  ]) {
    assert.deepEqual(citationTarget(path), { kind: "browser", url: `https://hisse-analizi.duckdns.org${path}` });
  }
  assert.equal(citationTarget("https://www.kap.org.tr/tr/Bildirim/1")?.kind, "browser");
  const c = (id: number, cited: boolean) => ({ id, cited, title: "t", url: "/", kind: "page" as const });
  const { cited, others } = splitCitations([c(3, true), c(2, false), c(1, true)]);
  assert.deepEqual([cited.map((x) => x.id), others.map((x) => x.id)], [[1, 3], [2]]);
});
