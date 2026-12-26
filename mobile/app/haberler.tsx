import React, { useState } from "react";
import { RefreshControl, Text } from "react-native";
import { NewsList } from "../components/NewsList";
import { StackScreen } from "../components/StackScreen";
import { EmptyCard, ErrorCard, FreshnessBanner, LoadingBlock } from "../components/StatusViews";
import { Card, PillButton, SegmentedControl, usePullToRefresh } from "../components/ui";
import { fetchLatestNews, NEWS_WINDOWS, type NewsWindow } from "../lib/newsApi";
import { FontSize, useThemeColors } from "../lib/theme";
import { isFetching, useResource } from "../lib/useResource";

/** Stories drawn at once: the list is not virtualized. */
const PAGE_SIZE = 40;

export default function NewsScreen() {
  const colors = useThemeColors();
  const [window, setWindow] = useState<NewsWindow>("24");
  const [visible, setVisible] = useState(PAGE_SIZE);
  const news = useResource({
    key: `news:latest:${window}`,
    // v2: the story list comes with its `truncated` flag.
    cacheKey: `news_latest_v2_${window}`,
    fetcher: (signal) => fetchLatestNews(window, signal),
    isEmpty: (data) => data.items.length === 0,
  });
  const pull = usePullToRefresh(news.reload, isFetching(news));
  const label = NEWS_WINDOWS.find((option) => option.id === window)?.label ?? "";
  const items = news.data?.items;

  const changeWindow = (next: NewsWindow) => {
    setWindow(next);
    setVisible(PAGE_SIZE);
  };

  return (
    <StackScreen
      title="Haberler"
      subtitle="Şirketlerle ilgili basın haberleri"
      refreshControl={<RefreshControl {...pull} tintColor={colors.accent} />}
    >
      <SegmentedControl options={NEWS_WINDOWS} value={window} onChange={changeWindow} />
      {items ? (
        <FreshnessBanner
          status={news.status}
          fetchedAt={news.fetchedAt}
          refreshing={news.refreshing}
          error={news.error}
          onRetry={news.reload}
        />
      ) : null}

      {!items ? (
        news.status === "error" ? (
          <ErrorCard
            title="Haberler alınamadı"
            message={news.error ?? "Bağlantı hatası."}
            onRetry={news.reload}
          />
        ) : (
          <LoadingBlock message="Haberler yükleniyor…" />
        )
      ) : items.length === 0 ? (
        <EmptyCard
          icon="newspaper"
          title="Haber yok"
          message={`Son ${label} içinde şirket haberi yok.`}
          actionLabel={window === "168" ? undefined : "Son 7 güne bak"}
          onAction={() => changeWindow("168")}
        />
      ) : (
        <>
          <Card padded={false}>
            <NewsList items={items.slice(0, visible)} />
          </Card>
          {items.length > visible ? (
            <PillButton
              label={`Daha fazla göster (${items.length - visible})`}
              onPress={() => setVisible((count) => count + PAGE_SIZE)}
            />
          ) : null}
          <Text style={{ color: colors.textMuted, fontSize: FontSize.xs, lineHeight: 17 }}>
            Kaynak: Google News. Başlıklar ilgili yayına aittir.
            {news.data?.truncated ? " Bu aralıktaki haberlerin yalnızca en yenileri listelenir." : ""}
          </Text>
        </>
      )}
    </StackScreen>
  );
}
