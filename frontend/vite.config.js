import { defineConfig } from "vite";

export default defineConfig({
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/video_feed": "http://127.0.0.1:8000",
      "/snapshots": "http://127.0.0.1:8000",
      "/assets": "http://127.0.0.1:8000",
    },
  },
  build: {
    assetsDir: "ui",
  },
});
