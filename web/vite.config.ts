import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// VITE_DEMO=1 builds a self-contained demo (fake API, placeholder media) for previewing the UI.
const demo = process.env.VITE_DEMO === "1";

export default defineConfig({
  base: demo ? "./" : "/",
  publicDir: demo ? "demo-public" : false,
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
      "/files": "http://localhost:8000",
    },
  },
});
