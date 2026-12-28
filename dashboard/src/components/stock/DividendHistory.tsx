"use client";

import { useState } from "react";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { useNow } from "@/hooks/use-now";
import { formatCompact, formatDay, formatNumber, formatPercent } from "@/lib/format";
import { useCompanySector, useDividends, useFastInfo, useQuote } from "./hooks";
import { useStockI18n } from "./i18n";
import { trailingDividendYield } from "./parsers";
import { useSectorName } from "./sector-ui";
import { cn } from "@/lib/utils";
import { usePanel, useSlotted } from "@/components/workspace/panel";
import { SectionCard, SectionEmpty, SectionError, SectionSkeleton, ShowAllButton, TABLE_FRAME, TABLE_SCROLLER } from "./ui";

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
  // On a phone the net amount (gross less withholding tax) makes room for the rest of the table.
  const netHidden = slotted ? narrowHidden : "@max-sm:hidden";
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
          <ScrollRegion aria-label={t("div.title")} frameClassName={TABLE_FRAME} className={TABLE_SCROLLER}>
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border/50 text-2xs text-muted-foreground">
                  <th scope="col" className="py-2 pl-4 pr-3 text-left align-bottom font-semibold">{t("div.date")}</th>
                  <th scope="col" className="align-bottom px-2 py-2 @md:px-3 text-right font-semibold">{t("div.gross")}</th>
                  <th scope="col" className={cn("align-bottom px-2 py-2 @md:px-3 text-right font-semibold", netHidden)}>{t("div.net")}</th>
                  <th scope="col" className={cn("align-bottom px-2 py-2 @md:px-3 text-right font-semibold", narrowHidden)}>{t("div.grossRate")}</th>
                  <th scope="col" className="align-bottom py-2 pl-2 pr-4 @md:pl-3 text-right font-semibold">{t("div.total")}</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((d) => (
                  <tr key={`${d.date}-${d.grossPerShare}`} className="border-b border-border/20 last:border-b-0 transition-colors hover:bg-row-hover">
                    <th scope="row" className="whitespace-nowrap py-2 pl-4 pr-3 text-left font-mono font-normal text-muted-foreground">
                      {formatDay(d.date)}
                      {now !== null && d.time > now ? (
                        <span className="ml-1.5 rounded bg-warn/10 px-1.5 py-0.5 font-sans text-2xs font-semibold text-warn">{t("div.upcoming")}</span>
                      ) : null}
                    </th>
                    <td className="whitespace-nowrap px-2 py-2 @md:px-3 text-right font-mono font-semibold tabular-nums text-foreground">{perShare(d.grossPerShare)}</td>
                    <td className={cn("whitespace-nowrap px-2 py-2 @md:px-3 text-right font-mono tabular-nums text-foreground/85", netHidden)}>{perShare(d.netPerShare)}</td>
                    <td className={cn("whitespace-nowrap px-2 py-2 @md:px-3 text-right font-mono tabular-nums text-foreground/85", narrowHidden)}>{formatPercent(d.grossRate)}</td>
                    <td className="whitespace-nowrap py-2 pl-2 pr-4 @md:pl-3 text-right font-mono tabular-nums text-foreground/85">{formatCompact(d.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
          {!fill && dividends.length > VISIBLE_ROWS ? (
            <ShowAllButton expanded={expanded} count={dividends.length} onToggle={() => setExpanded((v) => !v)} className="mt-3" />
          ) : null}
        </>
      )}
    </SectionCard>
  );
}
