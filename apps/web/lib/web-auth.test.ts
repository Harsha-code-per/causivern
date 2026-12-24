// Run with: pnpm --filter @causivern/web test
import test from "node:test";
import assert from "node:assert/strict";
import { isPublicPath } from "./web-auth.ts";

test("only the landing, sample demo, proof pages, wake-up call and site images are public", () => {
  for (const path of ["/", "/demo", "/proof", "/icon.svg", "/api/wake", "/images/interchange-night.webp"]) {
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
  ]) {
    assert.equal(isPublicPath(path), false, path);
  }
});
