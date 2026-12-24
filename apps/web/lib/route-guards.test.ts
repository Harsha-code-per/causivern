// Every server proxy route must check reviewer auth itself (#93). Relying only on
// proxy.ts means loosening it (for example for a public demo) silently exposes
// credential writes and live data.
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const API_DIR = fileURLToPath(new URL("../app/api", import.meta.url));

function routeFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return routeFiles(path);
    return entry.name === "route.ts" ? [path] : [];
  });
}

// The one public route: it wakes the sleeping API host for visitors.
const WAKE = join(API_DIR, "wake", "route.ts");

const body = (file: string) =>
  readFileSync(file, "utf8")
    .split("\n")
    .filter((line) => !/^\s*(import|\/\/|\/\*\*)/.test(line))
    .join("\n");

test("the public wake-up route takes no input and never uses the API credentials", () => {
  const code = body(WAKE);
  assert.match(code, /GET\(\)/);
  assert.doesNotMatch(code, /token|authorization|apiFetch|request\b|POST|PUT|DELETE/i);
  assert.deepEqual([...code.matchAll(/\$\{baseUrl\}([^`]*)/g)].map((match) => match[1]), ["/health"]);
});

// Creating and ending a session is all these do; the handlers are tested in account-forms.test.ts.
const ACCOUNT = ["account", "session", "signout"].map((name) => join(API_DIR, name, "route.ts"));

test("account routes only run the form handlers", () => {
  for (const file of ACCOUNT) assert.match(body(file), /handleAccountForm\(|handleSignOut\(/, file);
});

test("server settings need the operator, and every other route acts as its caller", () => {
  const files = routeFiles(API_DIR).filter((path) => path !== WAKE && !ACCOUNT.includes(path));
  assert.ok(files.length >= 9, "expected the API proxy routes to be found");
  for (const file of files) {
    const code = body(file);
    if (file.includes("/settings/")) {
      assert.match(code, /requireOperator\(/, `${file} does not check for the operator`);
      continue;
    }
    // The operator's token must never answer for a signed-in account.
    assert.match(code, /callerFor\(request\.headers\)/, `${file} does not ask who is calling`);
    assert.match(code, /authStatus: \(\) => caller\.status|caller\.status !== 200/, `${file} does not check access`);
    assert.doesNotMatch(code, /getApiConfig/, `${file} uses the operator's API token`);
  }
});
