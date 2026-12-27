import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { PARTIAL_ANSWER_NOTE, progressLabel, type Turn } from "../../lib/assistantClient";
import { BorderRadius, FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { Icon } from "../ui";
import { AnswerText } from "./AnswerText";
import { SourceList } from "./SourceList";

function RetryButton({ onPress }: { onPress: () => void }) {
  const colors = useThemeColors();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => [styles.retry, { opacity: pressed ? 0.6 : 1 }]}
    >
      <Icon name="arrow.clockwise" size={12} color={colors.accent} weight="semibold" />
      <Text style={{ color: colors.accent, fontSize: FontSize.sm, fontWeight: "600" }}>Tekrar sor</Text>
    </Pressable>
  );
}

/** One question and its answer. Memoised: only the streaming turn redraws while text arrives. */
export const TurnView = React.memo(function TurnView({
  turn,
  onRetry,
  onExpandSources,
}: {
  turn: Turn;
  /** Absent while another answer is on its way. */
  onRetry?: (id: number) => void;
  onExpandSources: () => void;
}) {
  const colors = useThemeColors();
  const streaming = turn.state === "streaming";
  const cut = turn.state === "error" || turn.state === "stopped";
  // The answer is complete by then; the server is only adding missing source numbers.
  const waiting = streaming && (!turn.answer || turn.tool === "verify");
  const muted = { color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 17 };

  return (
    <View style={styles.turn}>
      <View
        accessible
        accessibilityLabel={`Siz: ${turn.question}`}
        style={[styles.question, { backgroundColor: colors.accentLight }]}
      >
        <Text style={{ color: colors.textPrimary, fontSize: FontSize.md, lineHeight: 21 }}>{turn.question}</Text>
      </View>

      {turn.answer ? <AnswerText text={turn.answer} citations={turn.citations} streaming={streaming} /> : null}

      {waiting ? (
        <View style={styles.progress} accessible accessibilityRole="progressbar" accessibilityLabel={progressLabel(turn.tool)}>
          <ActivityIndicator size="small" color={colors.accent} />
          <Text style={{ flex: 1, color: colors.textMuted, fontSize: FontSize.sm }}>{progressLabel(turn.tool)}</Text>
        </View>
      ) : null}

      {turn.state === "error" ? (
        <View style={[styles.error, { backgroundColor: colors.downSoft }]}>
          <Text accessibilityRole="alert" style={{ color: colors.textPrimary, fontSize: FontSize.sm, lineHeight: 19 }}>
            {turn.error}
          </Text>
          {onRetry ? <RetryButton onPress={() => onRetry(turn.id)} /> : null}
        </View>
      ) : null}
      {turn.state === "stopped" ? (
        <View>
          <Text style={{ color: colors.textMuted, fontSize: FontSize.sm }}>Yanıt durduruldu.</Text>
          {onRetry ? <RetryButton onPress={() => onRetry(turn.id)} /> : null}
        </View>
      ) : null}
      {cut && turn.answer ? <Text style={muted}>{PARTIAL_ANSWER_NOTE}</Text> : null}

      {turn.state === "done" || turn.state === "refused" ? (
        <>
          <SourceList citations={turn.citations} onExpand={onExpandSources} />
          {turn.disclaimer ? <Text style={muted}>{turn.disclaimer}</Text> : null}
        </>
      ) : null}
    </View>
  );
});

const styles = StyleSheet.create({
  turn: { gap: Spacing.md },
  question: {
    alignSelf: "flex-end",
    maxWidth: "85%",
    borderRadius: BorderRadius.lg,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
  },
  progress: { flexDirection: "row", alignItems: "center", gap: Spacing.sm },
  error: { borderRadius: BorderRadius.md, paddingHorizontal: Spacing.md, paddingTop: Spacing.md, paddingBottom: Spacing.xs },
  retry: { minHeight: 44, flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: 6 },
});
