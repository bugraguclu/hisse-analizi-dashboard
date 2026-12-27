/**
 * Where event badges go when several fall close together. Pure module — no React,
 * no chart — so it runs under `node --test` (event-clusters.test.ts).
 */

/** Least distance between two badges' centres, px: two "K+12" pills side by side still leave a gap. */
export const BADGE_SPACING = 38;

export interface EventCluster<T> {
  x: number;
  /** The event the badge is named and coloured after. */
  lead: T;
  /** Every event the badge stands for: the lead first, the rest in time order. */
  members: T[];
}

/**
 * One badge per place. Events that matter more (lower `rank`) keep their exact bar and take
 * the disclosures around them in; the rest gather around the first of their run. Badges
 * therefore never overlap and never slide sideways onto days without an event.
 */
export function clusterEvents<T>(points: ReadonlyArray<{ x: number; rank: number; item: T }>, spacing = BADGE_SPACING): EventCluster<T>[] {
  const order = points.map((point, i) => ({ ...point, i })).sort((a, b) => a.rank - b.rank || a.x - b.x || a.i - b.i);
  const clusters: Array<{ x: number; points: typeof order }> = [];
  for (const point of order) {
    let nearest: (typeof clusters)[number] | null = null;
    for (const cluster of clusters) {
      const distance = Math.abs(cluster.x - point.x);
      if (distance < spacing && (!nearest || distance < Math.abs(nearest.x - point.x))) nearest = cluster;
    }
    if (nearest) nearest.points.push(point);
    else clusters.push({ x: point.x, points: [point] });
  }
  return clusters
    .sort((a, b) => a.x - b.x)
    .map(({ x, points: [lead, ...rest] }) => ({ x, lead: lead.item, members: [lead, ...rest.sort((a, b) => a.x - b.x || a.i - b.i)].map((point) => point.item) }));
}

/** "K" for one event, "K+6" when six more share the place. */
export function clusterLabel(letter: string, count: number): string {
  return count > 1 ? `${letter}+${count - 1}` : letter;
}
