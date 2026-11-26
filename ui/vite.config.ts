import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The gateway (FastAPI) runs on :8000. In development the UI calls /api/* and Vite forwards it.
// The built UI (ui/dist) is served by the gateway itself, so production calls need no prefix.
// Demo keys come from the gateway's /demo/session (DEMO_MODE, localhost only) and live in memory.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") },
    },
  },
  build: { chunkSizeWarningLimit: 600 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
