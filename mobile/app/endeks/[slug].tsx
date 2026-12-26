import React from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { IndexDetail } from "../../components/discovery/IndexDetail";
import { StackScreen } from "../../components/StackScreen";
import { EmptyCard } from "../../components/StatusViews";
import { resolveIndexSlug } from "../../../dashboard/src/lib/discovery.ts";

export default function IndexDetailScreen() {
  const { slug = "" } = useLocalSearchParams<{ slug?: string }>();
  const router = useRouter();
  const entry = resolveIndexSlug(slug)?.entry;
  if (!entry) {
    return (
      <StackScreen title="Endeksler">
        <EmptyCard
          title="Sayfa bulunamadı"
          message="Bu adreste bir endeks yok."
          actionLabel="Tüm endeksler"
          onAction={() => router.dismissTo("/endeks" as never)}
        />
      </StackScreen>
    );
  }
  return <IndexDetail key={entry.code} entry={entry} />;
}
