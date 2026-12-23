import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const forkodds = "http://127.0.0.1:8317";

export default defineConfig({
  base: "./",
  plugins: [react()],
  // Part of the Python package, so that `forkodds serve` works wherever it is installed.
  build: {
    outDir: "../src/forkodds/page",
    emptyOutDir: true,
    rolldownOptions: { input: ["index.html", "team.html"] },
  },
  // The example on the page is a real file, which the Python tests also run.
  server: { fs: { allow: [".."] }, proxy: { "/api": forkodds, "/reports": forkodds } },
});
