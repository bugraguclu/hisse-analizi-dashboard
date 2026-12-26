/**
 * Lets `node --test` load modules written with the bundler's import style: "@/…" and
 * extensionless relative paths. Import it for its side effect, then `await import()` the
 * module under test. locale-context (JSX) is replaced by a Turkish-only `useLocale`.
 */
import { existsSync } from "node:fs";
import * as nodeModule from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

type Resolved = { url: string; shortCircuit?: boolean };
type NextResolve = (specifier: string, context: { parentURL?: string }) => Resolved;
// Missing from @types/node 20; in Node since 22.15.
const { registerHooks } = nodeModule as unknown as {
  registerHooks: (hooks: { resolve: (specifier: string, context: { parentURL?: string }, next: NextResolve) => Resolved }) => void;
};

const SRC = new URL("../../", import.meta.url);
const LOCALE_STUB = `data:text/javascript,${encodeURIComponent('export const useLocale = () => ({ locale: "tr" });')}`;

registerHooks({
  resolve(specifier, context, next) {
    if (specifier === "@/lib/locale-context") return { url: LOCALE_STUB, shortCircuit: true };
    const base = specifier.startsWith("@/")
      ? new URL(specifier.slice(2), SRC)
      : /^\.\.?\//.test(specifier) && context.parentURL?.startsWith(SRC.href)
        ? new URL(specifier, context.parentURL)
        : null;
    if (!base) return next(specifier, context);
    const file = [fileURLToPath(base), `${fileURLToPath(base)}.ts`].find((path) => /\.\w+$/.test(path) && existsSync(path));
    return next(file ? pathToFileURL(file).href : specifier, context);
  },
});
