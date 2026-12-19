// Run with: pnpm --filter @causivern/web test (Node built-in test runner, no extra dependency).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { ApprovalPackage } from "./contracts.generated.ts";
import {
  allClaims,
  callTotals,
  causalEndpoints,
  citationAnchor,
  evidenceCoverage,
  evidencePositions,
  firstParam,
} from "./view.ts";

const here = dirname(fileURLToPath(import.meta.url));
const fixtures = JSON.parse(
  readFileSync(join(here, "workspace-fixtures.json"), "utf8"),
) as { packages: ApprovalPackage[] };
const [ready, falseAlarm, partial] = fixtures.packages as [
  ApprovalPackage,
  ApprovalPackage,
  ApprovalPackage,
];

test("firstParam takes the first repeated value and tolerates absence", () => {
  assert.equal(firstParam(["a", "b"]), "a");
  assert.equal(firstParam("x"), "x");
  assert.equal(firstParam(undefined), undefined);
});

test("coverage counts causal claims, not only classification and root cause", () => {
  const claims = allClaims(ready);
  assert.equal(claims.length, 3, "classification, symptom and root cause");
  assert.deepEqual(evidenceCoverage(ready), { cited: 3, total: 3 });
  assert.deepEqual(evidenceCoverage(falseAlarm), { cited: 1, total: 1 });
});

test("a claim with no evidence is counted as uncited", () => {
  const pkg = structuredClone(ready);
  // The contract requires at least one citation; this test deliberately builds an invalid
  // package to check how the view counts a claim that has none.
  (pkg.diagnosis!.symptom as unknown as { evidence_ids: string[] }).evidence_ids = [];
  assert.deepEqual(evidenceCoverage(pkg), { cited: 2, total: 3 });
});

test("call totals fall back to the run counters when no usage exists", () => {
  assert.deepEqual(callTotals(ready), { modelCalls: 0, toolCalls: ready.run.tool_calls });
  const pkg = { ...ready, usage: [] };
  assert.deepEqual(callTotals(pkg), {
    modelCalls: ready.run.model_calls,
    toolCalls: ready.run.tool_calls,
  });
});

test("causal endpoints are labelled by role, including the root cause", () => {
  const endpoints = causalEndpoints(ready);
  const root = ready.diagnosis!.root_cause!;
  const symptom = ready.diagnosis!.symptom;
  assert.equal(endpoints.get(root.id)?.label, "Root cause");
  assert.equal(endpoints.get(symptom.id)?.label, "Symptom");
  for (const link of ready.diagnosis?.causal_chain ?? []) {
    assert.ok(endpoints.has(link.cause_claim_id), "cause resolves");
    assert.ok(endpoints.has(link.effect_claim_id), "effect resolves");
  }
});

test("citations link only to evidence that exists in the package", () => {
  const positions = evidencePositions(ready.evidence ?? []);
  const known = (ready.evidence ?? [])[0]!.id;
  assert.deepEqual(citationAnchor(known, positions), {
    href: `#ev-${known}`,
    position: 1,
  });
  assert.equal(citationAnchor("00000000-0000-4000-8000-00000000dead", positions), null);
});

test("every fixture package has the states the workspace presents", () => {
  assert.equal(ready.completion, "complete");
  assert.equal(falseAlarm.completion, "false_alarm");
  assert.equal(partial.completion, "partial");
  assert.ok((partial.missing_evidence ?? []).length > 0);
});
