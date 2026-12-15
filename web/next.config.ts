import type { NextConfig } from "next";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  // The browser talks to /api on the same origin; Next forwards it to FastAPI.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
  compress: false, // keeps Server-Sent Events streaming unbuffered through the proxy
};

export default nextConfig;
