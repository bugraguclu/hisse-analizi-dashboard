import React from "react";
import { useRouter } from "expo-router";
import { StyleSheet, Text, View } from "react-native";
import {
  ATLAS_CATEGORY_LABELS,
  atlasHref,
  getRelatedConcepts,
  type AtlasActionKind,
  type AtlasConcept,
} from "../../../dashboard/src/lib/atlas.ts";
import { actionLabel, atlasActions, atlasNeighbours, formulaLines, plainText } from "../../lib/atlasModel";
import { openAppPath } from "../../lib/openAppPath";
import { BorderRadius, FontSize, Spacing, Type, useThemeColors } from "../../lib/theme";
import { SectionCard } from "../StatusViews";
import { Card, Icon, type IconName, SectionHeader, Touchable } from "../ui";
import { AtlasRow, ConceptList } from "./AtlasRows";

const ACTION_KINDS: Record<AtlasActionKind, { label: string; icon: IconName }> = {
  screener: { label: "Hazır tarama", icon: "line.3.horizontal.decrease.circle" },
  chart: { label: "Grafik ve analiz", icon: "chart.xyaxis.line" },
  macro: { label: "Makro ekranı", icon: "globe" },
  sector: { label: "Sektör sayfası", icon: "square.grid.2x2" },
  index: { label: "Endeks sayfası", icon: "chart.bar" },
};

/** Everything below the back button on a concept screen. */
export function AtlasConceptBody({ concept }: { concept: AtlasConcept }) {
  const router = useRouter();
  const colors = useThemeColors();
  const actions = atlasActions(concept);
  const related = getRelatedConcepts(concept);
  const { previous, next } = atlasNeighbours(concept.slug);
  const bodyText = [styles.body, { color: colors.textSecondary }];
  // Replace, so going back leaves the atlas page instead of retracing every step.
  const step = (target: AtlasConcept) => router.replace(atlasHref(target.slug) as never);

  return (
    <>
      <View style={styles.heading}>
        <View style={styles.meta}>
          <View style={[styles.badge, { backgroundColor: colors.fill }]}>
            <Text style={{ color: colors.textPrimary, fontSize: FontSize.xs, fontWeight: "600" }}>{concept.badge}</Text>
          </View>
          <Text style={[Type.footnote, { color: colors.textMuted, flexShrink: 1 }]}>
            {ATLAS_CATEGORY_LABELS[concept.category].tr}
          </Text>
        </View>
        <Text style={[Type.title, { color: colors.textPrimary }]} accessibilityRole="header">
          {concept.title.tr}
        </Text>
        <Text style={bodyText}>{concept.intro.tr}</Text>
      </View>

      {concept.formula ? (
        <SectionCard title="Formül">
          {formulaLines(concept.formula.tr).map((line) => (
            <Text key={line} selectable style={[styles.formula, { color: colors.textPrimary }]}>
              {line}
            </Text>
          ))}
        </SectionCard>
      ) : null}

      {concept.example ? (
        <SectionCard title="Örnek hesap" subtitle="Rakamlar temsilidir.">
          <Text style={bodyText}>{concept.example.tr}</Text>
        </SectionCard>
      ) : null}

      <SectionCard title="Neye dikkat etmeli?">
        {concept.points.tr.map((point) => (
          <View key={point} style={styles.point}>
            <View style={[styles.dot, { backgroundColor: colors.accent }]} />
            <Text style={[bodyText, { flex: 1 }]}>{point}</Text>
          </View>
        ))}
      </SectionCard>

      <SectionCard title="Nasıl hesaplıyoruz?">
        <Text style={bodyText}>{plainText(concept.methodology.tr)}</Text>
        <Text style={[Type.footnote, { color: colors.textMuted, lineHeight: 17 }]}>
          Veri kaynağı: {concept.source.tr}
        </Text>
      </SectionCard>

      {actions.length > 0 ? (
        <View style={styles.section}>
          <SectionHeader title="Uygulamada gör" />
          <Card padded={false}>
            {actions.map((action, index) => (
              <AtlasRow
                key={action.href}
                overline={ACTION_KINDS[action.kind].label}
                icon={ACTION_KINDS[action.kind].icon}
                title={actionLabel(action.label.tr)}
                description={action.description.tr}
                isLast={index === actions.length - 1}
                onPress={() => openAppPath(action.href)}
              />
            ))}
          </Card>
        </View>
      ) : null}

      {related.length > 0 ? (
        <View style={styles.section}>
          <SectionHeader title="İlgili kavramlar" />
          <ConceptList concepts={related} onOpen={(item) => router.push(atlasHref(item.slug) as never)} />
        </View>
      ) : null}

      <View style={styles.steps}>
        {previous ? <StepButton direction="previous" concept={previous} onPress={() => step(previous)} /> : null}
        {next ? <StepButton direction="next" concept={next} onPress={() => step(next)} /> : null}
      </View>
    </>
  );
}

function StepButton({
  direction,
  concept,
  onPress,
}: {
  direction: "previous" | "next";
  concept: AtlasConcept;
  onPress: () => void;
}) {
  const colors = useThemeColors();
  const isNext = direction === "next";
  const label = isNext ? "Sonraki kavram" : "Önceki kavram";
  const align = { textAlign: isNext ? "right" : "left" } as const;
  return (
    <Touchable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${label}: ${concept.title.tr}`}
      style={[styles.step, { backgroundColor: colors.bgCard, borderColor: colors.border }]}
    >
      {isNext ? null : <Icon name="chevron.left" size={12} color={colors.accent} weight="semibold" />}
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[Type.footnote, align, { color: colors.textMuted }]}>{label}</Text>
        <Text style={[Type.callout, align, { color: colors.textPrimary }]}>{concept.title.tr}</Text>
      </View>
      {isNext ? <Icon name="chevron.right" size={12} color={colors.accent} weight="semibold" /> : null}
    </Touchable>
  );
}

const styles = StyleSheet.create({
  heading: { gap: Spacing.sm },
  meta: { flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: Spacing.sm },
  badge: { borderRadius: BorderRadius.sm, paddingHorizontal: Spacing.sm, paddingVertical: 3 },
  body: { fontSize: FontSize.md, lineHeight: 22 },
  formula: { fontSize: FontSize.md, fontWeight: "600", lineHeight: 23 },
  point: { flexDirection: "row", gap: Spacing.md },
  dot: { width: 6, height: 6, borderRadius: 3, marginTop: 8 },
  section: { gap: Spacing.sm },
  steps: { gap: Spacing.sm },
  step: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    minHeight: 56,
    paddingHorizontal: Spacing.lg,
    paddingVertical: Spacing.sm,
    borderRadius: BorderRadius.lg,
    borderWidth: StyleSheet.hairlineWidth,
  },
});
