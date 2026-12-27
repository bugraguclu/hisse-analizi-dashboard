import { Alert } from "react-native";
import { haptic } from "../components/ui";
import { MAX_WATCHLIST_TICKERS, type WatchlistAddResult } from "./watchlist";

/** Same response to adding a stock from the star, the long-press menu, the add sheet and undo. */
export function announceWatchlistAdd(result: WatchlistAddResult): void {
  if (result === "added") haptic.success();
  if (result === "full") {
    haptic.warning();
    Alert.alert(
      `Listede en çok ${MAX_WATCHLIST_TICKERS} hisse olabilir`,
      "Yeni bir hisse eklemek için önce listeden birini çıkarın.",
    );
  }
}
