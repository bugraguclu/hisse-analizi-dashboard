import React, { useMemo, useState } from "react";
import { useRouter } from "expo-router";
import { StyleSheet, Text, View } from "react-native";
import { atlasHref, type AtlasConcept } from "../../../dashboard/src/lib/atlas.ts";
import { ConceptList } from "../../components/atlas/AtlasRows";
import { AtlasSearchField } from "../../components/atlas/AtlasSearchField";
import { AtlasShell } from "../../components/atlas/AtlasShell";
import { ATLAS_SECTIONS, searchAtlas } from "../../lib/atlasModel";
import { StackHeader } from "../../components/StackScreen";
import { EmptyCard } from "../../components/StatusViews";
import { SectionHeader } from "../../components/ui";
import { Spacing, Type, useThemeColors } from "../../lib/theme";

export default function AtlasScreen() {
  const router = useRouter();
  const colors = useThemeColors();
  const [query, setQuery] = useState("");
  const matches = useMemo(() => searchAtlas(query), [query]);
  const open = (concept: AtlasConcept) => router.push(atlasHref(concept.slug) as never);

  return (
    <AtlasShell>
      <StackHeader title="Kavram Atlası" />
      <Text style={[Type.body, { color: colors.textSecondary, lineHeight: 21 }]}>
        Oranların ve göstergelerin ne anlattığı, nasıl hesaplandığı ve nerede yanıltabileceği.
      </Text>
      <AtlasSearchField value={query} onChange={setQuery} />

      {matches === null ? (
        ATLAS_SECTIONS.map((section) => (
          <View key={section.category} style={styles.section}>
            <SectionHeader title={section.title} />
            <ConceptList concepts={section.concepts} onOpen={open} />
          </View>
        ))
      ) : matches.length > 0 ? (
        <View style={styles.section}>
          <Text style={[Type.footnote, { color: colors.textMuted }]}>{matches.length} kavram bulundu</Text>
          <ConceptList concepts={matches} onOpen={open} />
        </View>
      ) : (
        <EmptyCard
          icon="magnifyingglass"
          title="Kavram bulunamadı"
          message={`"${query.trim()}" ile eşleşen kavram yok. Başka bir kelime deneyin.`}
        />
      )}
    </AtlasShell>
  );
}

const styles = StyleSheet.create({
  section: { gap: Spacing.sm },
});
