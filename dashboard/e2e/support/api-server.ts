/**
 * Stand-in for the backend in browser tests: replays the recorded responses in demo/data
 * (through the same code the static demo uses) and adds what the recording lacks:
 * data status, assistant, alerts, notes and disclosure text. State is kept per device key,
 * so parallel tests never see each other's alerts.
 *
 *   node e2e/support/api-server.ts [port]
 */
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import http from "node:http";
import path from "node:path";
import { demoFetch } from "../../src/lib/demo-fetch.ts";
import { CAPTURED_AT } from "./clock.ts";

const port = Number(process.argv[2] ?? 4401);
const self = `http://127.0.0.1:${port}`;
const dataDir = path.resolve(import.meta.dirname, "../../demo/data");

type Json = Record<string, unknown>;
interface Device {
  alerts: Map<string, Json>;
  notes: Map<string, Json>;
  /** Answers by Idempotency-Key: a change sent again after a reload gets its first answer, as from the backend. */
  answers: Map<string, { status: number; body: unknown }>;
}
const devices = new Map<string, Device>();

function deviceOf(req: http.IncomingMessage): Device {
  const key = String(req.headers["x-device-key"] ?? "");
  let device = devices.get(key);
  if (!device) devices.set(key, (device = { alerts: new Map(), notes: new Map(), answers: new Map() }));
  return device;
}

async function bodyOf(req: http.IncomingMessage): Promise<Json> {
  let text = "";
  for await (const chunk of req) text += chunk;
  return text ? (JSON.parse(text) as Json) : {};
}

const run = (job: string) => ({
  job, scope: null, status: "ok", started_at: CAPTURED_AT, finished_at: CAPTURED_AT, items_total: 10, items_ok: 10, items_failed: 0, error: null,
});
const DATA_STATUS = {
  generated_at: CAPTURED_AT,
  status: "ok",
  domains: ["reference", "market", "fundamentals", "macro", "news"].map((domain) => ({
    domain, status: "ok", freshness: "fresh", jobs: [run(domain)], tables: [{ table: domain, row_count: 10, latest: CAPTURED_AT }],
  })),
  polling_state: [],
};

/** Answers for the assistant's questions, sent in small pieces the way the model streams them. */
const ANSWER = ["THYAO için kayıtlı ", "F/K oranı sektör medyanının ", "altında [1]."];

async function streamAnswer(res: http.ServerResponse, question: string) {
  res.writeHead(200, { "content-type": "text/event-stream; charset=utf-8", "cache-control": "no-store" });
  const send = (event: string, data: Json) => res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
  const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
  send("meta", { model: "test" });
  send("status", { tool: "get_ratios" });
  if (question.includes("yavaş")) {
    // Never finishes by itself: the reader has to stop it.
    while (!res.destroyed) {
      send("delta", { text: "bekliyor " });
      await pause(100);
    }
    return;
  }
  for (const text of ANSWER) {
    send("delta", { text });
    await pause(30);
  }
  send("done", {
    citations: [{ id: 1, url: "/temel/THYAO", title: "THYAO temel veriler", kind: "page", cited: true }],
    disclaimer: "Bu yanıt yatırım tavsiyesi değildir.",
    refused: false,
  });
  res.end();
}

