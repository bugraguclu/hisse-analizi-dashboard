import React from "react";
import { useRouter } from "expo-router";
import { ScrollView, type ScrollViewProps, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Spacing, useThemeColors } from "../lib/theme";
import { IconButton, ScreenHeader, StatusBarScrim } from "./ui";

interface StackHeaderProps {
  title: string;
  subtitle?: string | null;
  /** Actions on the right of the back button row. */
  right?: React.ReactNode;
}

/** Back button and title of a pushed screen. Use it as `ListHeaderComponent` in a FlatList screen. */
export function StackHeader({ title, subtitle, right }: StackHeaderProps) {
  const router = useRouter();
  return (
    <View style={styles.header}>
      <View style={styles.topBar}>
        <IconButton
          icon="chevron.left"
          label="Geri"
          onPress={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)/markets" as never))}
        />
        {right ? <View style={styles.actions}>{right}</View> : null}
      </View>
      <ScreenHeader title={title} subtitle={subtitle} />
    </View>
  );
}

/** Scrolling shell shared by the pushed screens: safe areas, header, status bar band. */
export function StackScreen({
  children,
  refreshControl,
  ...header
}: StackHeaderProps & { children: React.ReactNode; refreshControl?: ScrollViewProps["refreshControl"] }) {
  const colors = useThemeColors();
  const insets = useSafeAreaInsets();
  return (
    <View style={{ flex: 1, backgroundColor: colors.bgPrimary }}>
      <ScrollView
        contentContainerStyle={[
          styles.content,
          { paddingTop: insets.top + Spacing.md, paddingBottom: insets.bottom + Spacing.xxl },
        ]}
        keyboardShouldPersistTaps="handled"
        refreshControl={refreshControl}
      >
        <StackHeader {...header} />
        {children}
      </ScrollView>
      <StatusBarScrim />
    </View>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: Spacing.lg, gap: Spacing.md },
  header: { gap: Spacing.md },
  topBar: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  actions: { flexDirection: "row", gap: Spacing.sm },
});
