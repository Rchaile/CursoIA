import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En producción Caddy sirve frontend/dist y proxyea /api/* al backend (infra/Caddyfile).
// En desarrollo, el dev server de Vite hace lo mismo hacia el backend local.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        // 127.0.0.1 y no "localhost": Node 18 resuelve localhost a ::1 y uvicorn escucha en IPv4.
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
  },
});
