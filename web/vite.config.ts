import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Local development: the FastAPI agent runs on :8000 (SERVIX_API_URL overrides it, e.g. for the
// deterministic browser-test stack). The frontend only ever uses relative paths (/api/*); in
// production Vercel rewrites them to the Railway backend. Nothing here ends up in the bundle.
const API = process.env.SERVIX_API_URL || "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": API,
      "/process": API,
      "/health": API,
    },
  },
  preview: {
    port: 4173,
    proxy: { "/api": API, "/process": API },
  },
  build: { sourcemap: false, chunkSizeWarningLimit: 700 },
});
