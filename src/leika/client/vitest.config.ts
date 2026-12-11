import { fileURLToPath, URL } from "node:url";

import { defineConfig } from "vitest/config";

// Not vite.config.mts: Vitest runs its own Vite, which the build plugins warn on.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
});
