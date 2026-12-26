import React from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { View } from "react-native";
import { atlasHref, getAtlasConcept } from "../../../dashboard/src/lib/atlas.ts";
import { AtlasConceptBody } from "../../components/atlas/AtlasConceptBody";
import { AtlasShell } from "../../components/atlas/AtlasShell";
import { StackScreen } from "../../components/StackScreen";
import { EmptyCard } from "../../components/StatusViews";
import { IconButton } from "../../components/ui";

export default function AtlasConceptScreen() {
  const { slug = "" } = useLocalSearchParams<{ slug?: string }>();
  const router = useRouter();
  const concept = getAtlasConcept(slug);

  if (!concept) {
    return (
      <StackScreen title="Kavram Atlası">
        <EmptyCard
          title="Kavram bulunamadı"
          message="Bu adreste bir kavram yok."
          actionLabel="Tüm kavramları aç"
          onAction={() => router.replace(atlasHref() as never)}
        />
      </StackScreen>
    );
  }

  return (
    // Keyed by concept so previous/next always starts at the top.
    <AtlasShell key={concept.slug}>
      <View style={{ flexDirection: "row" }}>
        <IconButton
          icon="chevron.left"
          label="Geri"
          onPress={() => (router.canGoBack() ? router.back() : router.replace(atlasHref() as never))}
        />
      </View>
      <AtlasConceptBody concept={concept} />
    </AtlasShell>
  );
}