async function handle(req: http.IncomingMessage, res: http.ServerResponse) {
  const url = new URL(req.url ?? "/", self);
  const method = req.method ?? "GET";
  const route = `${method} ${url.pathname}`;
  const idempotencyKey = url.pathname.startsWith("/me/") && method !== "GET" ? String(req.headers["idempotency-key"] ?? "") : "";
  const json = (body: unknown, status = 200, headers: Record<string, string> = {}) => {
    if (idempotencyKey) deviceOf(req).answers.set(idempotencyKey, { status, body });
    res.writeHead(status, { "content-type": "application/json", ...headers });
    res.end(status === 204 ? undefined : JSON.stringify(body));
  };

  if (url.pathname.startsWith("/demo-data/")) {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(await readFile(path.join(dataDir, path.basename(url.pathname))));
    return;
  }

  const answered = idempotencyKey ? deviceOf(req).answers.get(idempotencyKey) : undefined;
  if (answered) {
    await bodyOf(req);
    return json(answered.body, answered.status, { "x-idempotent-replayed": "true" });
  }

  switch (route) {
    case "GET /health/ready":
      return json({ status: "ok" });
    case "GET /market/session":
      return json({ as_of: CAPTURED_AT, days: [], halts: [], no_trades: false });
    case "GET /data/status":
      return json(DATA_STATUS);
    case "GET /data/quality":
      return json([]);
    case "GET /assistant/status":
      return json({ enabled: true, model: "test", max_question_chars: 500 });
    case "POST /assistant/ask": {
      const question = String((await bodyOf(req)).question ?? "");
      if (question.includes("sınır")) return json({ detail: "Çok fazla soru.", code: "rate_limited" }, 429, { "retry-after": "60" });
      return streamAnswer(res, question);
    }
    case "GET /push/config":
      return json({ enabled: false, vapid_public_key: null, price_delay_minutes: 15 });
    case "GET /news/latest":
      return json({ source: "Google News", hours: 24, items: [] });
    case "POST /client-errors": {
      // Playwright's browser reports nothing (navigator.webdriver); this is for a browser opened by hand.
      const { kind, path: section, message } = await bodyOf(req);
      console.log("client error:", kind, section, message);
      return json(null, 204);
    }
    case "GET /me/alerts":
      return json([...deviceOf(req).alerts.values()]);
    case "GET /me/alerts/deliveries":
      return json([]);
    case "GET /me/notes":
      return json([...deviceOf(req).notes.values()]);
    case "POST /me/alerts": {
      const body = await bodyOf(req);
      const rule = {
        direction: null, min_severity: null, repeat: "once", hysteresis_pct: 1, threshold: null, enabled: true, ...body,
        id: body.id ?? randomUUID(), company_name: null, state: "active", trigger_count: 0, last_triggered_at: null,
        version: 1, created_at: CAPTURED_AT, updated_at: CAPTURED_AT,
      };
      deviceOf(req).alerts.set(String(rule.id), rule);
      return json(rule, 201);
    }
  }

  const alert = url.pathname.match(/^\/me\/alerts\/([^/]+)$/);
  if (alert) {
    const { alerts } = deviceOf(req);
    const current = alerts.get(alert[1]);
    if (method === "DELETE") {
      alerts.delete(alert[1]);
      return json(null, 204);
    }
    const body = await bodyOf(req);
    if (!current || current.version !== body.version) return json({ detail: "Alarm değişmiş.", code: "version_conflict", current: current ?? null }, 409);
    const next = { ...current, ...body, version: Number(current.version) + 1, state: body.enabled === false ? "disabled" : "active" };
    alerts.set(alert[1], next);
    return json(next);
  }

  const note = url.pathname.match(/^\/me\/notes\/([^/]+)$/);
  if (note && method !== "GET") {
    const { notes } = deviceOf(req);
    if (method === "DELETE") {
      notes.delete(note[1]);
      return json(null, 204);
    }
    const body = await bodyOf(req);
    const previous = notes.get(note[1]);
    const next = { ticker: note[1], text: body.text, version: Number(previous?.version ?? 0) + 1, created_at: CAPTURED_AT, updated_at: CAPTURED_AT };
    notes.set(note[1], next);
    return json(next);
  }

  const content = url.pathname.match(/^\/events\/([^/]+)\/content$/);
  if (content) {
    return json({
      event_id: content[1], source_url: "https://www.kap.org.tr/tr", blocks: [{ type: "text", text: "Test bildirimi metni." }],
      attachments: [], truncated: false, fetched_at: CAPTURED_AT,
    });
  }

  if (method !== "GET") {
    await bodyOf(req);
    return json(null, 204);
  }
  const replayed = await demoFetch(self, `${url.pathname}${url.search}`);
  res.writeHead(replayed.status, Object.fromEntries(replayed.headers));
  res.end(Buffer.from(await replayed.arrayBuffer()));
}

http
  .createServer((req, res) => {
    handle(req, res).catch((error: unknown) => {
      console.error(req.method, req.url, error);
      if (!res.headersSent) res.writeHead(500, { "content-type": "application/json" });
      res.end(JSON.stringify({ detail: "test server error" }));
    });
  })
  .listen(port, "127.0.0.1", () => console.log(`test API on ${self}`));
