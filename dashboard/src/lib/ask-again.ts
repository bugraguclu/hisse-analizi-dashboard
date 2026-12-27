import { WAIT } from "./timing.ts";

/** Refetches before giving up until the query's own next refresh (about 20 s of asking). */
const MAX_ASKS = 5;

interface QueryLike {
  state: { data: unknown; dataUpdateCount: number };
}

const firstAsk = new WeakMap<QueryLike, number>();

/** The server answered with its stored copy and is fetching the new one (`refreshing` in src/core/meta.py). */
export function isRefreshing(data: unknown): boolean {
  if (data === null || typeof data !== "object") return false;
  const meta = (data as { meta?: unknown }).meta;
  return meta !== null && typeof meta === "object" && (meta as { refreshing?: unknown }).refreshing === true;
}

/** `refetchInterval` that asks again soon for a `refreshing` answer, otherwise keeps to `usual`. */
export function askAgain(usual: number | false = false) {
  return (query: QueryLike): number | false => {
    if (!isRefreshing(query.state.data)) {
      firstAsk.delete(query);
      return usual;
    }
    const first = firstAsk.get(query) ?? query.state.dataUpdateCount;
    firstAsk.set(query, first);
    return query.state.dataUpdateCount - first < MAX_ASKS ? WAIT.askAgain : usual;
  };
}
