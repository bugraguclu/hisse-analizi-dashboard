"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, ChevronDown } from "lucide-react";
import { formatMarketDate, parseDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { groupByDay, type NewsCopy, type NewsItem } from "./model";

export interface NewsListLabels {
  today: string;
  yesterday: string;
  opensInNewTab: string;
  /** "+2 kaynak" */
  moreSources: (count: number) => string;
  /** Accessible name of the same button. */
  moreSourcesLabel: (count: number) => string;
}

const DAY_MS = 86_400_000;
const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

function Clock({ item }: { item: NewsCopy }) {
  const published = parseDate(item.publishedAt);
  if (!published) return <span />;
  return (
    <time dateTime={published.toISOString()} title={formatMarketDate(published, "dateTime")} className="whitespace-nowrap pt-px text-[11px] tabular-nums text-muted-foreground">
      {formatMarketDate(published, "time")}
    </time>
  );
}

function NewsRow({ item, labels, hideTicker }: { item: NewsItem; labels: NewsListLabels; hideTicker?: string }) {
  const [open, setOpen] = useState(false);
  const tickers = item.tickers.filter((ticker) => ticker !== hideTicker).slice(0, 4);

  return (
    <li className="grid grid-cols-[2.5rem_minmax(0,1fr)] items-start gap-x-3 px-4 py-2.5">
      <Clock item={item} />
      <div className="min-w-0">
        {item.url ? (
          <a href={item.url} target="_blank" rel="noopener noreferrer" className={cn("group flex items-start gap-1.5 rounded-sm text-[13px] leading-snug text-foreground hover:underline", FOCUS)}>
            <span className="line-clamp-2 min-w-0" title={item.title}>{item.title}</span>
            <ArrowUpRight aria-hidden className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground transition-colors group-hover:text-foreground" />
            <span className="sr-only">{labels.opensInNewTab}</span>
          </a>
        ) : (
          <span className="line-clamp-2 text-[13px] leading-snug text-foreground" title={item.title}>{item.title}</span>
        )}
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted-foreground">
          {item.source ? <span className="max-w-[12rem] truncate" title={item.source}>{item.source}</span> : null}
          {item.also.length > 0 ? (
            <button
              type="button"
              aria-expanded={open}
              aria-label={labels.moreSourcesLabel(item.also.length)}
              onClick={() => setOpen((value) => !value)}
              className={cn("inline-flex items-center gap-0.5 rounded-sm font-medium text-foreground/80 hover:text-foreground pointer-coarse:min-h-11", FOCUS)}
            >
              {labels.moreSources(item.also.length)}
              <ChevronDown aria-hidden className={cn("h-3 w-3 transition-transform", open && "rotate-180")} />
            </button>
          ) : null}
          {tickers.map((ticker) => (
            <Link key={ticker} href={`/hisse/${encodeURIComponent(ticker)}`} className={cn("rounded-sm bg-muted px-1.5 py-px font-mono text-[10px] font-semibold text-foreground hover:bg-muted/70", FOCUS)}>
              {ticker}
            </Link>
          ))}
        </div>
        {open ? (
          <ul className="mt-1.5 space-y-1 border-l border-border pl-2.5">
            {item.also.map((other, index) => (
              <li key={other.url ?? `${other.title}-${index}`} className="text-[12px] leading-snug">
                {other.source ? <span className="text-muted-foreground">{other.source}: </span> : null}
                {other.url ? (
                  <a href={other.url} target="_blank" rel="noopener noreferrer" className={cn("rounded-sm text-foreground hover:underline", FOCUS)}>
                    {other.title}
                    <span className="sr-only"> {labels.opensInNewTab}</span>
                  </a>
                ) : (
                  <span className="text-foreground">{other.title}</span>
                )}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </li>
  );
}

/** Stories grouped under day headings; copies of a story sit behind "+N kaynak". */
export function NewsList({
  items,
  now,
  labels,
  hideTicker,
}: {
  items: readonly NewsItem[];
  /** Current time once mounted (null on the server render): names "today" and "yesterday". */
  now: number | null;
  labels: NewsListLabels;
  /** The page's own ticker: not repeated as a chip on every row. */
  hideTicker?: string;
}) {
  const today = now !== null ? formatMarketDate(now, "date") : null;
  const yesterday = now !== null ? formatMarketDate(now - DAY_MS, "date") : null;
  return (
    <div>
      {groupByDay(items).map((day) => (
        <section key={day.key || "undated"}>
          {day.key ? (
            <h4 className="border-b border-border bg-muted/30 px-4 py-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
              {day.key === today ? labels.today : day.key === yesterday ? labels.yesterday : day.key}
            </h4>
          ) : null}
          <ul className="divide-y divide-border border-b border-border last:border-b-0">
            {day.items.map((item, index) => (
              <NewsRow key={item.url ?? `${item.title}-${index}`} item={item} labels={labels} hideTicker={hideTicker} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
