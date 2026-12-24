// Server-only local reviewer authentication. API credentials never reach the browser.
import { createHash, timingSafeEqual } from "node:crypto";

export function webAuthStatus(authorization: string | null): 200 | 401 | 503 {
  const expected = process.env.CAUSIVERN_WEB_ACCESS_TOKEN;
  if (!expected || expected.length < 16 || expected === process.env.CAUSIVERN_API_TOKEN) return 503;
  const parts = authorization?.split(" ") ?? [];
  if (parts.length !== 2 || parts[0].toLowerCase() !== "basic") return 401;
  let supplied: string;
  try { supplied = Buffer.from(parts[1], "base64").toString("utf8"); } catch { return 401; }
  const hash = (value: string) => createHash("sha256").update(value).digest();
  return timingSafeEqual(hash(supplied), hash("reviewer:" + expected)) ? 200 : 401;
}

export function authFailure(status: 401 | 503): Response {
  return new Response(status === 401 ? "Reviewer authentication required" : "Live reviewer access is not configured", {
    status,
    headers: { "Cache-Control": "no-store", ...(status === 401 ? { "WWW-Authenticate": 'Basic realm="Causivern reviewer", charset="UTF-8"' } : {}) },
  });
}

// Returns the auth failure response for a proxy route, or null when the reviewer is authenticated.
// Each route calls this itself so it stays protected even if proxy.ts is loosened.
export function requireReviewer(request: Request): Response | null {
  const status = webAuthStatus(request.headers.get("authorization"));
  return status === 200 ? null : authFailure(status);
}

// Browser-initiated mutations must come from the configured reviewer origin.
export function isAllowedOrigin(
  request: Request,
  configuredOrigin: string | undefined = process.env.CAUSIVERN_WEB_ORIGIN,
): boolean {
  const origin = request.headers.get("origin");
  const allowed = configuredOrigin
    ? [configuredOrigin]
    : ["http://localhost:3000", "http://127.0.0.1:3000"];
  return origin !== null && allowed.includes(origin);
}

// Pages anyone may open without the reviewer password. They never read live data:
// the demo renders synthetic fixtures only, and /api/wake only reports whether the API host is
// up. Everything else, including every other /api route, stays behind reviewer authentication.
const PUBLIC_PAGES = new Set(["/", "/demo", "/proof", "/icon.svg", "/api/wake"]);

export function isPublicPath(pathname: string): boolean {
  return PUBLIC_PAGES.has(pathname) || /^\/images\/[\w.-]+\.webp$/.test(pathname);
}
