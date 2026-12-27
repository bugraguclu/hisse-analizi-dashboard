/**
 * Alert rule types (mirror of src/schemas/alerts.py) and pure form helpers.
 */

export type AlertKind = "price_above" | "price_below" | "change_pct" | "kap";
export type AlertRepeat = "once" | "rearm";
export type AlertDirection = "up" | "down" | "both";
export type AlertSeverity = "INFO" | "WATCH" | "HIGH";
export type AlertState = "active" | "pending" | "armed" | "waiting_reset" | "cooldown" | "done" | "disabled";

export const ALERT_KINDS: readonly AlertKind[] = ["price_above", "price_below", "change_pct", "kap"];

export interface AlertRule {
  id: string;
  ticker: string;
  company_name?: string | null;
  kind: AlertKind;
  threshold: number | null;
  direction: AlertDirection | null;
  repeat: AlertRepeat;
  hysteresis_pct: number;
  min_severity: AlertSeverity | null;
  enabled: boolean;
  state: AlertState;
  trigger_count: number;
  last_triggered_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface AlertDelivery {
  id: string;
  rule_id: string | null;
  kind: string;
  ticker: string | null;
  title: string;
  body: string;
  url: string;
  status: "pending" | "processing" | "sent" | "failed" | "skipped";
  sent_count: number;
  created_at: string;
  sent_at: string | null;
}

/** Body of POST /me/alerts and PUT /me/alerts/{id} (without `id`/`version`). */
export interface AlertRuleInput {
  ticker: string;
  kind: AlertKind;
  threshold: number | null;
  direction: AlertDirection | null;
  repeat: AlertRepeat;
  hysteresis_pct: number;
  min_severity: AlertSeverity | null;
  enabled: boolean;
}

export interface AlertFormValues {
  ticker: string;
  kind: AlertKind;
  /** Raw text from the input: Turkish users type "312,50". */
  threshold: string;
  direction: AlertDirection;
  rearm: boolean;
  minSeverity: AlertSeverity | "ALL";
  enabled: boolean;
}

export type AlertFormError = "ticker" | "threshold-price" | "threshold-change";

const TICKER_RE = /^[A-Z0-9]{2,10}$/;

/**
 * "1.234,50" / "1234.5" / "1 234,5" → number; null when it is not a plain decimal. "1.250" is
 * one thousand two hundred and fifty where the comma is the decimal mark, "1,250" where it is not.
 * With both marks present ("1,234.50", "1.234,50") the last one is the decimal mark in every language.
 */
export function parseDecimalInput(raw: string, decimalComma = true): number | null {
  const compact = raw.trim().replace(/[\s ]/g, "");
  if (!compact) return null;
  let normalized = compact;
  if (/^[1-9]\d{0,2}([.,]\d{3})+$/.test(compact) && compact.includes(decimalComma ? "." : ",") && !compact.includes(decimalComma ? "," : ".")) {
    normalized = compact.replace(/[.,]/g, "");
  } else if (compact.includes(",") && compact.lastIndexOf(".") > compact.lastIndexOf(",")) {
    normalized = compact.replace(/,/g, "");
  } else if (compact.includes(",")) normalized = compact.replace(/\./g, "").replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(normalized)) return null;
  const value = Number(normalized);
  return Number.isFinite(value) ? value : null;
}

export function emptyAlertForm(ticker = "", kind: AlertKind = "price_above"): AlertFormValues {
  return { ticker, kind, threshold: "", direction: "both", rearm: false, minSeverity: "ALL", enabled: true };
}

export function formFromRule(rule: AlertRule, decimalComma = true): AlertFormValues {
  const threshold = rule.threshold === null ? "" : thresholdText(rule.threshold, decimalComma);
  return {
    ticker: rule.ticker,
    kind: rule.kind,
    threshold,
    direction: rule.direction ?? "both",
    rearm: rule.repeat === "rearm",
    minSeverity: rule.min_severity ?? "ALL",
    enabled: rule.enabled,
  };
}

/** The API body that recreates a rule: pausing it, or bringing a deleted one back. */
export function inputFromRule(rule: AlertRule): AlertRuleInput {
  const { ticker, kind, threshold, direction, repeat, hysteresis_pct, min_severity, enabled } = rule;
  return { ticker, kind, threshold, direction, repeat, hysteresis_pct, min_severity, enabled };
}

/** Two rules that would notify about exactly the same thing. */
export function sameAlert(a: AlertRuleInput, b: AlertRuleInput): boolean {
  if (a.ticker !== b.ticker || a.kind !== b.kind) return false;
  if (a.kind === "kap") return (a.min_severity ?? "INFO") === (b.min_severity ?? "INFO");
  return a.threshold === b.threshold && (a.kind !== "change_pct" || (a.direction ?? "both") === (b.direction ?? "both"));
}

