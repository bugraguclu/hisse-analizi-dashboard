"use client";

import { useState } from "react";
import { useNow } from "@/hooks/use-now";
import { formatCompact, formatDay, formatNumber, formatPercent } from "@/lib/format";
import { useCompanySector, useDividends, useFastInfo, useQuote } from "./hooks";
import { useStockI18n } from "./i18n";
import { trailingDividendYield } from "./parsers";
import { useSectorName } from "./sector-ui";
import { cn } from "@/lib/utils";
import { usePanel, useSlotted } from "@/components/workspace/panel";
import { SectionCard, SectionEmpty, SectionError, SectionSkeleton } from "./ui";

const VISIBLE_ROWS = 8;

/** TL per share with up to 4 decimals (dividends like 0,1444 TL). */
function perShare(value: number | null): string {
  if (value == null) return formatNumber(null);
  return formatNumber(value, value < 1 ? 4 : 3);
}

/**
 * Cash dividends from İş Yatırım: gross/net TL per share, gross rate on
 * nominal value and total payout. Trailing yield = gross dividends paid in
 * the last 12 months / current price, next to the median yield of the KAP
 * sector's dividend payers (Hisse Tarama data).
 */
export function DividendHistory({ ticker }: { ticker: string }) {
  const { t } = useStockI18n();
  const now = useNow();
  const [expanded, setExpanded] = useState(false);
  // In a layout slot the whole table is there to scroll, so a taller card simply shows more of it.
  const { fill } = usePanel();
  const slotted = useSlotted();
  // A narrow slot keeps date, gross amount and total, and drops the two derived columns rather than scroll sideways.
  const narrowHidden = slotted ? "@max-md:hidden" : undefined;
  const dividendsQ = useDividends(ticker);
  const { quote } = useQuote(ticker);
  const shares = useFastInfo(ticker).data?.shares ?? null;
  const sectorQ = useCompanySector(ticker);
  const sectorName = useSectorName(sectorQ.data);
  const dividends = dividendsQ.data ?? [];
  const trailing = now !== null ? trailingDividendYield(dividends, quote?.last ?? null, now, shares) : null;
  const lastPaid = now !== null ? (dividends.find((d) => d.time <= now) ?? null) : null;
  const visible = expanded || fill ? dividends : dividends.slice(0, VISIBLE_ROWS);
  // Payers only: in most sectors fewer than half the companies pay, zeros would pull the median to 0.
  const sectorStat = sectorQ.data?.metrics.dividend_yield;
  const sectorLine =
    sectorName && sectorStat && sectorStat.reported > 0 ? (
      <span title={sectorStat.median != null ? t("sector.subTitlePayers", { sector: sectorName, count: sectorStat.count }) : undefined}>
        {sectorStat.median != null
          ? t("div.sectorMedian", { value: formatPercent(sectorStat.median), count: sectorStat.count, total: sectorStat.reported })
          : t("div.sectorPayersOnly", { count: sectorStat.count, total: sectorStat.reported })}
      </span>
    ) : null;

  return (
    <SectionCard title={t("div.title")} footer={t("div.footer")}>
      {dividendsQ.isPending ? (
        <SectionSkeleton rows={6} />
      ) : dividendsQ.isError ? (
        <SectionError error={dividendsQ.error} onRetry={() => void dividendsQ.refetch()} />
      ) : dividends.length === 0 ? (
        <SectionEmpty message={t("div.empty")} hint={sectorLine ?? undefined} />
      ) : (
        <>
          {trailing && trailing.count > 0 ? (
            <div className="mb-4 flex flex-wrap items-baseline gap-x-4 gap-y-1 rounded-md bg-surface p-3 text-xs">
              <span className="text-muted-foreground">{t("div.trailingYield")}</span>
              <span className="font-mono text-sm font-bold tabular-nums text-foreground">{formatPercent(trailing.yieldPct)}</span>
              <span className="text-muted-foreground">{t("div.trailingPerShare", { amount: perShare(trailing.perShare) })}</span>
              {sectorLine ? <span className="basis-full text-muted-foreground">{sectorLine}</span> : null}
            </div>
          ) : trailing ? (
            <div className="mb-4 space-y-1 text-xs text-muted-foreground">
              <p>{lastPaid ? t("div.noTrailing", { date: formatDay(lastPaid.date) }) : t("div.noPaid")}</p>
              {sectorLine ? <p>{sectorLine}</p> : null}
            </div>
          ) : sectorLine ? (
            <p className="mb-4 text-xs text-muted-foreground">{sectorLine}</p>
          ) : null}
          <div role="region" aria-label={t("div.title")} tabIndex={0} className="relative -mx-4 overflow-x-auto overflow-y-hidden scrollbar-thin sm:-mx-5 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring">
            <table className={cn("w-full text-xs", slotted ? "@md:min-w-[30rem]" : "min-w-[30rem]")}>
              <thead>
                <tr className="border-b border-border/50 text-[11px] text-muted-foreground">
                  <th scope="col" className="py-2 pl-4 pr-3 text-left font-semibold sm:pl-5">{t("div.date")}</th>
                  <th scope="col" className="px-3 py-2 text-right font-semibold">{t("div.gross")}</th>
                  <th scope="col" className={cn("px-3 py-2 text-right font-semibold", narrowHidden)}>{t("div.net")}</th>
                  <th scope="col" className={cn("px-3 py-2 text-right font-semibold", narrowHidden)}>{t("div.grossRate")}</th>
                  <th scope="col" className="py-2 pl-3 pr-4 text-right font-semibold sm:pr-5">{t("div.total")}</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((d) => (
                  <tr key={`${d.date}-${d.grossPerShare}`} className="border-b border-border/20 transition-colors hover:bg-muted/20">
                    <th scope="row" className="whitespace-nowrap py-2 pl-4 pr-3 text-left font-mono font-normal text-muted-foreground sm:pl-5">
                      {formatDay(d.date)}
                      {now !== null && d.time > now ? (
                        <span className="ml-1.5 rounded bg-warn/10 px-1.5 py-0.5 font-sans text-[9px] font-semibold text-warn">{t("div.upcoming")}</span>
                      ) : null}
                    </th>
                    <td className="px-3 py-2 text-right font-mono font-semibold tabular-nums text-foreground">{perShare(d.grossPerShare)}</td>
                    <td className={cn("px-3 py-2 text-right font-mono tabular-nums text-foreground/85", narrowHidden)}>{perShare(d.netPerShare)}</td>
                    <td className={cn("px-3 py-2 text-right font-mono tabular-nums text-foreground/85", narrowHidden)}>{formatPercent(d.grossRate)}</td>
                    <td className="py-2 pl-3 pr-4 text-right font-mono tabular-nums text-foreground/85 sm:pr-5">{formatCompact(d.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!fill && dividends.length > VISIBLE_ROWS ? (
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setExpanded((v) => !v)}
              className="mt-3 inline-flex items-center rounded-sm text-[11px] font-semibold text-primary motion-press-subtle hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring pointer-coarse:min-h-11"
            >
              {expanded ? t("common.showLess") : t("common.showAllCount", { count: dividends.length })}
            </button>
          ) : null}
        </>
      )}
    </SectionCard>
  );
}
