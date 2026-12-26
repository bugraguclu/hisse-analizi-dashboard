import assert from "node:assert/strict";
import { describe, test } from "node:test";
import {
  alertFormFor,
  alertStatusText,
  alertWriteErrorText,
  createAlertsApi,
  describeAlert,
  inputFromRule,
  isPastThreshold,
  isRuleOn,
  mergeAlertRules,
  parseAlertRules,
  parseTriggered,
  readAlertConflict,
  readAlertForm,
  tickerInput,
  type AlertRequest,
  type AlertRule,
} from "./alertsApi.ts";
import { MobileApiError } from "./api.ts";

function rule(overrides: Partial<AlertRule> = {}): AlertRule {
  return {
    id: "r1",
    ticker: "THYAO",
    company_name: "Türk Hava Yolları",
    kind: "price_above",
    threshold: 300,
    direction: null,
    repeat: "once",
    hysteresis_pct: 1,
    min_severity: null,
    enabled: true,
    state: "armed",
    trigger_count: 0,
    last_triggered_at: null,
    version: 1,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    ...overrides,
  };
}

const conflict = (current: unknown) =>
  new MobileApiError(409, "Bu kayıt başka bir yerde değiştirildi.", "http", { apiCode: "version_conflict", current });

interface Call {
  path: string;
  method?: string;
  body?: unknown;
  idempotencyKey?: string;
}

/** Answers each request with the next reply; an Error reply is thrown. */
function setup(...replies: unknown[]) {
  const calls: Call[] = [];
  const request = (async (path: string, options: Omit<Call, "path"> = {}) => {
    const { method, body, idempotencyKey } = options;
    calls.push({ path, method, body, idempotencyKey });
    const reply = replies.shift();
    if (reply instanceof Error) throw reply;
    return reply;
  }) as AlertRequest;
  let n = 0;
  return { api: createAlertsApi(request, () => `key-${++n}`), calls };
}

describe("alerts API", () => {
  test("create sends the client id and an idempotency key", async () => {
    const { api, calls } = setup(rule());
    const input = inputFromRule(rule());
    assert.equal((await api.create("r1", input)).id, "r1");
    assert.deepEqual(calls, [
      { path: "/me/alerts", method: "POST", body: { ...input, id: "r1" }, idempotencyKey: "key-1" },
    ]);
  });

  test("retrying the same write reuses its key; a finished or changed write gets a new one", async () => {
    const lost = new MobileApiError(0, "", "timeout");
    const { api, calls } = setup(lost, rule({ version: 2 }), rule({ version: 2 }), rule({ version: 2 }));
    const input = inputFromRule(rule());
    await assert.rejects(api.update(rule(), input));
    await api.update(rule(), input);
    await api.update(rule(), input);
    await api.update(rule(), { ...input, threshold: 301 });
    assert.deepEqual(calls.map((call) => call.idempotencyKey), ["key-1", "key-1", "key-2", "key-3"]);
  });

  test("create applies later form changes to a rule an earlier attempt already stored", async () => {
    const changed = { ...inputFromRule(rule()), threshold: 320 };
    const { api, calls } = setup(rule({ version: 1 }), rule({ threshold: 320, version: 2 }));
    assert.equal((await api.create("r1", changed)).threshold, 320);
    assert.deepEqual(
      calls.map((call) => `${call.method} ${call.path}`),
      ["POST /me/alerts", "PUT /me/alerts/r1"],
    );
    assert.equal((calls[1].body as { version: number }).version, 1);
  });

  test("server rounding is not mistaken for a different rule", async () => {
    const { api, calls } = setup(rule({ threshold: 1.2346 }));
    await api.create("r1", { ...inputFromRule(rule()), threshold: 1.23456 });
    assert.equal(calls.length, 1);
  });

  test("a conflict with the wanted content counts as saved, any other is reported", async () => {
    const input = { ...inputFromRule(rule()), enabled: false };
    const same = setup(conflict(rule({ enabled: false, state: "disabled", version: 2 })));
    assert.equal((await same.api.update(rule(), input)).version, 2);

    const other = setup(conflict(rule({ threshold: 280, version: 2 })));
    await assert.rejects(other.api.setEnabled(rule(), false), (error) => {
      const found = readAlertConflict(error);
      assert.equal(found?.kind === "changed" && found.current.threshold, 280);
      return true;
    });

    const fired = setup(conflict(rule({ state: "done", version: 2 })));
    await assert.rejects(fired.api.setEnabled(rule(), true));
  });

  test("delete is version checked", async () => {
    const { api, calls } = setup(null);
    await api.remove(rule({ version: 4 }));
    assert.equal(calls[0].path, "/me/alerts/r1?version=4");
    assert.equal(calls[0].method, "DELETE");
  });

  test("a device key failure becomes a readable error, an abort stays an abort", async () => {
    const abort = Object.assign(new Error("aborted"), { name: "AbortError" });
    const { api } = setup(new Error("NSCocoaErrorDomain 640"), abort);
    await assert.rejects(api.list(), (error) => error instanceof MobileApiError && /ulaşılamadı/.test(error.message));
    await assert.rejects(api.list(), { name: "AbortError" });
  });
});

