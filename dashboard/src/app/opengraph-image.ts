import { t } from "@/lib/i18n";
import { shareImage } from "@/lib/share-image";

/**
 * Share image of every page without one of its own (lib/page-metadata.ts links
 * it). In Turkish: link previews are fetched without the visitor's language.
 * A .ts file, like the other server-only routes, so the static demo leaves it out.
 */
export default function Image(): Promise<Response> {
  return shareImage({ title: "Hisse Analizi", text: t("meta.description", "tr"), maxAge: 86_400 });
}
