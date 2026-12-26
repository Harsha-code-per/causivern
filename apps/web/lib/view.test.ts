// Run with: pnpm --filter @causivern/web test (Node built-in test runner, no extra dependency).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { ApprovalPackage } from "./contracts.generated.ts";
import {
  EMPTY_REVIEW_FORM,
  REVIEW_DECISION_COPY,
  allClaims,
  callTotals,
  causalEndpoints,
  citationAnchor,
  citationCounts,
  confidenceBand,
  evidenceCoverage,
  evidencePositions,
  failureClassLabel,
  firstParam,
  decisionRecord,
  guardFacts,
  noChangeReason,
  PATCH_CHECK_COPY,
  reviewEligibility,
  reviewFormReducer,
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

test("confidenceBand classifies scores consistently", () => {
  assert.equal(confidenceBand(0.9), "high");
  assert.equal(confidenceBand(0.8), "high");
  assert.equal(confidenceBand(0.65), "moderate");
  assert.equal(confidenceBand(0.5), "moderate");
  assert.equal(confidenceBand(0.49), "low");
});

test("reviewEligibility enforces fixture read-only, terminal state and partial gates", () => {
  const fixture = reviewEligibility("fixture", "awaiting_review", "complete");
  assert.equal(fixture.canApprove, false);
  assert.equal(fixture.canReject, false);
  assert.equal(fixture.canRequestMore, false);
  assert.ok(fixture.reason?.includes("read-only"));

  const complete = reviewEligibility("live", "awaiting_review", "complete");
  assert.equal(complete.canApprove, true);
  assert.equal(complete.canReject, true);
  assert.equal(complete.canRequestMore, true);
  assert.equal(complete.reason, null);

  const partialLive = reviewEligibility("live", "awaiting_review", "partial");
  assert.equal(partialLive.canApprove, false);
  assert.equal(partialLive.canReject, true);
  assert.equal(partialLive.canRequestMore, true);

  const falseAlarmLive = reviewEligibility("live", "awaiting_review", "false_alarm");
  assert.equal(falseAlarmLive.canApprove, true);

  const approved = reviewEligibility("live", "approved", "complete");
  assert.equal(approved.canApprove, false);
  assert.equal(approved.canReject, false);
  assert.equal(approved.canRequestMore, false);

  const maxRev = reviewEligibility("live", "awaiting_review", "complete", 3);
  assert.equal(maxRev.canApprove, true);
  assert.equal(maxRev.canReject, true);
  assert.equal(maxRev.canRequestMore, false);
  assert.ok(maxRev.reason?.includes("Maximum revision limit"));
});

test("failureClassLabel formats snake_case cleanly", () => {
  assert.equal(failureClassLabel("schema_contract"), "Schema Contract");
  assert.equal(failureClassLabel("sql_transformation"), "SQL Transformation");
});

test("review decision copy never claims a change was applied", () => {
  assert.equal(REVIEW_DECISION_COPY.approve.consequence, "Records your human approval as a terminal decision. Causivern does not execute any change on investigated systems.");
  assert.equal(REVIEW_DECISION_COPY.reject.consequence, "Records your rejection as a terminal decision and closes this run without modifying any source system.");
  assert.equal(REVIEW_DECISION_COPY.request_investigation.consequence, "Records your feedback and opens a bounded new investigation revision while preserving this snapshot.");
});

test("review form requires feedback before requesting another revision", () => {
  const blank = reviewFormReducer(EMPTY_REVIEW_FORM, {
    type: "begin",
    decision: "request_investigation",
    attemptKey: "key-1",
  });
  assert.equal(blank.pendingDecision, null);
  assert.match(blank.error ?? "", /Add feedback/);

  const withFeedback = reviewFormReducer(
    { ...EMPTY_REVIEW_FORM, feedback: "Check the batch-size metric" },
    { type: "begin", decision: "request_investigation", attemptKey: "key-1" },
  );
  assert.equal(withFeedback.pendingDecision, "request_investigation");
  assert.equal(withFeedback.attemptKey, "key-1");
  assert.equal(withFeedback.error, null);
});

test("a rejection needs a reason and an approval does not", () => {
  const begin = (decision: "approve" | "reject", feedback: string) =>
    reviewFormReducer({ ...EMPTY_REVIEW_FORM, feedback }, { type: "begin", decision, attemptKey: "k" });
  assert.equal(begin("reject", "  ").pendingDecision, null);
  assert.match(begin("reject", "  ").error ?? "", /reason/);
  assert.equal(begin("reject", "Wrong table").pendingDecision, "reject");
  assert.equal(begin("approve", "").pendingDecision, "approve");
});

test("a guard's rule is told in plain words and leaves out what it does not use", () => {
  assert.deepEqual(
    guardFacts({ kind: "limit", place: "deploy/extract.yaml", field: "memory", minimum: "2Gi" }),
    [["Watches", "deploy/extract.yaml"], ["Setting or field", "memory"], ["Must be at least", "2Gi"]],
  );
  assert.deepEqual(guardFacts({ kind: "forbid", place: "q.sql", fragments: ["select *"] })[1], ["Must not contain", "select *"]);
});

test("the guard decision is shown next to the decision on the fix", () => {
  const review = (guard_accepted: boolean | null) => ({
    run_id: ready.run.id,
    actor_id: "reviewer-1",
    decided_at: "2026-12-26T09:30:15Z",
    request: { revision: 1, idempotency_key: ready.run.id, decision: "approve" as const, guard_accepted },
  });
  const said = (value: boolean | null) => decisionRecord({ ...ready, reviews: [review(value)] })[0]?.guard;
  assert.deepEqual([said(true), said(false), said(null)], ["Guard accepted", "Guard not accepted", null]);
});

test("the decision record lists every decision, newest first, and copes with old recordings", () => {
  const review = (revision: number, decision: "approve" | "request_investigation", feedback: string | null) => ({
    run_id: ready.run.id,
    actor_id: "reviewer-1",
    decided_at: `2026-12-2${revision}T09:30:15Z`,
    request: { revision, idempotency_key: ready.run.id, decision, feedback },
  });
  const entries = decisionRecord({
    ...ready,
    reviews: [review(1, "request_investigation", "Check the extract"), review(2, "approve", null)],
  });
  assert.deepEqual(entries.map((e) => [e.what, e.revision, e.when, e.who, e.note]), [
    ["Approved", 2, "2026-12-22 09:30 UTC", "reviewer-1", null],
    ["Asked for more investigation", 1, "2026-12-21 09:30 UTC", "reviewer-1", "Check the extract"],
  ]);
  // The contract allows fractions of a second, which do not sort as plain text.
  const at = (decided_at: string, feedback: string) => ({ ...review(1, "approve", feedback), decided_at });
  const close = [at("2026-12-22T09:30:15Z", "first"), at("2026-12-22T09:30:15.500000Z", "second")];
  assert.deepEqual(decisionRecord({ ...ready, reviews: close }).map((e) => e.note), ["second", "first"]);
  assert.deepEqual(decisionRecord({ ...ready, reviews: undefined }), []);
});

test("patch check and empty change texts stay factual", () => {
  const labels = Object.values(PATCH_CHECK_COPY).map((c) => c.label);
  assert.deepEqual(labels, ["Matches the retrieved file", "Does not match", "Not checked"]);
  assert.ok(Object.values(PATCH_CHECK_COPY).every((c) => c.icon));
  assert.match(noChangeReason({ ...ready, completion: "false_alarm" }), /false alarm/);
  assert.match(noChangeReason({ ...ready, completion: "partial" }), /confirmed root cause/);
});

test("review form cancel and feedback edits clear pending confirmation", () => {
  const pending = reviewFormReducer(EMPTY_REVIEW_FORM, {
    type: "begin",
    decision: "approve",
    attemptKey: "key-1",
  });
  const cancelled = reviewFormReducer(pending, { type: "cancel" });
  assert.equal(cancelled.pendingDecision, null);
  assert.equal(cancelled.attemptKey, null);

  const edited = reviewFormReducer(
    { ...pending, error: "stale" },
    { type: "feedback", value: "updated rationale" },
  );
  assert.equal(edited.pendingDecision, null);
  assert.equal(edited.attemptKey, null);
  assert.equal(edited.error, null);
  assert.equal(edited.feedback, "updated rationale");
});

test("review form keeps the idempotency key for retry and blocks repeats after recording", () => {
  const pending = reviewFormReducer({ ...EMPTY_REVIEW_FORM, feedback: "Wrong table" }, {
    type: "begin",
    decision: "reject",
    attemptKey: "key-1",
  });
  const submitting = reviewFormReducer(pending, { type: "submitting" });
  assert.equal(submitting.submitting, true);
  assert.equal(reviewFormReducer(submitting, { type: "cancel" }), submitting);

  const failed = reviewFormReducer(submitting, {
    type: "failed",
    message: "Network error",
  });
  assert.equal(failed.submitting, false);
  assert.equal(failed.pendingDecision, "reject");
  assert.equal(failed.attemptKey, "key-1");

  const recorded = reviewFormReducer(failed, { type: "recorded", decision: "reject" });
  assert.equal(recorded.recorded, true);
  assert.equal(recorded.pendingDecision, null);
  assert.equal(recorded.attemptKey, null);
  assert.equal(recorded.feedback, "");
  assert.match(recorded.statusMessage ?? "", /No source systems were modified/);
  assert.doesNotMatch(recorded.statusMessage ?? "", /\bapplied\b/i);

  const duplicate = reviewFormReducer(recorded, {
    type: "begin",
    decision: "approve",
    attemptKey: "key-2",
  });
  assert.equal(duplicate, recorded);

  const nextRevision = reviewFormReducer(recorded, { type: "run_changed", sameRun: true });
  assert.equal(nextRevision.recorded, false);
  assert.equal(nextRevision.pendingDecision, null);
  assert.equal(nextRevision.feedback, "");
  assert.equal(nextRevision.statusMessage, recorded.statusMessage);

  const unrelated = reviewFormReducer(
    { ...EMPTY_REVIEW_FORM, statusMessage: "stale" },
    { type: "run_changed", sameRun: false },
  );
  assert.equal(unrelated.statusMessage, null);
  assert.equal(reviewFormReducer(recorded, { type: "run_changed", sameRun: false }).statusMessage, null);
});

test("citation counts include hypotheses, timeline and recommendations, not only claims", () => {
  const counts = citationCounts(ready);
  const total = [...counts.values()].reduce((sum, n) => sum + n, 0);
  const claimCitations = allClaims(ready).reduce((sum, claim) => sum + claim.evidence_ids.length, 0);
  assert.ok(total > claimCitations, "non-claim citations must be counted");
  const cited = new Set(counts.keys());
  for (const id of cited) assert.ok(ready.evidence?.some((item) => item.id === id), `unknown evidence ${id}`);
  const empty = { ...ready, classification: null, diagnosis: null, hypotheses: [], timeline: [], dependencies: [], blast_radius: null, recommendations: [] } as ApprovalPackage;
  assert.equal(citationCounts(empty).size, 0);
});
