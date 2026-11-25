import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The gateway (FastAPI) runs on :8000. The UI calls /api/* and Vite forwards it.
// DEMO_RESTORE_KEY (a restore-role key from .env.secrets) is added here, on the dev
// server, so it never ships to the browser. Without it the demo runs without restore.
const restoreKey = process.env.DEMO_RESTORE_KEY;

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        rewrite: (p) => p.replace(/^\/api/, ""),
        headers: restoreKey ? { "X-API-Key": restoreKey } : undefined,
      },
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
