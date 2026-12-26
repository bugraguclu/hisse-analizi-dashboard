#!/usr/bin/env node
/**
 * Dependency-free HTTP load test (Node 20+).
 *
 *   node scripts/load_test.mjs --base http://127.0.0.1:8000
 *   node scripts/load_test.mjs --base http://127.0.0.1:3000/api --mode mix --users 200 --duration 20
 *
 * --mode each  (default) every endpoint on its own: throughput and latency per endpoint
 * --mode mix   all endpoints at once, picked by weight — closest to real traffic
 *
 * Start the API with a high RATE_LIMIT_DEFAULT for this, otherwise one client address
 * hits the per-client limit and only 429s are measured. It refuses non-local hosts
 * unless --allow-remote is given: never point it at production during market hours.
 */
import http from "node:http";
import https from "node:https";
import { parseArgs } from "node:util";

const { values: opts } = parseArgs({
  options: {
    base: { type: "string", default: "http://127.0.0.1:8000" },
    mode: { type: "string", default: "each" },
    users: { type: "string", default: "50" },
    duration: { type: "string", default: "4" },
    only: { type: "string", default: "" },
    gzip: { type: "boolean", default: false },
    "allow-remote": { type: "boolean", default: false },
  },
});

/** [name, path, weight] — weights follow what one open dashboard tab polls. */
const ENDPOINTS = [
  ["health", "/health", 0],
  ["companies", "/companies", 2],
  ["events_newest", "/events?limit=20", 6],
  ["events_page5", "/events?limit=50&offset=200", 1],
  ["events_ticker", "/events?limit=20&ticker=THYAO", 3],
  ["events_severity", "/events?limit=20&sort=severity", 1],
  ["events_search", "/events?limit=20&search=temettu", 1],
  ["events_facets", "/events/facets", 3],
  ["polling_state", "/polling-state", 4],
  ["stats", "/stats", 1],
  ["data_status", "/data/status", 2],
  ["news", "/news/THYAO?hours=720", 2],
  ["universe", "/market/screener/universe", 4],
  ["sectors", "/sectors", 2],
  ["snapshot", "/market/snapshot?symbols=THYAO,GARAN,ASELS", 8],
];

const base = new URL(opts.base);
const isLocal = ["localhost", "127.0.0.1", "[::1]"].includes(base.hostname);
if (!isLocal && !opts["allow-remote"]) {
  console.error(`${base.hostname} yerel değil; bilerek yapıyorsanız --allow-remote ekleyin.`);
  process.exit(2);
}
const users = Number(opts.users);
const durationMs = Number(opts.duration) * 1000;
const transport = base.protocol === "https:" ? https : http;
const only = opts.only ? new Set(opts.only.split(",")) : null;
const endpoints = ENDPOINTS.filter(([name]) => !only || only.has(name));
const prefix = base.pathname.replace(/\/$/, "");

function hit(agent, path) {
  return new Promise((resolve) => {
    const started = performance.now();
    const headers = { accept: "application/json", "user-agent": "hisse-load-test" };
    if (opts.gzip) headers["accept-encoding"] = "gzip";
    const req = transport.get(
      { protocol: base.protocol, hostname: base.hostname, port: base.port, path: prefix + path, agent, headers },
      (res) => {
        let bytes = 0;
        res.on("data", (chunk) => (bytes += chunk.length));
        res.on("end", () => resolve({ status: res.statusCode, ms: performance.now() - started, bytes }));
        res.on("error", () => resolve({ status: 0, ms: performance.now() - started, bytes }));
      },
    );
    req.setTimeout(35_000, () => req.destroy(new Error("timeout")));
    req.on("error", () => resolve({ status: 0, ms: performance.now() - started, bytes: 0 }));
  });
}

const percentile = (sorted, p) => (sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * p))] : NaN);

async function run(name, pick) {
  const agent = new transport.Agent({ keepAlive: true, maxSockets: users });
  await hit(agent, pick()); // warm: cold provider calls are not what is measured here
  const results = [];
  const started = performance.now();
  await Promise.all(
    Array.from({ length: users }, async () => {
      while (performance.now() - started < durationMs) results.push(await hit(agent, pick()));
    }),
  );
  const seconds = (performance.now() - started) / 1000;
  agent.destroy();
  const ok = results.filter((r) => r.status >= 200 && r.status < 400);
  const sorted = ok.map((r) => r.ms).sort((a, b) => a - b);
  const failed = {};
  for (const r of results) if (!(r.status >= 200 && r.status < 400)) failed[r.status || "conn"] = (failed[r.status || "conn"] ?? 0) + 1;
  console.log(
    [
      name.padEnd(16),
      (ok.length / seconds).toFixed(0).padStart(8),
      percentile(sorted, 0.5).toFixed(0).padStart(8),
      percentile(sorted, 0.95).toFixed(0).padStart(8),
      percentile(sorted, 0.99).toFixed(0).padStart(8),
      (ok.length ? ok.reduce((sum, r) => sum + r.bytes, 0) / ok.length / 1024 : 0).toFixed(1).padStart(8),
      Object.keys(failed).length ? "  " + JSON.stringify(failed) : "  -",
    ].join(" "),
  );
}

console.log(`${opts.base} · ${users} eşzamanlı kullanıcı · ${opts.duration} sn/ölçüm`);
console.log(["uç".padEnd(16), "istek/sn", "p50 ms", "p95 ms", "p99 ms", "KB", " hatalar"].map((h, i) => (i ? h.padStart(8) : h)).join(" "));
if (opts.mode === "mix") {
  const wheel = endpoints.flatMap(([, path, weight]) => Array(weight).fill(path));
  await run("karışık", () => wheel[Math.floor(Math.random() * wheel.length)]);
} else {
  for (const [name, path] of endpoints) await run(name, () => path);
}
