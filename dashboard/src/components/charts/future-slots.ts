/** Empty slots after the last bar. Pure module (future-slots.test.ts). */
import type { UTCTimestamp } from "lightweight-charts";

/**
 * Daily (weekdays), weekly or monthly slots after the last bar: room for the target fan and
 * upcoming events. Months step from the last bar's own day, held to the length of the month
 * (31 Jan → 28 Feb → 31 Mar), so no month is skipped.
 */
export function futureSlots(interval: "intraday" | "daily" | "weekly" | "monthly", last: number | undefined, count: number): UTCTimestamp[] {
  if (last === undefined || count <= 0 || interval === "intraday") return [];
  const start = new Date(last * 1000);
  const out: UTCTimestamp[] = [];
  let t = last;
  for (let i = 1; i <= count; i += 1) {
    if (interval === "daily") {
      do t += 86_400;
      while ([0, 6].includes(new Date(t * 1000).getUTCDay()));
    } else if (interval === "weekly") {
      t += 7 * 86_400;
    } else {
      const month = start.getUTCMonth() + i;
      const days = new Date(Date.UTC(start.getUTCFullYear(), month + 1, 0)).getUTCDate();
      t = Date.UTC(start.getUTCFullYear(), month, Math.min(start.getUTCDate(), days)) / 1000 + (last % 86_400);
    }
    out.push(t as UTCTimestamp);
  }
  return out;
}
