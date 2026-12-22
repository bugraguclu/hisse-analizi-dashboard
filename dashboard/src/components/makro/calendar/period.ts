/**
 * Release periods as TradingView writes them, parsed and printed in the UI language.
 * It has used two notations: "Aug" / "Sep/04" / "Q3" and, later, "Aug. 2026" /
 * "Sep. 4, 2026" / "4 Sep 2026" / "w/o Sep. 4, 2026" (week of) / "Q3 2026" / "2026".
 * No imports: this file is unit-tested on its own.
 */

export type PeriodLocale = "tr" | "en" | "fr";

export type ParsedPeriod =
  | { kind: "quarter"; quarter: number; year: number | null }
  | { kind: "month"; month: number; year: number | null }
  | { kind: "day" | "week"; month: number; day: number; year: number | null }
  | { kind: "year"; year: number };

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const INTL: Record<PeriodLocale, string> = { tr: "tr-TR", en: "en-US", fr: "fr-FR" };

function monthOf(name: string): number | null {
  const index = MONTHS.indexOf(name.slice(0, 3).toLowerCase());
  return index >= 0 ? index + 1 : null;
}

function validDay(day: number): boolean {
  return day >= 1 && day <= 31;
}

function parseOne(text: string): ParsedPeriod | null {
  let match = /^Q([1-4])(?: (\d{4}))?$/.exec(text);
  if (match) return { kind: "quarter", quarter: Number(match[1]), year: match[2] ? Number(match[2]) : null };
  if (/^\d{4}$/.test(text)) return { kind: "year", year: Number(text) };

  let month: number | null = null;
  let day: number | null = null;
  let year: number | null = null;
  if ((match = /^([A-Za-z]{3,4})\/(\d{1,2})$/.exec(text))) {
    month = monthOf(match[1]);
    day = Number(match[2]);
  } else if ((match = /^([A-Za-z]{3,4})\.? (\d{1,2}), (\d{4})$/.exec(text))) {
    month = monthOf(match[1]);
    day = Number(match[2]);
    year = Number(match[3]);
  } else if ((match = /^(\d{1,2}) ([A-Za-z]{3,4})\.? (\d{4})$/.exec(text))) {
    month = monthOf(match[2]);
    day = Number(match[1]);
    year = Number(match[3]);
  } else if ((match = /^([A-Za-z]{3,4})\.?(?: (\d{4}))?$/.exec(text))) {
    month = monthOf(match[1]);
    year = match[2] ? Number(match[2]) : null;
  }
  if (month === null) return null;
  if (day === null) return { kind: "month", month, year };
  return validDay(day) ? { kind: "day", month, day, year } : null;
}

/** `null` for text in no known notation (doviz.com's Turkish labels, "H1", …). */
export function parsePeriod(raw: string): ParsedPeriod | null {
  const text = raw.trim().replace(/\s+/g, " ");
  const week = /^w\/o /i.test(text);
  const parsed = parseOne(week ? text.slice(4) : text);
  if (!parsed || !week) return parsed;
  return parsed.kind === "day" ? { ...parsed, kind: "week" } : null;
}

const formatters = new Map<string, Intl.DateTimeFormat>();

function dateText(locale: PeriodLocale, year: number, month: number, day: number, options: Intl.DateTimeFormatOptions): string {
  const key = `${locale}|${JSON.stringify(options)}`;
  let formatter = formatters.get(key);
  if (!formatter) {
    formatter = new Intl.DateTimeFormat(INTL[locale], { ...options, timeZone: "UTC" });
    formatters.set(key, formatter);
  }
  return formatter.format(new Date(Date.UTC(year, month - 1, day)));
}

/**
 * "Kas", "23 Kas haftası", "3. Çeyrek"; the year is printed only when it differs from
 * `releaseYear` (a December figure released in January reads "Ara 2026").
 */
export function formatParsedPeriod(period: ParsedPeriod, locale: PeriodLocale, releaseYear: number): string {
  if (period.kind === "year") return String(period.year);
  const year = period.year ?? releaseYear;
  const showYear = period.year !== null && period.year !== releaseYear;
  if (period.kind === "quarter") {
    const label = { tr: `${period.quarter}. Çeyrek`, en: `Q${period.quarter}`, fr: `T${period.quarter}` }[locale];
    return showYear ? `${label} ${year}` : label;
  }
  const yearOption: Intl.DateTimeFormatOptions = showYear ? { year: "numeric" } : {};
  if (period.kind === "month") return dateText(locale, year, period.month, 1, { month: "short", ...yearOption });
  const day = dateText(locale, year, period.month, period.day, { day: "numeric", month: "short", ...yearOption });
  if (period.kind === "day") return day;
  return { tr: `${day} haftası`, en: `Week of ${day}`, fr: `Sem. du ${day}` }[locale];
}
