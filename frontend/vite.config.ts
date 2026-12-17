import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev proxy: browser calls /api on the Vite port; Vite forwards to the FastAPI
// backend on 127.0.0.1:8000 (WSL2). No CORS surprises, no hardcoded backend host.
export default defineConfig({
  plugins: [react()],
  server: {
    // 0.0.0.0 (not 127.0.0.1): WSL2 localhost forwarding from the Windows browser
    // did not register a listener for a loopback-only Vite bind (verified 2026-12-18).
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
  build: { outDir: "dist" },
});
