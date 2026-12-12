import { fileURLToPath, URL } from "node:url";
import { brotliCompressSync, constants } from "node:zlib";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import browserslistToEsbuild from "browserslist-to-esbuild";
import { defineConfig, type Plugin } from "vite";

import { createThirdPartyNotices } from "./vite-plugin-third-party-notices.mts";

/** A Brotli copy beside each script and stylesheet, which the server sends to a
 * browser that accepts it instead of compressing the file when first asked. */
const brotliCopies: Plugin = {
  name: "leika-brotli-copies",
  generateBundle: {
    // After every other plugin, so each copy matches the file as written.
    order: "post",
    handler(_options, bundle) {
      for (const file of Object.values(bundle)) {
        if (!/\.(?:js|css)$/.test(file.fileName)) continue;
        this.emitFile({
          type: "asset",
          fileName: `${file.fileName}.br`,
          source: brotliCompressSync(
            file.type === "chunk" ? file.code : file.source,
            {
              params: {
                [constants.BROTLI_PARAM_QUALITY]: constants.BROTLI_MAX_QUALITY,
              },
            },
          ),
        });
      }
    },
  },
};

export default defineConfig(({ command }) => {
  const notices = createThirdPartyNotices();
  const buildPlugins =
    command === "build" ? [notices.plugin, brotliCopies] : [];
  return {
    // Relative, so a page served under a path prefix finds its files beside it.
    base: "./",
    plugins: [tailwindcss(), react(), ...buildPlugins],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
        // The browser export uses document.createElement, unavailable in a
        // Markdown worker. The default export is the equivalent entity table.
        "decode-named-character-reference": fileURLToPath(
          import.meta.resolve("decode-named-character-reference"),
        ),
      },
    },
    server: { port: 3000, hmr: { port: 1025 } },
    build: {
      outDir: "build",
      target: browserslistToEsbuild(),
      // Every supported browser preloads modules itself.
      modulePreload: { polyfill: false },
      // Geist's Latin subset comes with the stylesheet, so the first paint
      // has it; the other subsets load when text first needs them.
      assetsInlineLimit: (file: string) =>
        file.endsWith("geist-latin-wght-normal.woff2") || undefined,
    },
    worker: {
      format: "es",
      plugins: notices.workerPlugins,
      // A worker loads only when the page starts one. The server serves
      // `assets/` beside the page, cached for good by each name's content hash.
      rollupOptions: { output: { entryFileNames: "assets/[name]-[hash].js" } },
    },
  };
});
