// Pure view logic for the investigation workspace. No React, so it can be tested directly.
import type {
  ApprovalPackage,
  Claim,
  Completion,
  Decision,
  Evidence,
  GuardCheck,
  GuardRule,
  PatchCheck,
  RunState,
} from "./contracts.generated";

/** Next.js passes repeated query keys as arrays. Use the first value only. */
export function firstParam(value: string | string[] | undefined): string | undefined {
  if (Array.isArray(value)) return value[0];
  return value;
}

/** Every claim the package makes: the classification plus each diagnosis claim. */
export function allClaims(pkg: ApprovalPackage): { id: string; evidence_ids: string[] }[] {
  const claims: { id: string; evidence_ids: string[] }[] = [];
  if (pkg.classification) {
    claims.push({ id: "classification", evidence_ids: pkg.classification.evidence_ids });
  }
  const diagnosis = pkg.diagnosis;
  if (diagnosis) {
    claims.push(diagnosis.symptom);
    if (diagnosis.root_cause) claims.push(diagnosis.root_cause);
    claims.push(...(diagnosis.causal_claims ?? []));
  }
  return claims;
}

/** Claims that cite at least one evidence record, out of all claims. */
export function evidenceCoverage(pkg: ApprovalPackage): { cited: number; total: number } {
  const claims = allClaims(pkg);
  const cited = claims.filter((claim) => claim.evidence_ids.length > 0).length;
  return { cited, total: claims.length };
}

/** Sum usage across every provider record. Fall back to the run counter when none exist. */
export function callTotals(pkg: ApprovalPackage): { modelCalls: number; toolCalls: number } {
  const usage = pkg.usage ?? [];
  if (usage.length === 0) {
    return { modelCalls: pkg.run.model_calls, toolCalls: pkg.run.tool_calls };
  }
  return {
    modelCalls: usage.reduce((sum, record) => sum + record.model_calls, 0),
    toolCalls: pkg.run.tool_calls,
  };
}

export type CausalEndpoint = { label: string; statement: string };

/** Label each causal endpoint by its role, so the root cause and symptom are never "unknown". */
export function causalEndpoints(pkg: ApprovalPackage): Map<string, CausalEndpoint> {
  const endpoints = new Map<string, CausalEndpoint>();
  const diagnosis = pkg.diagnosis;
  if (!diagnosis) return endpoints;
  const add = (claim: Claim, label: string) => {
    if (!endpoints.has(claim.id)) endpoints.set(claim.id, { label, statement: claim.statement });
  };
  add(diagnosis.symptom, "Symptom");
  if (diagnosis.root_cause) add(diagnosis.root_cause, "Root cause");
  for (const claim of diagnosis.causal_claims ?? []) add(claim, "Intermediate cause");
  return endpoints;
}

/** Position in the evidence list, used to link citations to a record that exists. */
export function evidencePositions(evidence: readonly Evidence[]): Map<string, number> {
  return new Map(evidence.map((item, index) => [item.id, index + 1]));
}

/** Normalize a citation to an anchor only when the record is in the package. */
export function citationAnchor(
  id: string,
  positions: Map<string, number>,
): { href: string; position: number } | null {
  const position = positions.get(id);
  return position === undefined ? null : { href: `#ev-${id}`, position };
}

export function confidenceBand(value: number): string {
  if (value >= 0.8) return "high";
  if (value >= 0.5) return "moderate";
  return "low";
}

export const RUN_STATE_LABEL: Record<RunState, string> = {
  queued: "Queued",
  investigating: "Investigating",
  awaiting_review: "Awaiting human review",
  approved: "Approved (terminal)",
  rejected: "Rejected (terminal)",
  superseded: "Superseded",
  failed: "Failed",
};

export type ReviewEligibility = {
  canApprove: boolean;
  canReject: boolean;
  canRequestMore: boolean;
  reason: string | null;
};

export const MAX_REVISIONS = 3;

/** Compute honest review control states matching backend ReviewStore rules. */
export function reviewEligibility(
  mode: "live" | "fixture",
  state: RunState,
  completion: Completion,
  revision = 1,
): ReviewEligibility {
  if (mode === "fixture") {
    return {
      canApprove: false,
      canReject: false,
      canRequestMore: false,
      reason:
        "This is sample data, so review is read-only. Decisions are recorded in the reviewer workspace when it is connected to the live API.",
    };
  }
  if (state !== "awaiting_review") {
    return {
      canApprove: false,
      canReject: false,
      canRequestMore: false,
      reason: `This run is ${RUN_STATE_LABEL[state].toLowerCase()} and cannot accept new decisions.`,
    };
  }
  const canApprove = completion === "complete" || completion === "false_alarm";
  const canRequestMore = revision < MAX_REVISIONS;
  const reasons: string[] = [];
  if (!canApprove) {
    reasons.push(
      "Approval is disabled because evidence is incomplete. Reject or request more investigation instead.",
    );
  }
  if (!canRequestMore) {
    reasons.push(
      `Maximum revision limit (${MAX_REVISIONS}) reached; approve or reject this run.`,
    );
  }
  return {
    canApprove,
    canReject: true,
    canRequestMore,
    reason: reasons.length > 0 ? reasons.join(" ") : null,
  };
}

