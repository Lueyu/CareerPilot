import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const EXT_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const ESBUILD_ENTRY = resolve(EXT_ROOT, "../../web/node_modules/esbuild/lib/main.js");
const { build } = await import(pathToFileURL(ESBUILD_ENTRY).href);

const distDir = resolve(EXT_ROOT, "dist");
mkdirSync(distDir, { recursive: true });

await build({
  entryPoints: [
    resolve(EXT_ROOT, "src/background.ts"),
    resolve(EXT_ROOT, "src/popup.ts"),
  ],
  outdir: distDir,
  bundle: true,
  format: "esm",
  platform: "browser",
  target: ["chrome116", "es2022"],
  sourcemap: false,
  logLevel: "info",
});
