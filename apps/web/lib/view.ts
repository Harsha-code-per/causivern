// Pure view logic for the investigation workspace. No React, so it can be tested directly.
import type {
  ApprovalPackage,
  Claim,
  Completion,
  Evidence,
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
        "Offline synthetic fixture mode is read-only. Configure CAUSIVERN_API_URL and CAUSIVERN_API_TOKEN on the server to submit real decisions.",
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

/** Human-readable label for failure classes without exposing internal snake_case. */
export function failureClassLabel(value: string): string {
  return value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}
