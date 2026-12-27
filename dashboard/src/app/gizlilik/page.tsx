import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { IS_DEMO } from "@/lib/demo";
import { pageMetadata } from "@/lib/page-metadata";
import { requestLocale } from "@/lib/request-locale";
import { PRIVACY } from "./content";
import { PrivacyView } from "./PrivacyView";

export async function generateMetadata(): Promise<Metadata> {
  const locale = await requestLocale();
  const { title, description } = PRIVACY[locale];
  return pageMetadata({ locale, title, description, path: "/gizlilik" });
}

export default function GizlilikPage() {
  // The text describes the server; the static demo has none.
  if (IS_DEMO) notFound();
  return <PrivacyView />;
}
