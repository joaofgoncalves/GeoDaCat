import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const server = "http://127.0.0.1:8747";

const [, version] =
  /__version__ = "(.+)"/.exec(readFileSync("../server/geodacat/__init__.py", "utf8")) ?? [];

export default defineConfig({
  plugins: [react()],
  define: { __VERSION__: JSON.stringify(version) },
  build: { target: "es2023", chunkSizeWarningLimit: 1200 },
  worker: { format: "es" },
  optimizeDeps: { exclude: ["maplibre-gl"] },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    fs: { allow: [".", "../docs", "../aidecl.json"] }, // the user guide, the AI declaration
    proxy: {
      // The server accepts only its own origin, so the proxy speaks in its name.
      "/api": { target: server, changeOrigin: true, headers: { origin: server } },
    },
  },
});
