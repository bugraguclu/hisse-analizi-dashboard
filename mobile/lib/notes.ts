import AsyncStorage from "@react-native-async-storage/async-storage";
import { AppState } from "react-native";
import { deviceRequest, newIdempotencyKey } from "./device";
import { createNotesStore, keepNotesSent } from "./notesStore";

/** The app's one notes store; see `notesStore.ts` for the rules. */
export const notesStore = createNotesStore({
  storage: AsyncStorage,
  storageKey: "hisse_analizi_notes_v1",
  request: deviceRequest,
  newId: newIdempotencyKey,
});

/** Sends notes left from earlier, whichever screen is open. Returns the stop function. */
export function startNotesSync(): () => void {
  return keepNotesSent(notesStore, (onChange) => {
    const subscription = AppState.addEventListener("change", (state) => onChange(state === "active"));
    return () => subscription.remove();
  });
}
