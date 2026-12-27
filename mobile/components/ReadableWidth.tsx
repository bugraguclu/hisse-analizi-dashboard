import React from "react";
import { StyleSheet, View } from "react-native";
import { useThemeColors } from "../lib/theme";

/** Past this width a row's name and its figure sit too far apart to read together. */
const MAX_WIDTH = 760;

/** Centres a screen on tablets and in landscape; phones are narrower than the limit and do not change. */
export default function ReadableWidth({ children }: { children: React.ReactNode }) {
  const colors = useThemeColors();
  return (
    <View style={[styles.page, { backgroundColor: colors.bgPrimary }]}>
      <View style={styles.column}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  page: { flex: 1, alignItems: "center" },
  column: { flex: 1, width: "100%", maxWidth: MAX_WIDTH },
});
