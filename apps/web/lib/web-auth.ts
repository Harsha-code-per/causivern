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
