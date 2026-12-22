import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Dev server on 5180 (strict: never silently move to another port); /api is proxied to the backend on 8020.
// WEB_PORT and API_PORT override both, for a second copy running beside the first.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", ["WEB_PORT", "API_PORT"]);
  const webPort = Number(env.WEB_PORT || 5180);
  const apiTarget = `http://127.0.0.1:${env.API_PORT || 8020}`;
  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: "127.0.0.1",
      port: webPort,
      strictPort: true,
      proxy: { "/api": { target: apiTarget, changeOrigin: false } },
    },
    preview: { host: "127.0.0.1", port: webPort, strictPort: true, proxy: { "/api": apiTarget } },
    build: {
      sourcemap: true,
      rolldownOptions: {
        output: {
          // Libraries change less often than the app: their own chunks cache across releases and keep the entry small.
          codeSplitting: {
            groups: [
              { name: "react", test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/, priority: 30 },
              { name: "router-query", test: /node_modules[\\/](react-router|@tanstack)[\\/]/, priority: 20 },
              { name: "ui", test: /node_modules[\\/](@radix-ui|@floating-ui|lucide-react)[\\/]/, priority: 10 },
            ],
          },
        },
      },
    },
  };
});
