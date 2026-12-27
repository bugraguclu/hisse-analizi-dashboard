import React from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { SectorDetail } from "../../components/discovery/SectorDetail";
import { StackScreen } from "../../components/StackScreen";
import { EmptyCard } from "../../components/StatusViews";
import { resolveSectorSlug } from "../../../dashboard/src/lib/discovery.ts";

export default function SectorDetailScreen() {
  const { slug = "" } = useLocalSearchParams<{ slug?: string }>();
  const router = useRouter();
  const sector = resolveSectorSlug(slug);
  if (!sector) {
    return (
      <StackScreen title="Sektörler">
        <EmptyCard
          title="Sayfa bulunamadı"
          message="Bu adreste bir sektör yok."
          actionLabel="Tüm sektörler"
          onAction={() => router.dismissTo("/sektor" as never)}
        />
      </StackScreen>
    );
  }
  return <SectorDetail key={sector.key} sectorKey={sector.key} />;
}
