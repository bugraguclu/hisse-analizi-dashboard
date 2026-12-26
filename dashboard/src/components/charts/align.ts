/**
 * Comparison series on the main chart's own bars. Pure module (align.test.ts).
 *
 * The chart library gives every distinct time of every series its own slot, so a compared
 * symbol with a longer history, or one that traded on a day the main symbol did not, would push
 * the main bars off their indices (period window, event badges, drawings, hover). One value per
 * main bar keeps slot and bar the same thing.
 *
 * Times here are `alignKey`s: bars of two symbols carry stamps some seconds (or, for a live daily
 * bar, hours) apart and still belong together.
 */
export interface TimedClose {
  time: number;
  close: number;
}

/** Wall-clock seconds (toChartTime) → minute on intraday charts, calendar day on the others. */
export function alignKey(wallSeconds: number, intraday: boolean): number {
  return intraday ? Math.round(wallSeconds / 60) : Math.floor(wallSeconds / 86_400);
}

/**
 * The compared close at each main bar: the latest one at or before it (a halted day keeps the
 * previous close). null before the symbol's first bar and more than `slack` after its last one.
 */
export function alignCloses(mainTimes: readonly number[], bars: readonly TimedClose[], slack: number): Array<number | null> {
  const last = bars[bars.length - 1];
  let at = -1;
  return mainTimes.map((time) => {
    while (at + 1 < bars.length && bars[at + 1].time <= time) at += 1;
    return at < 0 || time > last.time + slack ? null : bars[at].close;
  });
}

/**
 * % change of an aligned series between two bars, from the same base as the % axis: its first
 * value at or after the axis' base bar.
 */
export function alignedPercent(values: ReadonlyArray<number | null>, base: number, index: number): number | null {
  let from = Math.max(0, base);
  while (from < values.length && values[from] === null) from += 1;
  const start = values[from];
  const end = values[index];
  return start && end != null && index >= from ? ((end - start) / start) * 100 : null;
}
