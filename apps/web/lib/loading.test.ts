// Run with: pnpm --filter @causivern/web test (Node built-in test runner, no extra dependency).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const loading = readFileSync(join(here, "..", "app", "loading.tsx"), "utf8");
const styles = readFileSync(join(here, "..", "app", "globals.css"), "utf8");

test("route loading state announces status with landmarks and no completion claim", () => {
  assert.match(loading, /role="status"/);
  assert.match(loading, /aria-live="polite"/);
  assert.match(loading, /aria-busy="true"/);
  assert.match(loading, /<h1>Loading workspace<\/h1>/);
  assert.match(loading, /href="#main" className="skip-link"/);
  assert.match(loading, /<nav aria-label="Workspace navigation"/);
  assert.match(loading, /<main id="main"/);
  assert.match(loading, />Loading<\/p>/);
  assert.doesNotMatch(loading, /\b(applied|approved|rejected)\b/i);
});

test("loading skeleton is hidden from assistive tech and honours reduced motion", () => {
  assert.match(loading, /className="loading-skeleton" aria-hidden="true"/);
  assert.match(styles, /\.loading-bar\s*\{[^}]*animation:\s*loading-pulse/);
  assert.match(styles, /@media \(prefers-reduced-motion: reduce\)\s*\{[^}]*animation:\s*none !important/);
});
