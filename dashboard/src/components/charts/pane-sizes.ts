/** Share of the plot the price pane keeps however many indicator panes are on. */
const MAIN_SHARE = 0.52;
/** …and in a plot too low for both to be readable (a phone held sideways). */
const MAIN_SHARE_LOW = 0.68;
const LOW_PLOT_PX = 320;
/** Room under the panes for the time axis. */
const TIME_AXIS_PX = 28;

/**
 * Heights of the price pane and of each indicator pane in a plot of `total` px. Indicator panes get
 * the height they ask for until the price pane would drop below about half; from there they shrink
 * (a phone held sideways). Pure module (pane-sizes.test.ts).
 */
export function paneSizes(total: number, paneHeight: number, count: number): { main: number; pane: number } {
  const room = Math.max(60, total - TIME_AXIS_PX);
  if (count === 0) return { main: room, pane: 0 };
  const main = Math.max(room - paneHeight * count, room * (room < LOW_PLOT_PX ? MAIN_SHARE_LOW : MAIN_SHARE));
  return { main, pane: (room - main) / count };
}
