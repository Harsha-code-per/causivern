// Server-only access checks. Visitors sign in to their own account and hold a session cookie
// that only the API can validate. The operator password guards server settings.
// The operator's API token never reaches the browser.
import { createHash, timingSafeEqual } from "node:crypto";

export const SESSION_COOKIE = "causivern_session";

/** The account session in a Cookie header, if it has the right shape. The API decides if it is valid. */
export function sessionToken(cookies: string | null): string | null {
  return cookies?.match(/(?:^|;\s*)causivern_session=(cs_[A-Za-z0-9_-]{43})(?:;|$)/)?.[1] ?? null;
}

/** Whether a request comes from a signed-in account or from the operator. */
export function accessStatus(headers: Headers): 200 | 401 {
  return sessionToken(headers.get("cookie")) || webAuthStatus(headers.get("authorization")) === 200 ? 200 : 401;
}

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
  return new Response(status === 401 ? "Operator sign-in required" : "Operator access is not configured", {
    status,
    headers: { "Cache-Control": "no-store", ...(status === 401 ? { "WWW-Authenticate": 'Basic realm="Causivern operator", charset="UTF-8"' } : {}) },
  });
}

// For server settings: returns the failure response, or null for the operator.
// Each route calls this itself so it stays protected even if proxy.ts is loosened.
export function requireOperator(request: Request): Response | null {
  const status = webAuthStatus(request.headers.get("authorization"));
  return status === 200 ? null : authFailure(status);
}

// Browser-initiated mutations must come from the configured site origin.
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

// Pages anyone may open without an account. They never read live data: the demo renders
// synthetic fixtures only, /api/wake only reports whether the API host is up, and the account
// routes only create or end a session. Everything else needs an account or the operator.
const PUBLIC_PAGES = new Set([
  "/", "/demo", "/proof", "/icon.svg", "/api/wake",
  "/signup", "/signin", "/api/account", "/api/session", "/api/signout",
]);

export function isPublicPath(pathname: string): boolean {
  return PUBLIC_PAGES.has(pathname) || /^\/(images\/[\w.-]+\.webp|samples\/[\w-]+\.json)$/.test(pathname);
}

/** Server settings belong to the operator, not to accounts. */
export function isOperatorPath(pathname: string): boolean {
  return /^\/(api\/)?settings(\/|$)/.test(pathname);
}
