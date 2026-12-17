import type { NextConfig } from "next";

// Static export: Amplify Hosting serves plain files from `out/`.
// All data comes from the WarmChain API at runtime; no Next.js server.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
};

export default nextConfig;
