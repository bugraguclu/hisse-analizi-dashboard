import { router } from "expo-router";
import { Alert, Linking } from "react-native";
import { resolveAppPath } from "./appPath";
import { routeHref } from "./externalLinking";

/**
 * Opens a link written for the website: in the app when it has that screen, otherwise in the
 * browser. Pass `replace` from a sheet (assistant, search) so the target takes its place.
 */
export function openAppPath(webPath: string, { replace = false }: { replace?: boolean } = {}): void {
  const target = resolveAppPath(webPath);
  if (!target) {
    Alert.alert("Bağlantı açılamadı", "Bağlantı adresi geçersiz.");
    return;
  }
  if (target.kind === "browser") {
    void Linking.openURL(target.url).catch(() => {
      Alert.alert("Bağlantı açılamadı", "Adres tarayıcıda açılamadı.");
    });
    return;
  }
  const { route } = target;
  const href = routeHref(route) as never;
  // Tab roots already sit at the bottom of the stack: go back to them instead of stacking a copy.
  if (route.isTabRoot) router.dismissTo(href);
  else if (replace) router.replace(href);
  else router.push(href);
}
