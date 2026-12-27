"use client";

import { CalendarOff, CirclePause } from "lucide-react";
import { useMarketCalendar, useMarketStatus } from "@/hooks/use-market-status";
import { useNow } from "@/hooks/use-now";
import { formatMarketDate } from "@/lib/format";
import type { TranslationKey } from "@/lib/i18n";
import { useLocale } from "@/lib/locale-context";
import { nextWeekdayEntry } from "@/lib/market-hours";
import { cn } from "@/lib/utils";

const HOLIDAY_NAMES: Record<string, TranslationKey> = {
  new_year: "market.holiday.new_year",
  sovereignty: "market.holiday.sovereignty",
  labour: "market.holiday.labour",
  youth: "market.holiday.youth",
  democracy: "market.holiday.democracy",
  victory: "market.holiday.victory",
  republic: "market.holiday.republic",
  ramadan: "market.holiday.ramadan",
  sacrifice: "market.holiday.sacrifice",
  exchange_decision: "market.holiday.exchange_decision",
};

/**
 * One line under the market strip when the exchange does not keep its ordinary hours: a halt,
 * a closure, a holiday, a half day — and the day before one. Nothing on ordinary days.
 */
export function SessionNotice() {
  const { t } = useLocale();
  const now = useNow();
  const calendar = useMarketCalendar();
  const status = useMarketStatus();
  if (now === null || !status) return null;

  const holidayName = (name: string) => t(HOLIDAY_NAMES[name] ?? "market.holiday.official");

  let text = "";
  let url: string | null | undefined;
  let urgent = false;
  const { phase, day, halt } = status;
  if (halt) {
    const what = t(halt.kind === "circuit_breaker" ? "market.notice.breaker" : "market.notice.suspension");
    const until = halt.ends_at
      ? t("market.notice.resumes", { time: formatMarketDate(halt.ends_at, "time") })
      : t("market.notice.resumesUnknown");
    text = `${what} ${until}`;
    url = halt.url;
    urgent = true;
  } else if (phase === "noTrading" && calendar?.noTrades) {
    text = t("market.notice.noTrading");
    urgent = true;
  } else if (phase === "closure") {
    text = t("market.notice.closure");
    url = day?.url;
    urgent = true;
  } else if (phase === "holiday" && day) {
    text = t("market.notice.holiday", { name: holidayName(day.name) });
    url = day.url;
  } else if (day?.status === "half" && phase !== "afterClose") {
    text = t("market.notice.half", { name: holidayName(day.name) });
    url = day.url;
  } else {
    const next = nextWeekdayEntry(now, calendar);
    if (!next) return null;
    text = t(next.status === "half" ? "market.notice.nextHalf" : "market.notice.nextClosed", {
      date: formatMarketDate(next.date, "weekdayLong"),
      name: holidayName(next.name),
    });
    url = next.url;
  }

  const Icon = halt ? CirclePause : CalendarOff;
  return (
    <div
      role="status"
      className={cn("border-b px-4 py-2 text-xs md:px-6", urgent ? "border-warn/30 bg-warn/10" : "border-border bg-muted/40")}
    >
      <div className="mx-auto flex max-w-7xl items-center gap-2 text-foreground">
        <Icon className={cn("h-3.5 w-3.5 shrink-0", urgent ? "text-warn" : "text-muted-foreground")} aria-hidden="true" />
        <p className="min-w-0 text-pretty">
          {text}
          {url ? (
            <>
              {" "}
              <a href={url} target="_blank" rel="noopener noreferrer" className="whitespace-nowrap underline underline-offset-2">
                {t("market.notice.source")}
              </a>
            </>
          ) : null}
        </p>
      </div>
    </div>
  );
}
