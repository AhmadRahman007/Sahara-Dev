import path from "path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Keep Turbopack inside frontend/. A stray package-lock.json in the repo root made it treat the whole repo
  // (.venv, training data, models) as the project, so it watched hundreds of thousands of files and hung.
  turbopack: {
    root: path.join(__dirname),
  },
};

export default nextConfig;
