import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run build` writes the page into the backend's Python package, where FastAPI serves it.
// `npm run dev` serves it with live reload on http://127.0.0.1:5173 and forwards /api to the backend
// (start it in backend/ with `python -m halving.dashboard --no-browser`).
export default defineConfig({
  plugins: [react()],
  build: { outDir: "../backend/src/halving/dashboard/static", emptyOutDir: true },
  server: {
    host: "127.0.0.1",
    proxy: { "/api": { target: "http://127.0.0.1:8050", changeOrigin: true } },
  },
});
