import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const SERVICE = "http://127.0.0.1:8420";

export default defineConfig({
  base: "/",
  plugins: [react()],
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false, chunkSizeWarningLimit: 1000 },
  server: {
    // Changes are refused unless Host and Origin are the service itself, so the dev
    // server presents the service's own origin on the way through.
    proxy: {
      "/api": { target: SERVICE, changeOrigin: true, headers: { Origin: SERVICE } },
      "/static": { target: SERVICE, changeOrigin: true },
      "/media": { target: SERVICE, changeOrigin: true },
      "/agent": { target: SERVICE, changeOrigin: true },
    },
  },
});
