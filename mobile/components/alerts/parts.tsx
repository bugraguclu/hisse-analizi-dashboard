import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { haptic, Icon, Touchable } from "../ui";

/** Form and dialog button; unlike `PillButton` it is a full 44 pt target and grows with the text size. */
export function ActionButton({
  label,
  onPress,
  variant = "tinted",
  busy = false,
  disabled = false,
  accessibilityLabel,
}: {
  label: string;
  onPress: () => void;
  variant?: "filled" | "tinted" | "danger";
  busy?: boolean;
  disabled?: boolean;
  accessibilityLabel?: string;
}) {
  const colors = useThemeColors();
  const blocked = disabled || busy;
  const background = variant === "filled" ? colors.accent : variant === "danger" ? colors.downSoft : colors.accentLight;
  const foreground = variant === "filled" ? colors.onAccent : variant === "danger" ? colors.down : colors.accent;
  return (
    <Touchable
      onPress={onPress}
      disabled={blocked}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={{ disabled: blocked, busy }}
      style={[styles.button, { backgroundColor: background, opacity: disabled && !busy ? 0.45 : 1 }]}
    >
      {busy ? <ActivityIndicator size="small" color={foreground} /> : null}
      <Text style={[styles.buttonText, { color: foreground }]}>{label}</Text>
    </Touchable>
  );
}

/** Single choice as full-width rows, so long labels and large text sizes still fit. */
export function ChoiceList<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
}) {
  const colors = useThemeColors();
  return (
    <View style={styles.field}>
      <FieldLabel>{label}</FieldLabel>
      <View
        accessibilityRole="radiogroup"
        accessibilityLabel={label}
        style={[styles.choices, { backgroundColor: colors.bgSecondary, borderColor: colors.border }]}
      >
        {options.map((option, index) => {
          const selected = option.id === value;
          return (
            <Pressable
              key={option.id}
              onPress={() => {
                if (selected) return;
                haptic.selection();
                onChange(option.id);
              }}
              accessibilityRole="radio"
              accessibilityLabel={option.label}
              accessibilityState={{ checked: selected }}
              style={({ pressed }) => [
                styles.choice,
                index > 0 ? { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border } : null,
                pressed ? { backgroundColor: colors.pressed } : null,
              ]}
            >
              <Text style={[styles.choiceText, { color: colors.textPrimary, fontWeight: selected ? "600" : "400" }]}>
                {option.label}
              </Text>
              {selected ? <Icon name="checkmark" size={14} color={colors.accent} weight="semibold" /> : null}
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

export function FieldLabel({ children }: { children: string }) {
  const colors = useThemeColors();
  return <Text style={{ color: colors.textSecondary, fontSize: FontSize.sm, fontWeight: "600" }}>{children}</Text>;
}

const styles = StyleSheet.create({
  button: {
    flexGrow: 1,
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: Spacing.sm,
    paddingHorizontal: Spacing.lg,
    paddingVertical: Spacing.sm,
    borderRadius: BorderRadius.md,
  },
  buttonText: { flexShrink: 1, fontSize: FontSize.md, fontWeight: "600", textAlign: "center" },
  field: { gap: Spacing.sm },
  choices: { borderRadius: BorderRadius.md, borderWidth: StyleSheet.hairlineWidth, overflow: "hidden" },
  choice: {
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
  },
  choiceText: { flex: 1, fontSize: FontSize.md },
});
