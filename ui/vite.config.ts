import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The gateway (FastAPI) runs on :8000. The UI calls /api/* and Vite forwards it.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") },
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
