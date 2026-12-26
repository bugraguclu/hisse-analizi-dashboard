/** Ordering of the KAP sector list (pure, so it is tested under `node --test`). */
export type SectorSortKey = "label" | "size" | "cap" | "pe" | "pb" | "roe";
export interface SectorSort {
  key: SectorSortKey;
  dir: "asc" | "desc";
}

export interface SectorRow {
  key: string;
  label: string;
  size: number | null;
  cap: number | null;
  pe: number | null;
  pb: number | null;
  roe: number | null;
}

/** First click: names A→Z, multiples cheapest first, everything else largest first. A second click reverses. */
export function nextSort(current: SectorSort, key: SectorSortKey): SectorSort {
  if (current.key === key) return { key, dir: current.dir === "asc" ? "desc" : "asc" };
  return { key, dir: key === "label" || key === "pe" || key === "pb" ? "asc" : "desc" };
}

/** Sectors without a value stay last in both directions; ties fall back to the name. */
export function sortSectors(rows: readonly SectorRow[], sort: SectorSort, locale: string): SectorRow[] {
  const sign = sort.dir === "asc" ? 1 : -1;
  const byName = (a: SectorRow, b: SectorRow) => a.label.localeCompare(b.label, locale);
  return [...rows].sort((a, b) => {
    if (sort.key === "label") return sign * byName(a, b);
    const x = a[sort.key];
    const y = b[sort.key];
    if (x === null || y === null) return x === y ? byName(a, b) : x === null ? 1 : -1;
    return sign * (x - y) || byName(a, b);
  });
}
