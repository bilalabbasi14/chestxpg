// Vite and Vitest configuration for the reviewer web app (decision 0013).
// The dev server runs on 5173, the API's default CORS origin, and proxies /api to the
// local read-only API (python -m chestxpg.webapi, 127.0.0.1:8000).
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
