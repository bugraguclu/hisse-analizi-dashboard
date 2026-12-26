/**
 * Price and KAP alerts (`/me/alerts`): API calls, conflict handling and the Turkish texts
 * of the Alarmlar screen. Types and form validation are shared with the website.
 *
 * Pure module: the device request (native key storage) is passed in, see `components/alerts/useAlerts.ts`.
 */

import {
  ALERT_KINDS,
  alertInputFromForm,
  emptyAlertForm,
  formFromRule,
  type AlertDelivery,
  type AlertDirection,
  type AlertFormError,
  type AlertFormValues,
  type AlertKind,
  type AlertRule,
  type AlertRuleInput,
  type AlertState,
} from "../../dashboard/src/lib/alerts/model.ts";
import { MobileApiError, requestJson, type JsonRequestOptions } from "./api.ts";
import { formatIstanbulDateTime, formatPercent, formatPrice } from "./format.ts";
import { describeApiFailure, isAbortError } from "./requestState.ts";

export type { AlertDelivery, AlertDirection, AlertFormValues, AlertKind, AlertRule, AlertRuleInput };

/** Same as `alerts_max_rules_per_device` on the server, which has the final word. */
export const MAX_ALERT_RULES = 50;
const DELIVERY_LIMIT = 50;

// ---------------------------------------------------------------------------
// Server payloads
// ---------------------------------------------------------------------------

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function parseAlertRule(value: unknown): AlertRule | null {
  if (!isRecord(value)) return null;
  const known =
    typeof value.id === "string" &&
    typeof value.ticker === "string" &&
    typeof value.version === "number" &&
    ALERT_KINDS.includes(value.kind as AlertKind);
  return known ? (value as unknown as AlertRule) : null;
}

function invalidResponse(): MobileApiError {
  return new MobileApiError(200, "Geçersiz sunucu yanıtı.", "invalid_response");
}

export function parseAlertRules(value: unknown): AlertRule[] {
  if (!Array.isArray(value)) throw invalidResponse();
  return value.map(parseAlertRule).filter((rule) => rule !== null);
}

/** Fired alerts, newest first; the website's test notifications are not alerts. */
export function parseTriggered(value: unknown): AlertDelivery[] {
  if (!Array.isArray(value)) throw invalidResponse();
  return value.filter(
    (item): item is AlertDelivery =>
      isRecord(item) && typeof item.id === "string" && typeof item.title === "string" && item.kind !== "test",
  );
}

// ---------------------------------------------------------------------------
// API
// ---------------------------------------------------------------------------

export type AlertRequest = <T>(
  path: string,
  options?: JsonRequestOptions & { idempotencyKey?: string },
) => Promise<T>;

export function inputFromRule(rule: AlertRule): AlertRuleInput {
  const { ticker, kind, threshold, direction, repeat, hysteresis_pct, min_severity, enabled } = rule;
  return { ticker, kind, threshold, direction, repeat, hysteresis_pct, min_severity, enabled };
}

/** Whether the stored rule already says what `input` asks for (the server rounds thresholds). */
export function ruleMatchesInput(rule: AlertRule, input: AlertRuleInput): boolean {
  const near = (a: number | null, b: number | null, step: number) =>
    a === null || b === null ? a === b : Math.abs(a - b) <= step;
  return (
    rule.ticker === input.ticker &&
    rule.kind === input.kind &&
    rule.direction === input.direction &&
    rule.repeat === input.repeat &&
    rule.min_severity === input.min_severity &&
    rule.enabled === input.enabled &&
    near(rule.hysteresis_pct, input.hysteresis_pct, 1e-6) &&
    near(rule.threshold, input.threshold, input.kind === "change_pct" ? 0.0051 : 0.000051)
  );
}

export type AlertConflict = { kind: "changed"; current: AlertRule } | { kind: "deleted" };

/** The server's side of a rejected edit or delete; `null` for every other failure. */
export function readAlertConflict(error: unknown): AlertConflict | null {
  if (!(error instanceof MobileApiError) || error.apiCode !== "version_conflict") return null;
  if (error.current === null) return { kind: "deleted" };
  const current = parseAlertRule(error.current);
  return current ? { kind: "changed", current } : null;
}

