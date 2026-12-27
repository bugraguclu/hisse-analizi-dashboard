/**
 * How long each kind of moment on the site takes: the one timing standard. The reasoning, the
 * sources and the server half (src/core/latency.py) are in docs/sure-standardi.md.
 *
 * Data is never held back to look "worked on": what must not be too fast is a placeholder that
 * flashes, a press that seems to do nothing, a step label nobody can read, a message that is
 * gone before it is read. Animation lengths are in lib/motion.ts.
 */
export const WAIT = {
  /** Loading placeholders and dimming appear only after this; a faster answer shows no placeholder at all. */
  indicator: 200,
  /** The progress cue of a pressed "refresh" stays at least this long, so the press is seen to work. */
  busyMin: 500,
  /** A label naming one step of a longer job (the assistant's sources) stays readable this long. */
  stepMin: 600,
  /** Say that the data source is being waited for. */
  slow: 4_000,
  /** Attention limit: say that it is unusually slow. */
  long: 10_000,
  /** The server sent its stored copy because the source is slow: ask for the new answer after this. */
  askAgain: 4_000,
  /** A search nobody waits longer for. */
  searchTimeout: 10_000,
  /** Any other request; slightly above the proxy's 30 s, so its JSON 504 arrives first. */
  requestTimeout: 35_000,
} as const;

/** Pause after the last keystroke. People type a key every ~240 ms, so 300 ms means "stopped typing". */
export const TYPING = {
  /** Filtering rows that are already on the page. */
  localFilter: 150,
  /** Text that starts a request. */
  search: 300,
  /** Numbers in a from–to field: half a number filters everything away. */
  range: 500,
} as const;

/** How long a message stays on screen. */
export const NOTICE = {
  /** "Copied" on the button itself. */
  copied: 2_000,
  info: 5_000,
  error: 8_000,
  /** Anything with a button (undo): time to read, decide and reach it. */
  action: 10_000,
  alarm: 20_000,
} as const;
