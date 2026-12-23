import path from "node:path";
import type { NextConfig } from "next";

/** GitHub Pages serves the site below /forkodds, Netlify at the top. */
const basePath = process.env.BASE_PATH ?? "";

const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  basePath,
  env: { NEXT_PUBLIC_BASE_PATH: basePath },
  images: { unoptimized: true },
  // The simulation in ../web and the guides in ../docs are used as they are.
  turbopack: { root: path.join(import.meta.dirname, "..") },
  devIndicators: false,
  agentRules: false,
};

export default config;