export function createAlertsApi(request: AlertRequest, newKey: () => string) {
  // A write whose answer was lost may have been applied. Repeating it with the same key makes
  // the server return the first result instead of a false conflict.
  const openKeys = new Map<string, string>();

  const call: AlertRequest = async (path, options) => {
    try {
      return await request(path, options);
    } catch (error) {
      if (error instanceof MobileApiError || isAbortError(error)) throw error;
      // The device key could not be read or saved; the native message is not for users.
      throw new MobileApiError(0, "Bu telefondaki alarm kaydına ulaşılamadı. Tekrar deneyin.", "invalid_response");
    }
  };

  const write = async (method: "POST" | "PUT" | "DELETE", path: string, body?: unknown): Promise<unknown> => {
    const attempt = JSON.stringify([method, path, body ?? null]);
    const idempotencyKey = openKeys.get(attempt) ?? newKey();
    openKeys.set(attempt, idempotencyKey);
    const result = await call<unknown>(path, { method, body, idempotencyKey });
    openKeys.delete(attempt);
    return result;
  };

  const saved = (value: unknown): AlertRule => {
    const rule = parseAlertRule(value);
    if (!rule) throw invalidResponse();
    return rule;
  };

  const update = async (rule: Pick<AlertRule, "id" | "version">, input: AlertRuleInput): Promise<AlertRule> => {
    try {
      return saved(await write("PUT", `/me/alerts/${encodeURIComponent(rule.id)}`, { ...input, version: rule.version }));
    } catch (error) {
      const conflict = readAlertConflict(error);
      // Someone (often our own lost request) already stored the same thing. A fired one-time
      // alert is the exception: saving it again is what sets it up anew.
      if (conflict?.kind === "changed" && conflict.current.state !== "done" && ruleMatchesInput(conflict.current, input)) {
        return conflict.current;
      }
      throw error;
    }
  };

  return {
    list: async (signal?: AbortSignal) => parseAlertRules(await call<unknown>("/me/alerts", { signal })),
    triggered: async (signal?: AbortSignal) =>
      parseTriggered(await call<unknown>(`/me/alerts/deliveries?limit=${DELIVERY_LIMIT}`, { signal })),
    /**
     * Keep `id` for every attempt from one form: when an earlier attempt did reach the server,
     * it answers with that rule, and changes made in the form since then are applied to it.
     */
    async create(id: string, input: AlertRuleInput): Promise<AlertRule> {
      const rule = saved(await write("POST", "/me/alerts", { ...input, id }));
      return ruleMatchesInput(rule, input) ? rule : update(rule, input);
    },
    update,
    setEnabled: (rule: AlertRule, enabled: boolean) => update(rule, { ...inputFromRule(rule), enabled }),
    async remove(rule: Pick<AlertRule, "id" | "version">): Promise<void> {
      await write("DELETE", `/me/alerts/${encodeURIComponent(rule.id)}?version=${rule.version}`);
    },
  };
}

export type AlertsApi = ReturnType<typeof createAlertsApi>;

/** The server checks alerts only while its notification service is configured. */
export async function fetchAlertsRunning(signal?: AbortSignal): Promise<boolean | null> {
  const config = await requestJson<{ enabled?: unknown } | null>("/push/config", { signal });
  return typeof config?.enabled === "boolean" ? config.enabled : null;
}

// ---------------------------------------------------------------------------
// List state
// ---------------------------------------------------------------------------

/** Results of writes the loaded list does not contain yet; `null` marks a deleted rule. */
export type RulePatches = Readonly<Record<string, AlertRule | null>>;

/** Newest rule first. */
export function mergeAlertRules(loaded: readonly AlertRule[], patches: RulePatches): AlertRule[] {
  const rules = new Map(loaded.map((rule) => [rule.id, rule]));
  for (const [id, patch] of Object.entries(patches)) {
    if (patch === null) rules.delete(id);
    else if ((rules.get(id)?.version ?? 0) <= patch.version) rules.set(id, patch);
  }
  return [...rules.values()].sort((a, b) => b.created_at.localeCompare(a.created_at) || a.id.localeCompare(b.id));
}

/** A one-time alert that fired is still "enabled" on the server but never fires again. */
export function isRuleOn(rule: AlertRule): boolean {
  return rule.enabled && rule.state !== "done";
}

// ---------------------------------------------------------------------------
// Form
// ---------------------------------------------------------------------------

export function alertFormFor(rule: AlertRule | null, ticker = ""): AlertFormValues {
  if (!rule) return emptyAlertForm(ticker);
  const form = formFromRule(rule);
  return { ...form, minSeverity: form.minSeverity === "INFO" ? "ALL" : form.minSeverity };
}

