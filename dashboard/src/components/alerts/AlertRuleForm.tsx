"use client";

import { useId, useMemo, useState, type FormEvent } from "react";
import { foldTr } from "@/components/shared/search/fold";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatChangePercent, formatPercent, formatPrice } from "@/lib/format";
import { useLocale } from "@/lib/locale-context";
import { cn } from "@/lib/utils";
import {
  ALERT_KINDS,
  alertInputFromForm,
  parseDecimalInput,
  thresholdPosition,
  thresholdPresets,
  thresholdText,
  type AlertDirection,
  type AlertFormError,
  type AlertFormValues,
  type AlertKind,
  type AlertRuleInput,
} from "@/lib/alerts/model";
import { useAlertStock } from "./use-alerts";

const SELECT_CLASS =
  "h-8 w-full rounded-md border border-input bg-card px-2 text-base outline-none focus-visible:border-foreground/40 focus-visible:ring-2 focus-visible:ring-ring/25 md:text-ui pointer-coarse:h-11";
const LABEL_CLASS = "text-xs font-medium text-foreground";

/**
 * One form for creating and editing alert rules (Alarmlar page and the stock page
 * quick action). Validation mirrors the API; errors are tied to their field.
 */
export function AlertRuleForm({
  initial,
  lockTicker = false,
  currentPrice = null,
  currentChange = null,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial: AlertFormValues;
  lockTicker?: boolean;
  currentPrice?: number | null;
  currentChange?: number | null;
  submitLabel: string;
  onSubmit: (input: AlertRuleInput) => Promise<void>;
  onCancel?: () => void;
}) {
  const { t, locale } = useLocale();
  const id = useId();
  const [values, setValues] = useState<AlertFormValues>(initial);
  const [error, setError] = useState<AlertFormError | null>(null);
  const [busy, setBusy] = useState(false);

  const stock = useAlertStock(values.ticker, !lockTicker || currentPrice === null);
  const lastPrice = currentPrice ?? stock.price;
  const change = currentChange ?? stock.changePct;
  const decimalComma = locale !== "en";

  const set = <K extends keyof AlertFormValues>(key: K, value: AlertFormValues[K]) => {
    setValues((current) => ({ ...current, [key]: value }));
    setError(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const parsed = alertInputFromForm(values, decimalComma);
    // A code BIST does not have would be saved and never fire.
    const problem = !parsed.ok ? parsed.error : !lockTicker && stock.unknown ? "ticker" : null;
    if (!parsed.ok || problem) {
      setError(problem);
      document.getElementById(`${id}-${problem === "ticker" ? "ticker" : "threshold"}`)?.focus();
      return;
    }
    setBusy(true);
    try {
      await onSubmit(parsed.input);
    } finally {
      setBusy(false);
    }
  };

  const isPrice = values.kind === "price_above" || values.kind === "price_below";
  const typed = parseDecimalInput(values.threshold, decimalComma);
  const position = thresholdPosition(values.kind, typed, lastPrice);
  const presets = thresholdPresets(values.kind, lastPrice);
  const opposite = values.kind === "price_above" ? "price_below" : "price_above";
  const errorId = `${id}-error`;
  const errorLine = error ? (
    <p id={errorId} role="alert" className="text-xs text-destructive">
      {t(`alerts.error.${error}`)}
    </p>
  ) : null;
  const suggestions = useMemo(() => {
    const typed = foldTr(values.ticker);
    if (!typed || !stock.companies) return [];
    const byCode = stock.companies.filter((item) => item.symbol.toLowerCase().startsWith(typed));
    const byName = stock.companies.filter((item) => !byCode.includes(item) && foldTr(item.name ?? "").includes(typed));
    return [...byCode, ...byName].slice(0, 12);
  }, [stock.companies, values.ticker]);

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <div className={cn("grid items-start gap-3", !lockTicker && "sm:grid-cols-2")}>
        {!lockTicker ? (
          <div className="space-y-1">
            <label htmlFor={`${id}-ticker`} className={LABEL_CLASS}>
              {t("alerts.fieldTicker")}
            </label>
            <Input
              id={`${id}-ticker`}
              value={values.ticker}
              autoCapitalize="characters"
              autoComplete="off"
              spellCheck={false}
              maxLength={10}
              onChange={(event) => set("ticker", event.target.value.toUpperCase())}
              aria-invalid={error === "ticker" || undefined}
              aria-describedby={error === "ticker" ? errorId : `${id}-company`}
              list={`${id}-tickers`}
              placeholder="THYAO"
              className="font-mono uppercase placeholder:normal-case pointer-coarse:h-11"
            />
            {values.ticker.length > 0 ? (
              <datalist id={`${id}-tickers`}>
                {suggestions.map((item) => (
                  <option key={item.symbol} value={item.symbol}>
                    {item.name}
                  </option>
                ))}
              </datalist>
            ) : null}
            {error === "ticker" ? errorLine : stock.company ? (
              <p id={`${id}-company`} className="truncate text-2xs text-muted-foreground">
                {stock.company.name}
              </p>
            ) : null}
          </div>
        ) : null}
        <div className="space-y-1">
          <label htmlFor={`${id}-kind`} className={LABEL_CLASS}>
            {t("alerts.fieldKind")}
          </label>
          <select id={`${id}-kind`} value={values.kind} onChange={(event) => set("kind", event.target.value as AlertKind)} className={SELECT_CLASS}>
            {ALERT_KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {t(`alerts.kind.${kind}`)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {values.kind !== "kap" ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <label htmlFor={`${id}-threshold`} className={LABEL_CLASS}>
              {isPrice ? t("alerts.fieldPrice") : t("alerts.fieldChange")}
            </label>
            <Input
              id={`${id}-threshold`}
              inputMode="decimal"
              autoComplete="off"
              value={values.threshold}
              onChange={(event) => set("threshold", event.target.value)}
              aria-invalid={error === "threshold-price" || error === "threshold-change" || undefined}
              aria-describedby={[error && error !== "ticker" ? errorId : null, `${id}-hint`, position?.beyond ? `${id}-beyond` : null].filter(Boolean).join(" ")}
              className="font-mono pointer-coarse:h-11"
            />
            {error && error !== "ticker" ? errorLine : null}
            {presets.length > 0 ? (
              <div role="group" aria-label={t("alerts.presets")} className="flex flex-wrap gap-1.5 pt-1">
                {presets.map((preset) => (
                  <Button
                    key={preset.percent}
                    variant="chip"
                    size="xs"
                    aria-pressed={typed === preset.threshold}
                    onClick={() => set("threshold", thresholdText(preset.threshold, decimalComma))}
                    className="font-mono"
                  >
                    {isPrice ? formatChangePercent(preset.percent, 0) : formatPercent(preset.percent, 0)}
                  </Button>
                ))}
              </div>
            ) : null}
            <p id={`${id}-hint`} className="pt-0.5 text-2xs leading-snug text-muted-foreground">
              {isPrice && lastPrice !== null ? (
                <>
                  <span className="text-foreground">{t("alerts.currentPrice", { price: formatPrice(lastPrice) })}</span>
                  {position && !position.beyond ? ` · ${t("alerts.distance", { pct: formatChangePercent(position.distancePct, 1) })}` : null}
                </>
              ) : null}
              {!isPrice && change !== null ? t("alerts.currentChange", { pct: formatChangePercent(change) }) : null}
            </p>
          </div>
          {values.kind === "change_pct" ? (
            <div className="space-y-1">
              <label htmlFor={`${id}-direction`} className={LABEL_CLASS}>
                {t("alerts.fieldDirection")}
              </label>
              <select
                id={`${id}-direction`}
                value={values.direction}
                onChange={(event) => set("direction", event.target.value as AlertDirection)}
                className={SELECT_CLASS}
              >
                {(["both", "up", "down"] as const).map((direction) => (
                  <option key={direction} value={direction}>
                    {t(`alerts.direction.${direction}`)}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div className="flex items-start gap-2 sm:pt-6">
              <input
                id={`${id}-rearm`}
                type="checkbox"
                checked={values.rearm}
                onChange={(event) => set("rearm", event.target.checked)}
                aria-describedby={`${id}-rearm-hint`}
                className="mt-0.5 h-4 w-4 accent-foreground"
              />
              <div>
                <label htmlFor={`${id}-rearm`} className="text-ui text-foreground">
                  {t("alerts.fieldRearm")}
                </label>
                <p id={`${id}-rearm-hint`} className="text-2xs text-muted-foreground">
                  {t("alerts.rearmHint")}
                </p>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-1 sm:w-1/2 sm:pr-1.5">
          <label htmlFor={`${id}-severity`} className={LABEL_CLASS}>
            {t("alerts.fieldSeverity")}
          </label>
          <select
            id={`${id}-severity`}
            value={values.minSeverity}
            onChange={(event) => set("minSeverity", event.target.value as AlertFormValues["minSeverity"])}
            className={SELECT_CLASS}
          >
            {(["ALL", "WATCH", "HIGH"] as const).map((severity) => (
              <option key={severity} value={severity}>
                {t(`alerts.severity.${severity}`)}
              </option>
            ))}
          </select>
        </div>
      )}

      {position?.beyond && typed !== null && lastPrice !== null ? (
        <div id={`${id}-beyond`} role="status" className="space-y-2 rounded-md border border-warn/60 px-3 py-2.5 text-xs leading-relaxed text-foreground">
          <p>{t(`alerts.beyond.${values.kind as "price_above" | "price_below"}`, { price: formatPrice(lastPrice), threshold: formatPrice(typed) })}</p>
          <Button variant="outline" size="sm" onClick={() => set("kind", opposite)}>
            {t(`alerts.beyondSwitch.${opposite}`)}
          </Button>
        </div>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy}>
          {submitLabel}
        </Button>
        {onCancel ? (
          <Button variant="outline" onClick={onCancel} disabled={busy}>
            {t("alerts.cancel")}
          </Button>
        ) : null}
      </div>
    </form>
  );
}
