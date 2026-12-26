import { Alert, Linking } from "react-native";
import type { Citation } from "../../../dashboard/src/components/assistant/model.ts";
import { citationTarget } from "../../lib/assistantClient";
import { openAppPath } from "../../lib/openAppPath";

/** Opens a source in place of the assistant sheet, or in the browser when the app has no screen for it. */
export function openCitation({ url }: Citation): void {
  const target = citationTarget(url);
  // Not through `openAppPath`: it would send a single KAP record to the app's general calendar.
  if (target?.kind === "browser") {
    void Linking.openURL(target.url).catch(() => {
      Alert.alert("Bağlantı açılamadı", "Adres tarayıcıda açılamadı.");
    });
    return;
  }
  openAppPath(url, { replace: true });
}
