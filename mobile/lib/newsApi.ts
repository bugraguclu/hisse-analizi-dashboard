/** Latest company news (`GET /news/latest`); parsing and day grouping are shared with the web. */

import { type NewsCopy, type NewsItem, parseNews } from "../../dashboard/src/components/news/model.ts";
import { formatMarketDate, parseDate } from "../../dashboard/src/lib/format.ts";
import { MobileApiError, requestJson } from "./api.ts";

/** Time ranges of the news screen; the endpoint accepts at most 168 hours. */
export const NEWS_WINDOWS = [
  { id: "24", label: "24 saat" },
  { id: "72", label: "3 gün" },
  { id: "168", label: "7 gün" },
] as const;

export type NewsWindow = (typeof NEWS_WINDOWS)[number]["id"];

/** The endpoint's own maximum. */
export const NEWS_LIMIT = 200;

export interface LatestNews {
  items: NewsItem[];
  /** Older stories of the window were left out. */
  truncated: boolean;
}

export async function fetchLatestNews(window: NewsWindow, signal?: AbortSignal): Promise<LatestNews> {
  const raw = await requestJson<{ news?: unknown; truncated?: unknown } | null>(`/news/latest?hours=${window}&limit=${NEWS_LIMIT}`, {
    signal,
  });
  // parseNews reads a broken body as "no news", which would hide the failure.
  if (!Array.isArray(raw?.news)) {
    throw new MobileApiError(200, "Geçersiz sunucu yanıtı.", "invalid_response");
  }
  const items = parseNews(raw);
  // Servers without the flag only show a cut by filling the limit.
  return { items, truncated: typeof raw.truncated === "boolean" ? raw.truncated : items.length >= NEWS_LIMIT };
}

const DAY_MS = 86_400_000;

/** Heading of a `groupByDay` group: "Bugün", "Dün", else the Istanbul date it is keyed by. */
export function newsDayTitle(key: string, now: number): string {
  if (!key) return "Tarihi belirtilmemiş";
  if (key === formatMarketDate(now, "date")) return "Bugün";
  if (key === formatMarketDate(now - DAY_MS, "date")) return "Dün";
  return key;
}

/** Time of an article listed under a story's day heading; the day is added when it is another one. */
export function newsCopyTime(copy: NewsCopy, story: NewsCopy): string | null {
  const published = parseDate(copy.publishedAt);
  if (!published) return null;
  const sameDay = formatMarketDate(published, "date") === formatMarketDate(story.publishedAt, "date");
  return formatMarketDate(published, sameDay ? "time" : "dayMonthTime");
}
