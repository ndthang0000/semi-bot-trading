import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const apiProxyTarget = process.env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [
    react(),
    {
      name: "verify-trading-dashboard",
      apply: "build",
      enforce: "post",
      generateBundle(_, bundle) {
        // Inspect this build before Vite writes dist. Old hashed assets cannot satisfy the check.
        const chunks = Object.values(bundle).flatMap(file => file.type === "chunk" ? [file.code] : []);
        const hasTab = chunks.some(code =>
          code.includes("inspector-tabs") && code.includes("ai-analyst") && code.includes("AI Analyst")
        );
        if (!hasTab || !chunks.some(code => code.includes("/api/market-analyst"))) {
          this.error("Missing AI Analyst tab or API client. Dashboard build blocked.");
        }
        if (!chunks.some(code => code.includes("/api/quick-orders"))) {
          this.error("Missing Quick Order API client. Dashboard build blocked.");
        }
      },
    },
  ],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: apiProxyTarget,
        changeOrigin: true,
      },
    },
  },
});
