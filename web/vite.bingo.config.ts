import { defineConfig } from "vite";

// The bingo page: a separate small build served from /bingo/ (pipeline.publish target `bingo`).
export default defineConfig({
  root: "bingo",
  base: "/bingo/",
  publicDir: false,
  build: { outDir: "../dist-bingo", emptyOutDir: true },
});
