// Unit tests for run trace and JSON package export proxy handlers (#86).
import test from "node:test";
import assert from "node:assert/strict";
import {
  exportFilename,
  handleRunJsonExport,
  validateRevisionParam,
} from "./run-exports.ts";

const RUN_ID = "11111111-2222-3333-4444-555555555555";

test("validateRevisionParam accepts positive integers and rejects bad values", () => {
  assert.deepEqual(validateRevisionParam(null), { ok: true, query: "", revision: null });
  assert.deepEqual(validateRevisionParam("2"), { ok: true, query: "?revision=2", revision: "2" });
  assert.equal(validateRevisionParam("1000000").ok, true);
  assert.equal(validateRevisionParam("0").ok, false);
  assert.equal(validateRevisionParam("-1").ok, false);
  assert.equal(validateRevisionParam("1&x=2").ok, false);
  assert.equal(validateRevisionParam("abc").ok, false);
});

test("exportFilename emits safe deterministic names with revision", () => {
  assert.equal(
    exportFilename("trace", RUN_ID, "3"),
    `causivern-run-${RUN_ID}-rev-3.trace.json`,
  );
  assert.equal(
    exportFilename("package", RUN_ID, null),
    `causivern-run-${RUN_ID}.package.json`,
  );
  assert.equal(exportFilename("trace", "../../evil", "1"), "causivern-run-invalid-rev-1.trace.json");
});

test("handleRunJsonExport rejects invalid run ID, unconfigured API, and unauth requests", async () => {
  const deps = {
    hasConfig: true,
    authStatus: () => 200 as const,
    fetchUpstream: async () => new Response("{}"),
  };
  const badId = await handleRunJsonExport(
    new Request("http://127.0.0.1/api/runs/not-a-uuid/trace"),
    "not-a-uuid",
    "trace",
    deps,
  );
  assert.equal(badId.status, 400);
  assert.equal(badId.headers.get("cache-control"), "no-store");

  const noCfg = await handleRunJsonExport(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/trace`),
    RUN_ID,
    "trace",
    { ...deps, hasConfig: false },
  );
  assert.equal(noCfg.status, 503);
  assert.equal(noCfg.headers.get("cache-control"), "no-store");

  const unauth = await handleRunJsonExport(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/package.json`),
    RUN_ID,
    "package",
    { ...deps, authStatus: () => 401 },
  );
  assert.equal(unauth.status, 401);
  assert.equal(unauth.headers.get("cache-control"), "no-store");
});

test("handleRunJsonExport passes revision through and sets download/security headers", async () => {
  const seen: string[] = [];
  const res = await handleRunJsonExport(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/trace?revision=2`),
    RUN_ID,
    "trace",
    {
      hasConfig: true,
      authStatus: () => 200,
      fetchUpstream: async (path) => {
        seen.push(path);
        return new Response(JSON.stringify({ schema_version: "1.0", events: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      },
    },
  );
  assert.deepEqual(seen, [`/runs/${RUN_ID}/trace?revision=2`]);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.equal(res.headers.get("x-content-type-options"), "nosniff");
  assert.equal(
    res.headers.get("content-disposition"),
    `attachment; filename="causivern-run-${RUN_ID}-rev-2.trace.json"`,
  );
  assert.deepEqual(await res.json(), { schema_version: "1.0", events: [] });
});

test("handleRunJsonExport fails closed on invalid revision, upstream error, and bad JSON", async () => {
  const badRev = await handleRunJsonExport(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/trace?revision=0`),
    RUN_ID,
    "trace",
    {
      hasConfig: true,
      authStatus: () => 200,
      fetchUpstream: async () => new Response("{}"),
    },
  );
  assert.equal(badRev.status, 400);

  const notFound = await handleRunJsonExport(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/package.json?revision=9`),
    RUN_ID,
    "package",
    {
      hasConfig: true,
      authStatus: () => 200,
      fetchUpstream: async () => new Response('{"detail":"nope"}', { status: 404 }),
    },
  );
  assert.equal(notFound.status, 404);
  assert.equal(notFound.headers.get("cache-control"), "no-store");

  const badJson = await handleRunJsonExport(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/trace`),
    RUN_ID,
    "trace",
    {
      hasConfig: true,
      authStatus: () => 200,
      fetchUpstream: async () => new Response("not-json", { status: 200 }),
    },
  );
  assert.equal(badJson.status, 502);
  assert.equal(badJson.headers.get("cache-control"), "no-store");
});

test("upstream authentication failure is distinct from reviewer authentication", async () => {
  const response = await handleRunJsonExport(
    new Request(`http://127.0.0.1/api/runs/${RUN_ID}/trace`), RUN_ID, "trace",
    { hasConfig: true, authStatus: () => 200, fetchUpstream: async () => new Response("", { status: 401 }) },
  );
  assert.equal(response.status, 502);
  assert.equal(response.headers.get("cache-control"), "no-store");
});
