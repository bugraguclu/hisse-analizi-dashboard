import type { Metadata } from "next";
import { HomeView } from "@/components/dashboard/HomeView";
import { t } from "@/lib/i18n";
import { pageMetadata } from "@/lib/page-metadata";
import { requestLocale } from "@/lib/request-locale";

export async function generateMetadata(): Promise<Metadata> {
  const locale = await requestLocale();
  const title = t("meta.title", locale);
  return {
    ...pageMetadata({ locale, title, description: t("meta.description", locale), path: "/" }),
    // Already carries the site name: skip the layout's "%s · Hisse Analizi".
    title: { absolute: title },
  };
}

export default function DashboardPage() {
  return <HomeView />;
}
