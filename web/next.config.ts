import type { NextConfig } from "next";

// Where FastAPI runs. In development Next.js forwards /api/v1 there, so the browser sees one
// origin and the session cookies stay first-party. In production Caddy sends /api/* straight to
// FastAPI before Next.js is reached, and this rewrite is never used.
const API_ORIGIN = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  {
    key: "Content-Security-Policy",
    value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'",
  },
];

const nextConfig: NextConfig = {
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  // The development badge sits over the sidebar's collapse button; errors still open the overlay.
  devIndicators: false,
  experimental: {
    // The dashboards wait for the signed-in user before rendering a page, so Next's default
    // check that every page renders in the static shell ("instant navigation") flags them all.
    // Validate only segments that opt in with `export const instant` (pinned on purpose).
    instantInsights: { validationLevel: "manual-warning" },
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API_ORIGIN}/api/v1/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
