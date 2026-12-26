import React from "react";
import { StyleSheet, Text, View } from "react-native";
import {
  parseAnswer,
  type Citation,
  type InlineToken,
} from "../../../dashboard/src/components/assistant/model.ts";
import { FontSize, Spacing, useThemeColors } from "../../lib/theme";
import { openCitation } from "./openCitation";

function Inline({ tokens, byId }: { tokens: InlineToken[]; byId: ReadonlyMap<number, Citation> }) {
  const colors = useThemeColors();
  return (
    <>
      {tokens.map((token, index) => {
        if (token.type === "text") return token.text;
        if (token.type === "strong") {
          return (
            <Text key={index} style={styles.strong}>
              {token.text}
            </Text>
          );
        }
        const citation = byId.get(token.id);
        return (
          <React.Fragment key={index}>
            {/* A plain hair space keeps neighbouring chips apart. */}
            {"\u200A"}
            <Text
              // While the answer streams its sources are not known yet, so the number leads nowhere.
              onPress={citation ? () => openCitation(citation) : undefined}
              accessibilityRole={citation ? "link" : undefined}
              style={[
                styles.chip,
                citation
                  ? { color: colors.accent, backgroundColor: colors.accentLight }
                  : { color: colors.textMuted, backgroundColor: colors.fill },
              ]}
            >
              {`\u00A0${token.id}\u00A0`}
            </Text>
          </React.Fragment>
        );
      })}
    </>
  );
}

/** Answer paragraphs, lists and headings, with `[n]` markers as chips that open their source. */
export function AnswerText({
  text,
  citations,
  streaming,
}: {
  text: string;
  citations: readonly Citation[];
  streaming: boolean;
}) {
  const colors = useThemeColors();
  const byId = new Map(citations.map((citation) => [citation.id, citation]));
  const blocks = parseAnswer(text, streaming ? undefined : new Set(byId.keys()));
  const color = { color: colors.textPrimary };
  return (
    <View style={styles.body}>
      {blocks.map((block, index) => {
        if (block.type === "list") {
          return (
            <View key={index} style={styles.list}>
              {block.items.map((item, i) => (
                <View key={i} style={styles.item}>
                  <Text style={[styles.text, { color: colors.textMuted }]} accessible={false}>
                    •
                  </Text>
                  <Text style={[styles.text, styles.itemText, color]}>
                    <Inline tokens={item} byId={byId} />
                  </Text>
                </View>
              ))}
            </View>
          );
        }
        return (
          <Text
            key={index}
            accessibilityRole={block.type === "heading" ? "header" : undefined}
            style={[styles.text, block.type === "heading" ? styles.strong : null, color]}
          >
            <Inline tokens={block.tokens} byId={byId} />
          </Text>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  body: { gap: Spacing.md },
  text: { fontSize: FontSize.md, lineHeight: 22 },
  strong: { fontWeight: "600" },
  list: { gap: 6 },
  item: { flexDirection: "row", gap: Spacing.sm },
  itemText: { flex: 1 },
  chip: { fontSize: FontSize.xs, fontWeight: "600", fontVariant: ["tabular-nums"] },
});
