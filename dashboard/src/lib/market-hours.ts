/**
 * Borsa İstanbul session helpers. Everything is computed on the
 * Europe/Istanbul wall clock, independent of the viewer's time zone.
 *
 * Equity market: continuous trading 10:00–18:00 (closing auction until
 * ~18:10), on half days 10:00–12:30 (12:40), Monday–Friday. Holidays, half days,
 * closures and halts come from the exchange's calendar (market-calendar.ts). As a
 * second line of defence, pass the latest quote timestamp to getMarketStatus(): a
 * feed that has not ticked today (or went quiet) reads as "no trading".
 */

import { MARKET_TIME_ZONE, parseDate } from "./format.ts";
import { marketCalendar, type MarketCalendar, type MarketHalt, type SessionDay } from "./market-calendar.ts";

export const SESSION_OPEN_MINUTES = 10 * 60;
export const SESSION_CLOSE_MINUTES = 18 * 60;
export const HALF_DAY_CLOSE_MINUTES = 12 * 60 + 30;
/** The closing auction ends this long after the close: a trading day's prices are final from there. */
const CLOSING_AUCTION_MINUTES = 10;

/** Quotes are ~15 min delayed; this much silence during a session means no trading (holiday/half day). */
const QUOTE_SILENCE_MS = 90 * 60_000;
/** Grace period after the open before a quote from a previous day counts as "no trading". */
const OPEN_GRACE_MINUTES = 45;

export interface IstanbulClock {
  /** Calendar day in Istanbul, "YYYY-MM-DD". */
  dateKey: string;
  year: number;
  /** 1–12 */
  month: number;
  /** 0 = Sunday … 6 = Saturday */
  weekday: number;
  /** Minutes since Istanbul midnight. */
  minutes: number;
}

const WEEKDAYS: Record<string, number> = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
let clockFormatter: Intl.DateTimeFormat | undefined;

function toMs(value: Date | number): number {
  return typeof value === "number" ? value : value.getTime();
}

