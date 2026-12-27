import { router } from "expo-router";
import { routeForAction, routeHref } from "../../lib/externalLinking";
import type { PresetId } from "../../lib/screener";

/** Opens Tarama with only these filters; with none given it opens as the user left it. */
export function openScreener(target: { index?: string; sector?: string; preset?: PresetId }): void {
  router.dismissTo(routeHref(routeForAction({ kind: "tarama", ...target })) as never);
}
