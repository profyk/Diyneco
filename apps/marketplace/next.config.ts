import path from "node:path";

import type { NextConfig } from "next";

import { securityHeaders } from "../../packages/config/security-headers.mjs";

const config: NextConfig = {
  ...(process.env.NEXT_OUTPUT === "standalone"
    ? { output: "standalone" as const, outputFileTracingRoot: path.resolve(process.cwd(), "../..") }
    : {}),
  reactStrictMode: true,
  poweredByHeader: false,
  transpilePackages: ["@diyneco/api-client", "@diyneco/shared-ui"],
  async headers() {
    // "Near me" asks for the visitor's location on this site only (D106).
    return [{ source: "/:path*", headers: securityHeaders({ geolocation: true }) }];
  },
};

export default config;
