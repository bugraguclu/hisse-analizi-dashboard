/**
 * The exchange's own calendar as the backend serves it (GET /market/session): holidays, half
 * days, sudden closures, halts. The last answer applies to every session question of the page
 * (lib/market-hours.ts) and is kept on the device, so holidays are known offline too. Without
 * one (first visit offline, static demo) only weekends are known.
 */

export interface SessionDay {
  /** Istanbul calendar day, "YYYY-MM-DD". */
  date: string;
  status: "open" | "half" | "closed";
  /** Key of the holiday's name (market.holiday.*). */
  name: string;
  /** The yearly official table, or an exchange notice on KAP. */
  source: "table" | "notice";
  url: string | null;
}

export interface MarketHalt {
  id: string;
  kind: "circuit_breaker" | "suspension";
  starts_at: string;
  /** null while the exchange has not announced the end. */
  ends_at: string | null;
  url: string | null;
}

/** GET /market/session (the fields the web app uses). */
export interface MarketSessionOut {
  as_of: string;
  days: SessionDay[];
  halts: MarketHalt[];
  /** Open by the calendar, but no share has traded for a while. */
  no_trades: boolean;
}

export interface MarketCalendar {
  asOf: number;
  days: ReadonlyMap<string, SessionDay>;
  halts: readonly MarketHalt[];
  noTrades: boolean;
}

const STORAGE_KEY = "hisse.marketSession.v1";

let active: MarketCalendar | null | undefined;

export function toCalendar(session: unknown): MarketCalendar | null {
  const raw = session as Partial<MarketSessionOut> | null | undefined;
  const asOf = Date.parse(raw?.as_of ?? "");
  if (!raw || Number.isNaN(asOf) || !Array.isArray(raw.days) || !Array.isArray(raw.halts)) return null;
  return {
    asOf,
    days: new Map(raw.days.map((day) => [day.date, day])),
    halts: raw.halts,
    noTrades: raw.no_trades === true,
  };
}

/** The calendar in force; read from the device on first use. */
export function marketCalendar(): MarketCalendar | null {
  if (active === undefined) {
    active = null;
    try {
      const saved = globalThis.localStorage?.getItem(STORAGE_KEY);
      if (saved) active = toCalendar(JSON.parse(saved));
    } catch {
      // Storage blocked or damaged: weekends only until the server answers.
    }
  }
  return active;
}

/** Take over a server answer; an unusable one leaves the last calendar in force. */
export function installMarketSession(session: unknown): MarketCalendar | null {
  const calendar = toCalendar(session);
  if (!calendar) return marketCalendar();
  active = calendar;
  try {
    const { as_of, days, halts, no_trades } = session as MarketSessionOut;
    globalThis.localStorage?.setItem(STORAGE_KEY, JSON.stringify({ as_of, days, halts, no_trades }));
  } catch {
    // Works without storage.
  }
  return calendar;
}

/** Tests: forget the calendar. */
export function resetMarketCalendar(): void {
  active = null;
}
