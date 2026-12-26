import { INDEX_CODES, indexApi } from "../../lib/indexApi";
import { useResource } from "../../lib/useResource";

/** Latest levels of the given index codes; all indices with a page by default. */
export function useIndexLevels(codes: readonly string[] = INDEX_CODES) {
  const id = codes === INDEX_CODES ? "all" : codes.join("_");
  return useResource({
    key: `index:levels:${id}`,
    cacheKey: `index_levels_${id}`,
    enabled: codes.length > 0,
    fetcher: (signal) => indexApi.levels(codes, signal),
  });
}
