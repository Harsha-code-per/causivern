// Run with: pnpm --filter @causivern/web test
import test from "node:test";
import assert from "node:assert/strict";
import { accessStatus, isOperatorPath, isPublicPath, sessionToken } from "./web-auth.ts";
import { callerFor } from "./api.ts";

test("only the public pages, account forms, wake-up call, samples and images are public", () => {
  for (const path of ["/", "/demo", "/proof", "/icon.svg", "/api/wake", "/images/interchange-night.webp", "/signup", "/signin", "/api/account", "/api/session", "/api/signout", "/samples/rate-limit.json"]) {
    assert.equal(isPublicPath(path), true, path);
  }
  for (const path of [
    "/workspace",
    "/settings",
    "/api/incidents",
    "/api/wake/x",
    "/api/health",
    "/api/runs/x/package.json",
    "/demo/../workspace",
    "/demox",
    "/proof/",
    "/images/../api/incidents",
    "/images/a/b.webp",
    "/images/x.svg",
    "/icon.svg/x",
    "/samples/../api/incidents",
    "/api/session/x",
    "/signup/x",
  ]) {
    assert.equal(isPublicPath(path), false, path);
  }
});

const SESSION = `cs_${"a".repeat(43)}`;

test("a signed-in account uses its own session, never the operator's API token", () => {
  const saved = { ...process.env };
  Object.assign(process.env, {
    CAUSIVERN_API_URL: "http://127.0.0.1:8000",
    CAUSIVERN_API_TOKEN: "operator-token-not-real",
    CAUSIVERN_WEB_ACCESS_TOKEN: "operator-password-not-real",
  });
  const basic = `Basic ${btoa("reviewer:operator-password-not-real")}`;
  try {
    const cookie = `theme=dark; causivern_session=${SESSION}`;
    assert.equal(callerFor(new Headers({ cookie })).config?.token, SESSION);
    assert.equal(callerFor(new Headers({ cookie, authorization: basic })).config?.token, SESSION);
    assert.equal(callerFor(new Headers({ authorization: basic })).config?.token, "operator-token-not-real");
    for (const headers of [{}, { cookie: "causivern_session=operator-token-not-real" }, { authorization: "Basic eDp5" }] as Record<string, string>[]) {
      assert.deepEqual(callerFor(new Headers(headers)), { hasConfig: true, status: 401, config: null });
    }
  } finally {
    process.env = saved;
  }
});

test("only a well-formed session cookie counts", () => {
  assert.equal(sessionToken(`causivern_session=${SESSION}`), SESSION);
  for (const cookie of [null, "", `xcausivern_session=${SESSION}`, `causivern_session=${SESSION}x`, "causivern_session=cs_short"]) {
    assert.equal(sessionToken(cookie), null, String(cookie));
  }
  assert.equal(accessStatus(new Headers()), 401);
});

test("server settings are operator pages", () => {
  for (const path of ["/settings", "/settings/", "/api/settings/providers/groq/credential"]) assert.equal(isOperatorPath(path), true, path);
  for (const path of ["/workspace", "/settingsx", "/api/incidents"]) assert.equal(isOperatorPath(path), false, path);
});
