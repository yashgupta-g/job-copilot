import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // Self-contained server bundle for the Docker image (node .next/standalone/server.js).
  output: "standalone",
  // This app lives inside a monorepo-style folder; pin the root so Turbopack
  // doesn't pick up lockfiles from parent directories.
  turbopack: { root: __dirname },
};

export default nextConfig;
