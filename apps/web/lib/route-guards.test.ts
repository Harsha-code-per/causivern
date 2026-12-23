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

test("every API proxy route checks reviewer auth itself", () => {
  const files = routeFiles(API_DIR);
  assert.ok(files.length >= 9, "expected the API proxy routes to be found");
  for (const file of files) {
    const code = readFileSync(file, "utf8")
      .split("\n")
      .filter((line) => !line.trimStart().startsWith("import"))
      .join("\n");
    assert.match(
      code,
      /requireReviewer\(|webAuthStatus\(|authStatus:\s*webAuthStatus/,
      `${file} does not check reviewer auth`,
    );
  }
});