export function readAlertForm(values: AlertFormValues, base: AlertRule | null): ReturnType<typeof alertInputFromForm> {
  const parsed = alertInputFromForm(values);
  // The form has no field for it, so an edit must not reset it.
  if (parsed.ok && base) parsed.input.hysteresis_pct = base.hysteresis_pct;
  return parsed;
}

/** "isctr" → "ISCTR", also when the keyboard or the locale produces "İ". */
export function tickerInput(raw: string): string {
  return raw.trim().toLocaleUpperCase("tr-TR").replace(/İ/g, "I");
}

/** The price is already past the threshold, so the alert waits for it to come back first. */
export function isPastThreshold(input: AlertRuleInput, price: number | null | undefined): boolean {
  if (input.threshold === null || price === null || price === undefined || !Number.isFinite(price)) return false;
  if (input.kind === "price_above") return price >= input.threshold;
  if (input.kind === "price_below") return price <= input.threshold;
  return false;
}

// ---------------------------------------------------------------------------
// Texts
// ---------------------------------------------------------------------------

export const ALERT_KIND_LABELS: Record<AlertKind, string> = {
  price_above: "Fiyat üstüne çıkınca",
  price_below: "Fiyat altına inince",
  change_pct: "Günlük değişim",
  kap: "Yeni KAP bildirimi",
};

export const ALERT_FORM_ERRORS: Record<AlertFormError, string> = {
  ticker: "Geçerli bir hisse kodu girin (ör. THYAO).",
  "threshold-price": "0'dan büyük, 1.000.000'dan küçük bir fiyat girin.",
  "threshold-change": "%0,1 ile %50 arasında bir değer girin.",
};

const STATE_LABELS: Record<AlertState, string> = {
  active: "Açık",
  pending: "İlk fiyat bekleniyor",
  armed: "Kurulu",
  waiting_reset: "Fiyat eşiğin ötesinde, geri dönmesi bekleniyor",
  cooldown: "Çaldı, fiyatın geri dönmesi bekleniyor",
  done: "Çaldı, tek seferlik",
  disabled: "Kapalı",
};

/** As many decimals as the threshold has, at least `min` and at most `max`. */
function decimalsOf(value: number, min: number, max: number): number {
  for (let digits = min; digits < max; digits += 1) {
    if (Math.abs(Number(value.toFixed(digits)) - value) < 1e-9) return digits;
  }
  return max;
}

export function describeAlert(
  rule: Pick<AlertRuleInput, "kind" | "threshold" | "direction" | "min_severity">,
): string {
  if (rule.kind === "kap") {
    if (rule.min_severity === "HIGH") return "Önemli bir KAP bildirimi gelince";
    if (rule.min_severity === "WATCH") return "Takip edilmesi gereken veya önemli bir KAP bildirimi gelince";
    return "Yeni KAP bildirimi gelince";
  }
  if (rule.kind === "change_pct") {
    const pct = formatPercent(rule.threshold, rule.threshold === null ? 0 : decimalsOf(rule.threshold, 0, 2));
    if (rule.direction === "up") return `Günde en az ${pct} yükselince`;
    if (rule.direction === "down") return `Günde en az ${pct} düşünce`;
    return `Günde en az ${pct} yükselince veya düşünce`;
  }
  const price = formatPrice(rule.threshold, rule.threshold === null ? 2 : decimalsOf(rule.threshold, 2, 4));
  return rule.kind === "price_above" ? `${price} üstüne çıkınca` : `${price} altına inince`;
}

export function alertStatusText(rule: AlertRule): string {
  const state = rule.enabled ? STATE_LABELS[rule.state] ?? "Durum bilinmiyor" : STATE_LABELS.disabled;
  return rule.last_triggered_at ? `${state} · Son çalma: ${formatIstanbulDateTime(rule.last_triggered_at)}` : state;
}

/** Why a create, edit or delete failed, for the user. */
export function alertWriteErrorText(error: unknown): string {
  if (error instanceof MobileApiError && error.code === "http") {
    if (error.status === 422) return "Girilen değerler kabul edilmedi. Eşiği kontrol edip tekrar deneyin.";
    if (error.status >= 500) return "Sunucu şu anda yanıt vermiyor. Biraz sonra tekrar deneyin.";
  }
  return error instanceof MobileApiError
    ? describeApiFailure(error).message
    : "İşlem tamamlanamadı. Tekrar deneyin.";
}
