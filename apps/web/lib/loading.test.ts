// Run with: pnpm --filter @causivern/web test (Node built-in test runner, no extra dependency).
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

const here = dirname(fileURLToPath(import.meta.url));
const styles = readFileSync(join(here, "..", "app", "globals.css"), "utf8");
const compiled = new Map<string, { exports: Record<string, unknown> }>();

function resolveLocal(specifier: string, fromFile: string): string {
  const base = resolve(dirname(fromFile), specifier);
  for (const candidate of [
    base,
    `${base}.tsx`,
    `${base}.ts`,
    join(base, "index.tsx"),
    join(base, "index.ts"),
  ]) {
    if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  }
  throw new Error(`Cannot resolve ${specifier} from ${fromFile}`);
}

function loadTsx(filePath: string): Record<string, unknown> {
  const cached = compiled.get(filePath);
  if (cached) return cached.exports;
  const output = ts.transpileModule(readFileSync(filePath, "utf8"), {
    fileName: filePath,
    compilerOptions: {
      jsx: ts.JsxEmit.ReactJSX,
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  }).outputText;
  const moduleRecord = { exports: {} as Record<string, unknown> };
  compiled.set(filePath, moduleRecord);
  const baseRequire = createRequire(filePath);
  const localRequire = (specifier: string) => {
    if (specifier.startsWith(".")) {
      return loadTsx(resolveLocal(specifier, filePath));
    }
    return baseRequire(specifier);
  };
  const evaluate = new Function("require", "module", "exports", output) as (
    require: (specifier: string) => unknown,
    module: { exports: Record<string, unknown> },
    exports: Record<string, unknown>,
  ) => void;
  try {
    evaluate(localRequire, moduleRecord, moduleRecord.exports);
  } catch (error) {
    compiled.delete(filePath);
    throw error;
  }
  return moduleRecord.exports;
}

function renderLoading(relativePath: string): string {
  const component = loadTsx(join(here, "..", relativePath)).default as React.ComponentType;
  return renderToStaticMarkup(React.createElement(component));
}

test("reviews loading state announces itself with the active route and no completion claim", () => {
  const html = renderLoading("app/workspace/loading.tsx");
  assert.match(html, /role="status"/);
  assert.match(html, /aria-live="polite"/);
  assert.match(html, /<h1 class="page-title">Loading incident workspace<\/h1>/);
  assert.match(html, /Retrieving the latest review packages and evidence\./);
  assert.match(html, /href="#main" class="skip-link"/);
  assert.match(html, /<nav aria-label="Workspace navigation"/);
  assert.match(html, /<main id="main"/);
  assert.match(html, /href="\/workspace" class="nav-link" aria-current="page">.*?incidents<\/span>/);
  assert.doesNotMatch(html, /href="\/settings"/, "visitors are never sent to the operator password");
  assert.doesNotMatch(html, /provider settings|quota configuration/i);
  assert.doesNotMatch(html, /\b(applied|approved|rejected)\b/i);
});

test("providers loading state names only provider settings and marks its route", () => {
  const html = renderLoading("app/settings/loading.tsx");
  assert.match(html, /<h1 class="page-title">Loading provider settings<\/h1>/);
  assert.match(html, /Retrieving provider status and quota configuration\./);
  assert.match(html, /href="\/settings" class="nav-link" aria-current="page">.*?Providers<\/span>/);
  assert.match(html, /href="\/workspace" class="nav-link">.*?incidents<\/span>/);
  assert.doesNotMatch(html, /incident workspace|review packages/i);
});

test("loading skeleton is hidden from assistive tech and honours reduced motion", () => {
  const html = renderLoading("app/workspace/loading.tsx");
  assert.match(html, /class="loading-skeleton" aria-hidden="true"/);
  assert.match(styles, /\.loading-bar\s*\{[^}]*animation:\s*loading-pulse/);
  const reducedMotion = styles.match(
    /@media \(prefers-reduced-motion: reduce\)\s*\{([\s\S]*?)\n\}/,
  );
  assert.ok(reducedMotion?.[1], "reduced-motion media block must exist");
  assert.match(
    reducedMotion[1],
    /(?:^|\n)\s*(?:\*|\.loading-bar)\s*\{[^}]*animation:\s*none !important/,
  );
});