export const REVIEW_DECISION_COPY: Record<
  Decision,
  { label: string; confirmLabel: string; consequence: string }
> = {
  approve: {
    label: "Approve diagnosis",
    confirmLabel: "Confirm approval",
    consequence:
      "Records your human approval as a terminal decision. Causivern does not execute any change on investigated systems.",
  },
  reject: {
    label: "Reject diagnosis",
    confirmLabel: "Confirm rejection",
    consequence:
      "Records your rejection as a terminal decision and closes this run without modifying any source system.",
  },
  request_investigation: {
    label: "Request more investigation",
    confirmLabel: "Start new revision",
    consequence:
      "Records your feedback and opens a bounded new investigation revision while preserving this snapshot.",
  },
};

export const PATCH_CHECK_COPY: Record<PatchCheck["status"], { icon: string; label: string }> = {
  supported: { icon: "✓", label: "Matches the retrieved file" },
  unsupported: { icon: "✕", label: "Does not match" },
  not_checked: { icon: "?", label: "Not checked" },
};

const DECIDED: Record<Decision, string> = {
  approve: "Approved",
  reject: "Rejected",
  request_investigation: "Asked for more investigation",
};

/** Stored times are UTC, so they are shown as UTC and never shift with the browser. */
export function utcTime(value: string): string {
  return value.replace("T", " ").replace(/:\d\d(\.\d+)?Z$/, " UTC");
}

export type DecisionEntry = {
  what: string;
  who: string;
  when: string;
  at: string;
  revision: number;
  note: string | null;
  guard: string | null;
};

/** Every human decision in the package, newest first. Older recordings have none. */
export function decisionRecord(pkg: ApprovalPackage): DecisionEntry[] {
  return [...(pkg.reviews ?? [])]
    .sort((a, b) => Date.parse(b.decided_at) - Date.parse(a.decided_at))
    .map((review) => ({
      what: DECIDED[review.request.decision],
      who: review.actor_id,
      when: utcTime(review.decided_at),
      at: review.decided_at,
      revision: review.request.revision,
      note: review.request.feedback ?? null,
      guard:
        typeof review.request.guard_accepted === "boolean"
          ? review.request.guard_accepted
            ? "Guard accepted"
            : "Guard not accepted"
          : null,
    }));
}

export const GUARD_VERSION: Record<GuardCheck["version"], string> = {
  before_change: "Version before the change",
  bad_version: "Version that failed",
  proposed_fix: "Proposed fix",
};

export const GUARD_RESULT: Record<GuardCheck["result"], { icon: string; label: string }> = {
  passes: { icon: "✓", label: "Lets it through" },
  blocked: { icon: "■", label: "Stops it" },
  not_shown: { icon: "?", label: "Not shown in the records" },
};

export const GUARD_KIND: Record<GuardRule["kind"], string> = {
  value_fits: "Arriving values can be read",
  limit: "A setting stays in bounds",
  one_of: "A setting has a good value",
  not_expired: "A date has not passed",
  keep: "Needed lines are there",
  forbid: "Harmful lines are absent",
  access: "An account keeps its role",
};

/** The rule in plain words. The Markdown package uses the same wording. */
export function guardFacts(rule: GuardRule): [string, string][] {
  const list = (values: readonly string[] | undefined) => (values ?? []).join(", ");
  const facts: [string, string | null | undefined][] = [
    ["Watches", rule.place],
    ["Setting or field", rule.field],
    ["Must be at least", rule.minimum],
    ["Must be at most", rule.maximum],
    ["Must be one of", list(rule.allowed)],
    ["Must keep", list(rule.kind === "keep" ? rule.fragments : [])],
    ["Must not contain", list(rule.kind === "forbid" ? rule.fragments : [])],
    ["Must read values like", list([...(rule.good_values ?? []), ...(rule.bad_values ?? [])])],
    ["Must keep access for", list(rule.accounts)],
    ["With any of these roles", list(rule.roles)],
    ["Expiry date", rule.kind === "not_expired" ? "Must not have passed" : null],
  ];
  return facts.filter((fact): fact is [string, string] => Boolean(fact[1]));
}

