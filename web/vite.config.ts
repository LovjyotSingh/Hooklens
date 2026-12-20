import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // No data: URLs: the CSP only allows fonts and images from the same origin.
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false, assetsInlineLimit: 0 },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/h": "http://127.0.0.1:8000",
    },
  },
  test: { environment: "node" },
});
