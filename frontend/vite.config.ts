import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// En producción Caddy sirve frontend/dist y proxyea /api/* al backend (infra/Caddyfile).
// En desarrollo, el dev server de Vite hace lo mismo hacia el backend local.
// Backend configurable con AIMA_BACKEND_URL (default http://127.0.0.1:8000) o solo el puerto con
// AIMA_BACKEND_PUERTO. Se leen de la variable de entorno o de frontend/.env.local (no se commitea).
export default defineConfig(({ mode }) => {
  // loadEnv también toma las variables AIMA_* del entorno del proceso (tienen prioridad sobre los .env).
  const env = loadEnv(mode, ".", "AIMA_");
  // 127.0.0.1 y no "localhost": Node 18 resuelve localhost a ::1 y uvicorn escucha en IPv4.
  const backend = env.AIMA_BACKEND_URL ?? `http://127.0.0.1:${env.AIMA_BACKEND_PUERTO ?? "8000"}`;
  return {
    plugins: [react()],
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        "/api": {
          target: backend,
          changeOrigin: true,
        },
      },
    },
    build: {
      outDir: "dist",
      emptyOutDir: true,
      sourcemap: false,
    },
  };
});
