import { NextResponse, type NextRequest } from "next/server";

/**
 * Marks requests this web server forwards to the API, so the API knows one more set of
 * proxies (this server's own hop) sits between it and the browser and can rate-limit the
 * browser's address rather than this server's. The secret is shared with the API
 * (AFTERMATH_PROXY_SECRET there, PROXY_SECRET here) and never reaches the browser.
 */
export function proxy(request: NextRequest) {
  const headers = new Headers(request.headers);
  headers.delete("x-aftermath-proxy"); // never trust one sent by the browser
  const secret = process.env.PROXY_SECRET;
  if (secret) headers.set("x-aftermath-proxy", secret);
  return NextResponse.next({ request: { headers } });
}

export const config = { matcher: "/api/:path*" };
