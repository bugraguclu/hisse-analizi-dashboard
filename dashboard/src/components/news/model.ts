import { formatMarketDate, parseDate } from "../../lib/format.ts";
import { safeExternalUrl } from "../../lib/url.ts";

/** Another outlet's article on the same story. */
export interface NewsCopy {
  title: string;
  url: string | null;
  source: string | null;
  publishedAt: string | null;
}

export interface NewsItem extends NewsCopy {
  /** Every tracked company the story concerns. */
  tickers: string[];
  /** Other outlets' articles on the same story (the item itself is the earliest). */
  also: NewsCopy[];
}

const TICKER = /^[A-Z0-9]{2,10}$/;

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function copy(value: unknown): NewsCopy | null {
  if (!value || typeof value !== "object") return null;
  const row = value as Record<string, unknown>;
  const title = text(row.title);
  if (!title) return null;
  return { title, url: safeExternalUrl(row.url), source: text(row.source), publishedAt: text(row.published_at) };
}

function time(item: NewsCopy): number {
  return parseDate(item.publishedAt)?.getTime() ?? 0;
}

/** `GET /news/{t}?hours=N`, `GET /news/latest` → `{ news: [{ title, url, source, published_at, tickers, also }] }`. */
export function parseNews(resp: unknown): NewsItem[] {
  const rows = resp && typeof resp === "object" ? (resp as Record<string, unknown>).news : null;
  const out: NewsItem[] = [];
  for (const row of Array.isArray(rows) ? rows : []) {
    const base = copy(row);
    if (!base) continue;
    const raw = row as Record<string, unknown>;
    out.push({
      ...base,
      tickers: (Array.isArray(raw.tickers) ? raw.tickers : []).filter((t): t is string => typeof t === "string" && TICKER.test(t)),
      also: (Array.isArray(raw.also) ? raw.also : []).map(copy).filter((c): c is NewsCopy => c !== null),
    });
  }
  return out.sort((a, b) => time(b) - time(a));
}

export interface NewsDay {
  /** Istanbul calendar day, e.g. "19 Ara 2026"; "" for undated items. */
  key: string;
  items: NewsItem[];
}

/** Items (newest first) grouped by Istanbul calendar day. */
export function groupByDay(items: readonly NewsItem[]): NewsDay[] {
  const days: NewsDay[] = [];
  for (const item of items) {
    const date = parseDate(item.publishedAt);
    const key = date ? formatMarketDate(date, "date") : "";
    const last = days[days.length - 1];
    if (last && last.key === key) last.items.push(item);
    else days.push({ key, items: [item] });
  }
  return days;
}
