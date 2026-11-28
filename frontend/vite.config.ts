import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Same-origin /api in development, so the session cookie works without CORS.
    proxy: { "/api": { target: process.env.CODECLARITY_API ?? "http://127.0.0.1:8000", changeOrigin: false } },
  },
  // three.js and Monaco are large and loaded lazily, only on the screens that use them.
  build: { chunkSizeWarningLimit: 4000 },
});
