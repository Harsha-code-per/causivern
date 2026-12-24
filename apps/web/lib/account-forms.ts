// Creates and ends account sessions. The browser posts a plain HTML form, so signing in also
// works without JavaScript. The session token goes into an HttpOnly cookie and nowhere else.
import { readBoundedText } from "./incident-upload.ts";
import { SESSION_COOKIE, isAllowedOrigin, sessionToken } from "./web-auth.ts";

export type AccountAction = "signup" | "signin";
export const FORM_ERRORS = {
  invalid: "Enter an email address and a password of at least 10 characters.",
  exists: "An account with this email already exists. Sign in instead.",
  wrong: "That email and password do not match an account.",
  busy: "Too many attempts. Wait a few minutes, then try again.",
  waking: "The live system is still starting. Try again in a moment.",
  ended: "Your session has ended. Sign in again.",
} as const;
export type FormError = keyof typeof FORM_ERRORS;

const ERROR_FOR: Record<number, FormError> = { 401: "wrong", 409: "exists", 422: "invalid", 429: "busy" };
/** What the free host's gateway answers while the API wakes up. It also refuses cloud servers
 *  with a 429 web page; the API's own refusals are JSON. */
const isWaking = (response: Response) =>
  response.status >= 502 || (response.status !== 500 && !response.headers.get("content-type")?.includes("json"));
/** About 72 seconds: the host says a start can take a minute. */
const WAKE_TRIES = 25;

/** Only a path inside the workspace: a crafted link can never send someone to another site. */
export function safeNext(value: string | null | undefined): string {
  return value && /^\/workspace(\?[\w=&%.-]*)?$/.test(value) ? value : "/workspace";
}

function go(location: string, cookie?: string): Response {
  const headers = new Headers({ Location: location, "Cache-Control": "no-store" });
  if (cookie) headers.append("Set-Cookie", cookie);
  return new Response(null, { status: 303, headers });
}

function sessionCookie(request: Request, value: string, maxAge: number): string {
  const secure = request.headers.get("origin")?.startsWith("https:") ? "; Secure" : "";
  return `${SESSION_COOKIE}=${value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAge}${secure}`;
}

type Upstream = (path: string, init: RequestInit) => Promise<Response>;
type Deps = { fetchUpstream: Upstream | null; origin?: string; pause?: () => Promise<unknown> };

export async function handleAccountForm(request: Request, action: AccountAction, deps: Deps): Promise<Response> {
  if (!isAllowedOrigin(request, deps.origin)) return new Response("cross-origin request denied", { status: 403 });
  const read = await readBoundedText(request, 4096, "form");
  const form = new URLSearchParams(read.ok ? read.text : "");
  const next = safeNext(form.get("next"));
  const fail = (error: FormError) => go(`/${action}?error=${error}&next=${encodeURIComponent(next)}`);
  if (!deps.fetchUpstream) return fail("waking");

  const body = JSON.stringify({
    email: (form.get("email") ?? "").trim(),
    password: form.get("password") ?? "",
    // Set by the host platform; used by the API only to limit attempts.
    client: (request.headers.get("x-real-ip") ?? "unknown").slice(0, 64),
  });
  for (let attempt = 1; ; attempt += 1) {
    let response: Response | null = null;
    try {
      response = await deps.fetchUpstream(action === "signup" ? "/accounts" : "/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
      });
    } catch {
      // The host refused the connection: same as waking.
    }
    if (response?.ok) {
      const session = (await response.json()) as { token: string; expires_in: number };
      return go(next, sessionCookie(request, session.token, session.expires_in));
    }
    if (response && !isWaking(response)) return fail(ERROR_FOR[response.status] ?? "waking");
    if (attempt >= WAKE_TRIES) return fail("waking");
    await (deps.pause ?? (() => new Promise((done) => setTimeout(done, 3000))))();
  }
}

export async function handleSignOut(request: Request, deps: Deps): Promise<Response> {
  if (!isAllowedOrigin(request, deps.origin)) return new Response("cross-origin request denied", { status: 403 });
  const token = sessionToken(request.headers.get("cookie"));
  // The cookie goes in any case; the API forgets the session when it can be reached.
  if (token && deps.fetchUpstream) {
    await deps.fetchUpstream("/sessions", { method: "DELETE", headers: { "X-Session": token } }).catch(() => null);
  }
  return go("/", sessionCookie(request, "", 0));
}
