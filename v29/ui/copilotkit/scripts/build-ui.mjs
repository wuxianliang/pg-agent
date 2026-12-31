// Build the chat UI bundle into dist/ui (index.html + client.js).
import { build } from "esbuild";
import { copyFileSync, mkdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outdir = path.join(root, "dist", "ui");
mkdirSync(outdir, { recursive: true });
await build({
  entryPoints: [path.join(root, "src", "ui", "main.tsx")],
  bundle: true,
  outfile: path.join(outdir, "client.js"),
  format: "iife",
  platform: "browser",
  target: ["chrome120"],
  jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' },
  logLevel: "info",
});
copyFileSync(path.join(root, "src", "ui", "index.html"), path.join(outdir, "index.html"));
console.log(`ui built -> ${outdir}`);