describe("alert payloads", () => {
  test("lists drop unknown rows and reject other shapes", () => {
    assert.deepEqual(parseAlertRules([rule(), { id: "x" }, rule({ kind: "volume" as never })]).map((r) => r.id), ["r1"]);
    assert.throws(() => parseAlertRules({ detail: "?" }), MobileApiError);
  });

  test("test notifications are not triggered alerts", () => {
    const rows = [{ id: "d1", kind: "price_above", title: "THYAO" }, { id: "d2", kind: "test", title: "Test" }];
    assert.deepEqual(parseTriggered(rows).map((row) => row.id), ["d1"]);
  });

  test("conflicts tell changed from deleted", () => {
    assert.deepEqual(readAlertConflict(conflict(null)), { kind: "deleted" });
    assert.equal(readAlertConflict(conflict(undefined)), null);
    assert.equal(readAlertConflict(new MobileApiError(409, "", "http", { apiCode: "limit_reached" })), null);
  });
});

describe("alert list", () => {
  test("patches add, replace and remove; a newer loaded version wins", () => {
    const loaded = [rule(), rule({ id: "r2", version: 5 }), rule({ id: "r3" })];
    const merged = mergeAlertRules(loaded, {
      r1: rule({ version: 2, threshold: 310 }),
      r2: rule({ id: "r2", version: 4, threshold: 1 }),
      r3: null,
      r4: rule({ id: "r4", created_at: "2026-12-02T09:00:00Z" }),
    });
    assert.deepEqual(merged.map((r) => [r.id, r.threshold]), [["r4", 300], ["r1", 310], ["r2", 300]]);
  });

  test("a fired one-time alert shows as off", () => {
    assert.equal(isRuleOn(rule()), true);
    assert.equal(isRuleOn(rule({ state: "done" })), false);
    assert.equal(isRuleOn(rule({ enabled: false, state: "disabled" })), false);
  });
});

describe("alert form and texts", () => {
  test("editing keeps the stored hysteresis and shows INFO as all disclosures", () => {
    const stored = rule({ hysteresis_pct: 2.5 });
    const parsed = readAlertForm(alertFormFor(stored), stored);
    assert.ok(parsed.ok);
    assert.equal(parsed.input.hysteresis_pct, 2.5);
    assert.equal(alertFormFor(rule({ kind: "kap", threshold: null, min_severity: "INFO" })).minSeverity, "ALL");
    assert.equal(alertFormFor(null, "GARAN").ticker, "GARAN");
  });

  test("tickers are upper-cased without a dotted İ", () => {
    assert.equal(tickerInput(" isctr "), "ISCTR");
    assert.equal(tickerInput("İsctr"), "ISCTR");
  });

  test("past-threshold check ignores missing prices and other kinds", () => {
    const input = inputFromRule(rule());
    assert.equal(isPastThreshold(input, 300), true);
    assert.equal(isPastThreshold(input, 299.9), false);
    assert.equal(isPastThreshold(input, null), false);
    assert.equal(isPastThreshold({ ...input, kind: "price_below" }, 299.9), true);
    assert.equal(isPastThreshold({ ...input, kind: "change_pct" }, 999), false);
  });

  test("describes each kind with the decimals it was given", () => {
    assert.equal(describeAlert(rule({ threshold: 1312.5 })), "1.312,50 ₺ üstüne çıkınca");
    assert.equal(describeAlert(rule({ kind: "price_below", threshold: 1.2345 })), "1,2345 ₺ altına inince");
    assert.equal(
      describeAlert(rule({ kind: "change_pct", threshold: 3, direction: "both" })),
      "Günde en az %3 yükselince veya düşünce",
    );
    assert.equal(describeAlert(rule({ kind: "change_pct", threshold: 2.5, direction: "down" })), "Günde en az %2,5 düşünce");
    assert.equal(describeAlert(rule({ kind: "kap", threshold: null, min_severity: "HIGH" })), "Önemli bir KAP bildirimi gelince");
  });

  test("status text names the state and the last trigger", () => {
    assert.equal(alertStatusText(rule()), "Kurulu");
    assert.match(alertStatusText(rule({ state: "done", last_triggered_at: "2026-12-05T10:05:00Z" })), /tek seferlik · Son çalma: .*13:05/);
    assert.equal(alertStatusText(rule({ enabled: false, state: "armed" })), "Kapalı");
  });

  test("write errors are readable", () => {
    assert.match(alertWriteErrorText(new MobileApiError(422, "HTTP 422")), /Eşiği kontrol edip/);
    assert.match(alertWriteErrorText(new MobileApiError(503, "HTTP 503")), /Sunucu şu anda/);
    assert.equal(
      alertWriteErrorText(new MobileApiError(409, "En fazla 50 alarm kurulabilir.", "http", { apiCode: "limit_reached" })),
      "En fazla 50 alarm kurulabilir.",
    );
    assert.match(alertWriteErrorText(new Error("boom")), /tamamlanamadı/);
  });
});
