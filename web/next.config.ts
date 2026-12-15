import type { NextConfig } from "next";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

const SECURITY_HEADERS = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // The browser talks to /api on the same origin; Next forwards it to FastAPI.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
  compress: false, // keeps Server-Sent Events streaming unbuffered through the proxy
  experimental: {
    // A free-tier API can take a minute to wake up, and investigation streams stay open.
    proxyTimeout: 300_000,
  },
};

export default nextConfig;
