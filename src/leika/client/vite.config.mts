import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import browserslistToEsbuild from "browserslist-to-esbuild";
import { defineConfig } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";

import { createThirdPartyNotices } from "./vite-plugin-third-party-notices.mts";

export default defineConfig(({ command }) => {
  const notices = createThirdPartyNotices();
  // viteSingleFile inlines every asset and dynamic import of the main build
  // into the page; only a worker stays a file of its own.
  const buildPlugins =
    command === "build" ? [viteSingleFile(), notices.plugin] : [];
  return {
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
    build: { outDir: "build", target: browserslistToEsbuild() },
    worker: {
      format: "es",
      plugins: notices.workerPlugins,
      // A worker loads only when the page starts one. The server serves
      // `assets/` beside the page, cached for good by each name's content hash.
      rollupOptions: { output: { entryFileNames: "assets/[name]-[hash].js" } },
    },
  };
});
