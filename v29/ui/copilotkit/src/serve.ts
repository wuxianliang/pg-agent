/**
 * `pnpm start`: build-free entrypoint that serves the BFF and the built UI.
 *
 * Required env: V29_CONTROL_TOKEN (never given to the browser).
 * Optional: V29_CONTROL_URL (loopback http), V29_PRINCIPAL, V29_BFF_PORT,
 *           V29_UI_DIR (default ./dist/ui), V29_UI_SESSION_TOKEN, V29_UI_TITLE.
 */

import path from "node:path";
import { fileURLToPath } from "node:url";

import { createBff } from "./bff.ts";
import { loadConfig } from "./config.ts";

const here = path.dirname(fileURLToPath(import.meta.url));
const config = loadConfig({
  ...process.env,
  V29_UI_DIR: process.env.V29_UI_DIR ?? path.join(here, "..", "dist", "ui"),
});
const bff = await createBff({ config });
console.log(`v29 BFF listening on ${bff.url} (control ${config.controlUrl})`);
const shutdown = async (): Promise<void> => {
  await bff.close();
  process.exit(0);
};
process.on("SIGINT", () => void shutdown());
process.on("SIGTERM", () => void shutdown());
