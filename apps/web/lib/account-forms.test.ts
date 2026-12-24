import test from "node:test";
import assert from "node:assert/strict";
import { handleAccountForm, handleSignOut, safeNext, type AccountAction } from "./account-forms.ts";

const ORIGIN = "https://causivern.example";
const TOKEN = `cs_${"b".repeat(43)}`;
const PASSWORD = "correct horse battery";

function post(fields: Record<string, string>, headers: Record<string, string> = {}) {
  return new Request(`${ORIGIN}/api/account`, { method: "POST", headers: { origin: ORIGIN, ...headers }, body: new URLSearchParams(fields) });
}

function run(answers: (Response | Error)[], fields: Record<string, string> = {}, action: AccountAction = "signup", headers = {}) {
  const seen: { path: string; body: unknown }[] = [];
  const response = handleAccountForm(post({ email: " Ann@example.test ", password: PASSWORD, ...fields }, headers), action, {
    origin: ORIGIN,
    pause: async () => {},
    fetchUpstream: async (path, init) => {
      seen.push({ path, body: JSON.parse(String(init.body)) });
      const answer = answers[Math.min(seen.length, answers.length) - 1];
      if (answer instanceof Error) throw answer;
      return answer.clone();
    },
  });
  return { response, seen };
}
const created = () => Response.json({ token: TOKEN, expires_in: 600 }, { status: 201 });

test("signing up puts the session in a protected cookie and opens the workspace", async () => {
  const { response, seen } = run([created()], {}, "signup", { "x-real-ip": "192.0.2.7" });
  const answer = await response;
  assert.deepEqual(seen, [{ path: "/accounts", body: { email: "Ann@example.test", password: PASSWORD, client: "192.0.2.7" } }]);
  assert.equal(answer.status, 303);
  assert.equal(answer.headers.get("location"), "/workspace");
  assert.equal(answer.headers.get("set-cookie"), `causivern_session=${TOKEN}; Path=/; HttpOnly; SameSite=Lax; Max-Age=600; Secure`);
});

test("a sleeping host is waited for, then reported", async () => {
  const waking = new Response("", { status: 502 });
  const late = run([waking, new Error("refused"), created()], {}, "signin");
  assert.equal((await late.response).headers.get("location"), "/workspace");
  assert.equal(late.seen.length, 3);
  // The host's gateway refuses cloud servers with a web page; the API's own refusals are JSON.
  const gateway = new Response("<title>Just a moment...</title>", { status: 429, headers: { "Content-Type": "text/html" } });
  assert.equal((await run([gateway, created()]).response).headers.get("location"), "/workspace");
  const never = run([waking]);
  assert.match((await never.response).headers.get("location")!, /^\/signup\?error=waking/);
  assert.equal(never.seen.length, 25);
});

test("refusals go back to the form with a reason, once, and never carry the password", async () => {
  for (const [status, error] of [[401, "wrong"], [409, "exists"], [422, "invalid"], [429, "busy"]] as const) {
    const { response, seen } = run([Response.json({}, { status })]);
    const answer = await response;
    assert.equal(answer.headers.get("location"), `/signup?error=${error}&next=%2Fworkspace`);
    assert.equal(answer.headers.get("set-cookie"), null);
    assert.equal(seen.length, 1);
  }
});

test("another site can neither post the form nor choose where it leads", async () => {
  const { response, seen } = run([created()], {}, "signup", { origin: "https://evil.example" });
  assert.equal((await response).status, 403);
  assert.equal(seen.length, 0);
  assert.equal(safeNext("/workspace?incident=a-b&tab=evidence"), "/workspace?incident=a-b&tab=evidence");
  for (const next of ["https://evil.example", "//evil.example", "/workspace/../x", "/workspacex", "/\\evil", null]) assert.equal(safeNext(next), "/workspace");
});

test("signing out ends the session at the API and clears the cookie", async () => {
  const seen: unknown[] = [];
  const request = post({}, { cookie: `causivern_session=${TOKEN}` });
  const answer = await handleSignOut(request, {
    origin: ORIGIN,
    fetchUpstream: async (path, init) => {
      seen.push([path, init.method, init.headers]);
      throw new Error("unreachable");
    },
  });
  assert.deepEqual(seen, [["/sessions", "DELETE", { "X-Session": TOKEN }]]);
  assert.equal(answer.headers.get("location"), "/");
  assert.match(answer.headers.get("set-cookie")!, /^causivern_session=; .*Max-Age=0/);
});
