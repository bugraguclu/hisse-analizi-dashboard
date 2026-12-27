"use client";

import { useCallback, useId, useState, useSyncExternalStore } from "react";
import { Wallet, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { parseTypedDecimal } from "@/components/tarama/model";
import { formatNumber } from "@/lib/format";
import { WORKSPACE_STORAGE_EVENT } from "@/lib/local-store/storage";
import { reportUnsaved } from "@/lib/local-store/unsaved";
import { useChartI18n } from "./i18n";

/** The viewer's average cost per symbol, in lira, kept in this browser only. */
const KEY_PREFIX = "hisse.chart.cost.";
const listeners = new Set<() => void>();
/** Costs the browser refused to store; they still draw their line until the tab closes. `null` = removed. */
const memory = new Map<string, number | null>();

function subscribe(onChange: () => void) {
  listeners.add(onChange);
  // Another tab or a restored backup wrote the stored value: it is the newer one.
  const onStored = (event: Event) => {
    if (event instanceof StorageEvent && event.key !== null && !event.key.startsWith(KEY_PREFIX)) return;
    memory.clear();
    onChange();
  };
  window.addEventListener("storage", onStored);
  window.addEventListener(WORKSPACE_STORAGE_EVENT, onStored);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onStored);
    window.removeEventListener(WORKSPACE_STORAGE_EVENT, onStored);
  };
}

export function useCostPref(symbol: string): [number | null, (cost: number | null) => void] {
  const key = `${KEY_PREFIX}${symbol}`;
  const read = useCallback(() => {
    if (memory.has(key)) return memory.get(key) ?? null;
    try {
      const raw = window.localStorage.getItem(key);
      const value = raw === null ? NaN : Number(raw);
      return Number.isFinite(value) && value > 0 ? value : null;
    } catch {
      return null;
    }
  }, [key]);
  const cost = useSyncExternalStore(subscribe, read, () => null);
  const write = useCallback(
    (next: number | null) => {
      try {
        if (next === null) window.localStorage.removeItem(key);
        else window.localStorage.setItem(key, String(next));
        memory.delete(key);
      } catch {
        memory.set(key, next);
        reportUnsaved();
      }
      listeners.forEach((listener) => listener());
    },
    [key],
  );
  return [cost, write];
}

/** Two decimals like every price, up to four when the viewer typed them (an average is rarely round). */
function costDecimals(cost: number): number {
  return [2, 3].find((digits) => Math.abs(cost - Number(cost.toFixed(digits))) < 1e-9) ?? 4;
}

/** Row under the toolbar: "Ortalama maliyetiniz (TL) [____] Kaydet · Kaldır". */
export function CostEditor({
  cost,
  lira,
  onSave,
  onClose,
}: {
  cost: number | null;
  /** The chart shows lira: only there is the cost line drawn. */
  lira: boolean;
  onSave: (cost: number | null) => void;
  onClose: () => void;
}) {
  const { t, locale } = useChartI18n();
  const inputId = useId();
  const [text, setText] = useState(cost !== null ? formatNumber(cost, costDecimals(cost)) : "");
  const [invalid, setInvalid] = useState(false);
  return (
    <form
      className="-mt-1 flex flex-wrap items-center gap-2 rounded-md border border-border px-2.5 py-1.5 text-2xs"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}
      onSubmit={(event) => {
        event.preventDefault();
        const value = parseTypedDecimal(text, locale !== "en");
        if (value === null || !(value > 0)) {
          setInvalid(true);
          return;
        }
        onSave(value);
        onClose();
      }}
    >
      <Wallet aria-hidden className="h-3.5 w-3.5 text-muted-foreground" />
      <label htmlFor={inputId} className="text-muted-foreground">
        {t("cost.prompt")}
      </label>
      <Input
        id={inputId}
        autoFocus
        inputMode="decimal"
        autoComplete="off"
        value={text}
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? `${inputId}-error` : undefined}
        onChange={(event) => {
          setText(event.target.value);
          setInvalid(false);
        }}
        className="h-6 w-24 px-1.5 font-mono md:text-xs"
      />
      <Button type="submit" variant="outline" size="xs">
        {t("cost.save")}
      </Button>
      {cost !== null ? (
        <Button
          variant="ghost"
          size="xs"
          onClick={() => {
            onSave(null);
            onClose();
          }}
        >
          {t("cost.clear")}
        </Button>
      ) : null}
      {invalid ? (
        <span id={`${inputId}-error`} role="alert" className="text-2xs text-destructive">
          {t("cost.invalid")}
        </span>
      ) : (
        <span className="text-2xs text-muted-foreground">{t(lira ? "cost.note" : "cost.liraNote")}</span>
      )}
      <Button variant="ghost" size="icon-xs" touch="area" onClick={onClose} aria-label={t("cost.close")} className="ml-auto">
        <X aria-hidden />
      </Button>
    </form>
  );
}