/** Prices have two decimals on BIST; a third one would only look like a rounding error later. */
const twoDecimals = (value: number): number => Math.round((value + Number.EPSILON) * 100) / 100;

export interface ThresholdPosition {
  /** The price is already at or past the threshold: the alert cannot fire before it comes back. */
  beyond: boolean;
  /** Move from the last price to the threshold, in percent (negative: the threshold is lower). */
  distancePct: number;
}

/** Where a price alert stands next to the last price; null for other kinds or without a price. */
export function thresholdPosition(kind: AlertKind, threshold: number | null, last: number | null): ThresholdPosition | null {
  if ((kind !== "price_above" && kind !== "price_below") || threshold === null || last === null || !(last > 0)) return null;
  return {
    beyond: kind === "price_above" ? last >= threshold : last <= threshold,
    distancePct: ((threshold - last) / last) * 100,
  };
}

export interface ThresholdPreset {
  /** Signed percent from the last price, or the daily-change threshold itself. */
  percent: number;
  threshold: number;
}

const PRICE_STEPS = [3, 5, 10, 20];
const CHANGE_STEPS = [2, 3, 5, 9];

/** One-tap thresholds: steps away from the last price in the alert's direction, or common daily moves. */
export function thresholdPresets(kind: AlertKind, last: number | null): ThresholdPreset[] {
  if (kind === "change_pct") return CHANGE_STEPS.map((percent) => ({ percent, threshold: percent }));
  if (kind === "kap" || last === null || !(last > 0)) return [];
  const sign = kind === "price_above" ? 1 : -1;
  return PRICE_STEPS.map((step) => ({ percent: sign * step, threshold: twoDecimals(last * (1 + (sign * step) / 100)) })).filter(
    (preset) => preset.threshold > 0 && preset.threshold !== last,
  );
}

/** A threshold as the user would type it: "354,11" where the comma is the decimal mark. */
export function thresholdText(value: number, decimalComma = true): string {
  return decimalComma ? String(value).replace(".", ",") : String(value);
}

/** Validated API body, or the first field error (the server validates again). */
export function alertInputFromForm(values: AlertFormValues, decimalComma = true): { ok: true; input: AlertRuleInput } | { ok: false; error: AlertFormError } {
  const ticker = values.ticker.trim().toLocaleUpperCase("tr-TR").replace(/İ/g, "I");
  if (!TICKER_RE.test(ticker)) return { ok: false, error: "ticker" };
  const base = { ticker, kind: values.kind, hysteresis_pct: 1, enabled: values.enabled };
  if (values.kind === "price_above" || values.kind === "price_below") {
    const typed = parseDecimalInput(values.threshold, decimalComma);
    const threshold = typed === null ? null : twoDecimals(typed);
    if (threshold === null || threshold <= 0 || threshold >= 1_000_000) return { ok: false, error: "threshold-price" };
    return {
      ok: true,
      input: { ...base, threshold, direction: null, repeat: values.rearm ? "rearm" : "once", min_severity: null },
    };
  }
  if (values.kind === "change_pct") {
    const typed = parseDecimalInput(values.threshold, decimalComma);
    const threshold = typed === null ? null : twoDecimals(typed);
    if (threshold === null || threshold < 0.1 || threshold > 50) return { ok: false, error: "threshold-change" };
    return { ok: true, input: { ...base, threshold, direction: values.direction, repeat: "rearm", min_severity: null } };
  }
  return {
    ok: true,
    input: {
      ...base,
      threshold: null,
      direction: null,
      repeat: "rearm",
      min_severity: values.minSeverity === "ALL" ? null : values.minSeverity,
    },
  };
}

/** Optimistic local copy of a rule before the server has answered (offline creation/edit). */
export function provisionalRule(id: string, input: AlertRuleInput, previous: AlertRule | null, nowIso: string): AlertRule {
  return {
    id,
    ticker: input.ticker,
    company_name: previous?.ticker === input.ticker ? previous.company_name ?? null : null,
    kind: input.kind,
    threshold: input.threshold,
    direction: input.direction,
    repeat: input.repeat,
    hysteresis_pct: input.hysteresis_pct,
    min_severity: input.min_severity,
    enabled: input.enabled,
    state: !input.enabled ? "disabled" : input.kind === "kap" || input.kind === "change_pct" ? "active" : "pending",
    trigger_count: 0,
    last_triggered_at: null,
    version: previous?.version ?? 0,
    created_at: previous?.created_at ?? nowIso,
    updated_at: nowIso,
  };
}