export function istanbulClock(at: Date | number = Date.now()): IstanbulClock {
  clockFormatter ??= new Intl.DateTimeFormat("en-US", {
    timeZone: MARKET_TIME_ZONE,
    weekday: "short",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const parts = clockFormatter.formatToParts(new Date(toMs(at)));
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)?.value ?? "";
  const hour = Number(part("hour")) % 24; // some engines emit "24" at midnight
  const year = Number(part("year"));
  const month = Number(part("month"));
  return {
    dateKey: `${part("year")}-${part("month")}-${part("day")}`,
    year,
    month,
    weekday: WEEKDAYS[part("weekday")] ?? 0,
    minutes: hour * 60 + Number(part("minute")),
  };
}

export function isWeekday(clock: IstanbulClock): boolean {
  return clock.weekday >= 1 && clock.weekday <= 5;
}

/** True on days with a session (whole or half). */
export function isTradingDay(clock: IstanbulClock, calendar: MarketCalendar | null = marketCalendar()): boolean {
  return isWeekday(clock) && calendar?.days.get(clock.dateKey)?.status !== "closed";
}

/** End of continuous trading on this day. */
export function closeMinutes(clock: IstanbulClock, calendar: MarketCalendar | null = marketCalendar()): number {
  return calendar?.days.get(clock.dateKey)?.status === "half" ? HALF_DAY_CLOSE_MINUTES : SESSION_CLOSE_MINUTES;
}

export type MarketPhase =
  | "open"
  | "preOpen"
  | "afterClose"
  | "weekend"
  /** Public holiday in the official table. */
  | "holiday"
  /** Closed by a decision of the exchange. */
  | "closure"
  /** Circuit breaker or another stop of all shares; trading resumes today. */
  | "halted"
  | "noTrading";

export interface MarketStatus {
  isOpen: boolean;
  phase: MarketPhase;
  /** The day's entry in the exchange calendar (holiday, half day, closure). */
  day?: SessionDay;
  /** The halt in force (phase "halted"). */
  halt?: MarketHalt;
}

/** A circuit breaker whose end is not published yet counts this long (20–30 minutes by the rules). */
const UNKNOWN_BREAKER_MS = 45 * 60_000;
/** "Nobody trades" is a statement about this moment, not one to keep. */
const NO_TRADES_VALID_MS = 5 * 60_000;

function haltInForce(halts: readonly MarketHalt[], nowMs: number, dateKey: string): MarketHalt | undefined {
  return halts.findLast((halt) => {
    const start = Date.parse(halt.starts_at);
    if (!(start <= nowMs)) return false;
    if (halt.ends_at) return nowMs < Date.parse(halt.ends_at);
    // No end announced: a suspension holds for the rest of its day.
    return halt.kind === "circuit_breaker" ? nowMs < start + UNKNOWN_BREAKER_MS : istanbulClock(start).dateKey === dateKey;
  });
}

/**
 * Session status at `now`, from the exchange's calendar. `lastQuoteAt` (the index quote's
 * timestamp) turns a session nobody trades in into "noTrading" instead of "open".
 */
export function getMarketStatus(
  now: Date | number = Date.now(),
  lastQuoteAt?: Date | number | null,
  calendar: MarketCalendar | null = marketCalendar(),
): MarketStatus {
  const nowMs = toMs(now);
  const clock = istanbulClock(nowMs);
  if (!isWeekday(clock)) return { isOpen: false, phase: "weekend" };
  const day = calendar?.days.get(clock.dateKey);
  const closed = (phase: MarketPhase): MarketStatus => ({ isOpen: false, phase, day });
  if (day?.status === "closed") return closed(day.source === "notice" ? "closure" : "holiday");
  if (clock.minutes >= closeMinutes(clock, calendar)) return closed("afterClose");
  const halt = calendar ? haltInForce(calendar.halts, nowMs, clock.dateKey) : undefined;
  if (halt) return { ...closed("halted"), halt };
  if (clock.minutes < SESSION_OPEN_MINUTES) return closed("preOpen");
  if (calendar?.noTrades && nowMs - calendar.asOf < NO_TRADES_VALID_MS) return closed("noTrading");
  if (lastQuoteAt !== null && lastQuoteAt !== undefined) {
    const quoteMs = toMs(lastQuoteAt);
    const pastGrace = clock.minutes >= SESSION_OPEN_MINUTES + OPEN_GRACE_MINUTES;
    if (pastGrace && istanbulClock(quoteMs).dateKey !== clock.dateKey) return closed("noTrading");
    if (pastGrace && nowMs - quoteMs > QUOTE_SILENCE_MS) return closed("noTrading");
  }
  return { isOpen: true, phase: "open", day };
}

/** The next weekday whose session differs from an ordinary one, when it is the next weekday at all. */
export function nextWeekdayEntry(
  now: Date | number = Date.now(),
  calendar: MarketCalendar | null = marketCalendar(),
): SessionDay | undefined {
  let ms = toMs(now);
  let clock = istanbulClock(ms);
  do {
    ms += (24 * 60 - clock.minutes) * 60_000;
    clock = istanbulClock(ms);
  } while (!isWeekday(clock));
  const day = calendar?.days.get(clock.dateKey);
  return day && day.status !== "open" ? day : undefined;
}

/**
 * Quotes keep changing after the close: the closing auction prints ~10 minutes later
 * and the feed runs ~15 min behind, so live data settles around 18:30 (half days 13:00).
 */
const LIVE_DATA_TAIL_MINUTES = 30;

/** Trading-day window (10:00–18:30 Istanbul) in which live quotes can still change — the polling window. */
export function isLiveDataWindow(now: Date | number = Date.now()): boolean {
  const clock = istanbulClock(now);
  return (
    isTradingDay(clock) &&
    clock.minutes >= SESSION_OPEN_MINUTES &&
    clock.minutes < closeMinutes(clock) + LIVE_DATA_TAIL_MINUTES
  );
}

const MINUTE_MS = 60_000;
/** Longer than any holiday, weekends included. */
export const MAX_CLOSED_DAYS = 16;

/**
 * Time to show next to a quote ("18:10 itibarıyla"). The delayed feed keeps advancing its
 * update time after the session (and over weekends and holidays) although prices stopped at
 * the closing auction, so a later stamp shows as the last session's 18:10 (half days 12:40).
 */
export function sessionQuoteTime(value: string | number | Date | null | undefined): number | null {
  let ms = parseDate(value)?.getTime() ?? null;
  if (ms === null) return null;
  let clock = istanbulClock(ms);
  // Stamps of a day without a session belong to the one before: step back to the previous day's 23:59.
  for (let guard = 0; !isTradingDay(clock) && guard < MAX_CLOSED_DAYS; guard += 1) {
    ms -= (clock.minutes + 1) * MINUTE_MS;
    clock = istanbulClock(ms);
  }
  const final = closeMinutes(clock) + CLOSING_AUCTION_MINUTES;
  return clock.minutes > final ? ms - (clock.minutes - final) * MINUTE_MS : ms;
}

const HOUR_MS = 3_600_000;

/**
 * Hours between two instants that fall on Istanbul weekdays — weekends do not
 * count, so Friday evening → Monday morning is only a few "business hours".
 * Capped at `cap` hours to bound the work for very old timestamps.
 */
export function weekdayHoursBetween(from: Date | number, to: Date | number, cap = 24 * 30): number {
  const start = toMs(from);
  const end = toMs(to);
  if (!(end > start)) return 0;
  let hours = 0;
  for (let t = start; t < end && hours < cap; t += HOUR_MS) {
    if (isWeekday(istanbulClock(t))) hours += Math.min(1, (end - t) / HOUR_MS);
  }
  return hours;
}

/** True when a feed last updated more than `maxWeekdayHours` business hours ago (or never). */
export function isFeedStale(
  lastUpdate: Date | number | null | undefined,
  now: Date | number = Date.now(),
  maxWeekdayHours = 24,
): boolean {
  if (lastUpdate === null || lastUpdate === undefined || Number.isNaN(toMs(lastUpdate))) return true;
  return weekdayHoursBetween(lastUpdate, now, maxWeekdayHours + 1) > maxWeekdayHours;
}

const POLLER_STALE_MIN_MS = 15 * 60_000;

/**
 * Background pollers run around the clock, so their health is judged on wall-clock
 * time: stale once three polling intervals (at least 15 minutes) pass without a
 * successful cycle — a stopped worker shows up within minutes, not a day later.
 */
export function isPollerStale(
  lastSuccess: Date | number | null | undefined,
  intervalSeconds: number | null | undefined,
  now: Date | number = Date.now(),
): boolean {
  if (lastSuccess === null || lastSuccess === undefined || Number.isNaN(toMs(lastSuccess))) return true;
  const interval = intervalSeconds && intervalSeconds > 0 ? intervalSeconds * 1000 : 0;
  return toMs(now) - toMs(lastSuccess) > Math.max(3 * interval, POLLER_STALE_MIN_MS);
}
