import React, { useState } from "react";
import { Keyboard, StyleSheet, Text, TextInput, View } from "react-native";
import { MIN_QUESTION_CHARS } from "../../lib/assistantClient";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { Icon, Touchable } from "../ui";

/** The remaining length matters only near the limit. */
const COUNT_FROM_REMAINING = 100;

export function Composer({
  streaming,
  maxChars,
  onSend,
  onStop,
}: {
  streaming: boolean;
  maxChars: number;
  /** False when the question was not accepted: the text stays in the field. */
  onSend: (question: string) => boolean;
  onStop: () => void;
}) {
  const colors = useThemeColors();
  const [text, setText] = useState("");
  const canSend = text.trim().length >= MIN_QUESTION_CHARS;

  const send = () => {
    if (!onSend(text)) return;
    setText("");
    Keyboard.dismiss();
  };

  return (
    <View style={styles.wrap}>
      <View style={styles.row}>
        <TextInput
          value={text}
          onChangeText={setText}
          multiline
          maxLength={maxChars}
          submitBehavior="submit"
          returnKeyType="send"
          onSubmitEditing={send}
          placeholder="Bir oran, bilanço ya da KAP bildirimi sorun"
          placeholderTextColor={colors.textMuted}
          accessibilityLabel="Sorunuz"
          style={[
            styles.input,
            { color: colors.textPrimary, backgroundColor: colors.bgCard, borderColor: colors.border },
          ]}
        />
        {streaming ? (
          <Touchable
            onPress={onStop}
            haptics="selection"
            accessibilityRole="button"
            accessibilityLabel="Yanıtı durdur"
            style={[styles.button, { backgroundColor: colors.fill }]}
          >
            <Icon name="stop.fill" size={16} color={colors.textPrimary} weight="semibold" />
          </Touchable>
        ) : (
          <Touchable
            onPress={send}
            disabled={!canSend}
            haptics="light"
            accessibilityRole="button"
            accessibilityLabel="Gönder"
            accessibilityState={{ disabled: !canSend }}
            style={[styles.button, { backgroundColor: canSend ? colors.accent : colors.fill }]}
          >
            <Icon name="arrow.up" size={18} color={canSend ? colors.onAccent : colors.textMuted} weight="semibold" />
          </Touchable>
        )}
      </View>
      {maxChars - text.length <= COUNT_FROM_REMAINING ? (
        <Text style={[styles.count, { color: colors.textMuted }]}>
          {text.length}/{maxChars} karakter
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: Spacing.xs },
  row: { flexDirection: "row", alignItems: "flex-end", gap: Spacing.sm },
  input: {
    flex: 1,
    minHeight: 44,
    maxHeight: 132,
    borderRadius: BorderRadius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: Spacing.md,
    paddingTop: 12,
    paddingBottom: 12,
    fontSize: FontSize.md,
  },
  button: { width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" },
  count: { fontSize: FontSize.xs, textAlign: "right", fontVariant: ["tabular-nums"] },
});