/** Why there is no guard. Packages recorded before guards existed have none either. */
export function noGuardReason(pkg: ApprovalPackage): string {
  if (pkg.completion === "false_alarm") return "A false alarm needs no guard.";
  return pkg.diagnosis?.root_cause
    ? "No guard is proposed. Causivern only shows one that its own code could prove on these records."
    : "No guard is proposed. It needs a confirmed root cause first.";
}

/** Why the change tab is empty. */
export function noChangeReason(pkg: ApprovalPackage): string {
  return pkg.completion === "false_alarm"
    ? "No change is needed. The records show a false alarm."
    : "No change is proposed. Without a confirmed root cause, Causivern does not suggest one.";
}

export type ReviewFormState = {
  feedback: string;
  pendingDecision: Decision | null;
  submitting: boolean;
  error: string | null;
  statusMessage: string | null;
  attemptKey: string | null;
  recorded: boolean;
};

export const EMPTY_REVIEW_FORM: ReviewFormState = {
  feedback: "",
  pendingDecision: null,
  submitting: false,
  error: null,
  statusMessage: null,
  attemptKey: null,
  recorded: false,
};

export type ReviewFormAction =
  | { type: "feedback"; value: string }
  | { type: "begin"; decision: Decision; attemptKey: string }
  | { type: "cancel" }
  | { type: "submitting" }
  | { type: "failed"; message: string }
  | { type: "recorded"; decision: Decision }
  | { type: "run_changed"; sameRun: boolean };

/** Pure state changes for the human review confirmation and submission flow. */
export function reviewFormReducer(
  state: ReviewFormState,
  action: ReviewFormAction,
): ReviewFormState {
  switch (action.type) {
    case "feedback":
      return {
        ...state,
        feedback: action.value,
        pendingDecision: null,
        attemptKey: null,
        error: null,
      };
    case "begin":
      if (state.recorded || state.submitting) return state;
      if (
        action.decision === "request_investigation" &&
        state.feedback.trim().length === 0
      ) {
        return {
          ...state,
          error: "Add feedback describing what evidence or check is needed next.",
        };
      }
      if (action.decision === "reject" && state.feedback.trim().length === 0) {
        return { ...state, error: "Add a short reason for the rejection." };
      }
      return {
        ...state,
        pendingDecision: action.decision,
        attemptKey: action.attemptKey,
        error: null,
        statusMessage: null,
      };
    case "cancel":
      if (state.submitting) return state;
      return { ...state, pendingDecision: null, attemptKey: null };
    case "submitting":
      if (state.recorded || !state.pendingDecision) return state;
      return { ...state, submitting: true, error: null };
    case "failed":
      return { ...state, submitting: false, error: action.message };
    case "recorded":
      if (state.recorded) return state;
      return {
        ...state,
        submitting: false,
        recorded: true,
        pendingDecision: null,
        attemptKey: null,
        feedback: "",
        error: null,
        statusMessage: `Decision recorded: ${REVIEW_DECISION_COPY[action.decision].label}. No source systems were modified.`,
      };
    case "run_changed":
      return {
        ...EMPTY_REVIEW_FORM,
        statusMessage: action.sameRun && state.recorded ? state.statusMessage : null,
      };
  }
}

/** Human-readable label for failure classes without exposing internal snake_case. */
export function failureClassLabel(value: string): string {
  return value
    .replaceAll("_", " ")
    .replace(/\b(api|gcp|sql)\b/g, (word) => word.toUpperCase())
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

/** How many times each evidence record is cited anywhere in the package. */
export function citationCounts(pkg: ApprovalPackage): Map<string, number> {
  const lists: (readonly string[] | undefined)[] = [
    ...allClaims(pkg).map((claim) => claim.evidence_ids),
    ...(pkg.diagnosis?.causal_chain ?? []).map((link) => link.evidence_ids),
    ...(pkg.hypotheses ?? []).flatMap((hyp) => [hyp.supporting_evidence_ids, hyp.refuting_evidence_ids]),
    ...(pkg.timeline ?? []).map((event) => event.evidence_ids),
    ...(pkg.dependencies ?? []).map((edge) => edge.evidence_ids),
    pkg.blast_radius?.evidence_ids,
    ...(pkg.recommendations ?? []).map((rec) => rec.evidence_ids),
  ];
  const counts = new Map<string, number>();
  for (const id of lists.flatMap((list) => list ?? [])) counts.set(id, (counts.get(id) ?? 0) + 1);
  return counts;
}
