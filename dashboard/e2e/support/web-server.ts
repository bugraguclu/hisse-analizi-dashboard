/**
 * Runs the production build the way the Docker image does: the standalone server
 * with the static files copied next to it.
 *
 *   npm run build && API_URL=… PORT=… node e2e/support/web-server.ts
 */
import { cpSync, existsSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const root = path.resolve(import.meta.dirname, "../..");
const server = path.join(root, ".next/standalone/server.js");
if (!existsSync(server)) throw new Error("No production build: run `npm run build` first.");
cpSync(path.join(root, ".next/static"), path.join(root, ".next/standalone/.next/static"), { recursive: true });
cpSync(path.join(root, "public"), path.join(root, ".next/standalone/public"), { recursive: true });
await import(pathToFileURL(server).href);
