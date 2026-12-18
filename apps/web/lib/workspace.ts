// Synthetic fixture data for the workspace until the run API (#13) is connected.
// Every value is invented. Shapes come from the generated contract types.
import type { ApprovalPackage } from "./contracts.generated";

const ORDERS_EXTRACT_EVIDENCE = [
  {
    id: "00000000-0000-4000-8000-000000000101",
    source: "execution" as const,
    component: "orders-extract",
    locator: "fixture:execution-88",
    retrieved_at: "2026-12-18T06:31:00Z",
    observed_at: "2026-12-18T06:28:00Z",
    redacted_content: "run 88 status FAILED at task extract_orders",
    sha256: "a".repeat(64),
    tool_event_id: "00000000-0000-4000-8000-000000000201",
  },
  {
    id: "00000000-0000-4000-8000-000000000102",
    source: "log" as const,
    component: "orders-extract",
    locator: "fixture:log-17",
    retrieved_at: "2026-12-18T06:31:00Z",
    observed_at: "2026-12-18T06:28:00Z",
    redacted_content: "extract_orders exited 137 (OOMKilled, limit 2Gi)",
    sha256: "b".repeat(64),
    tool_event_id: "00000000-0000-4000-8000-000000000202",
  },
];

const RECOMMENDATION_EVIDENCE: [string, ...string[]] = [ORDERS_EXTRACT_EVIDENCE[1].id];

const INCIDENT_READY: ApprovalPackage = {
  schema_version: "1.0",
  incident: {
    schema_version: "1.0",
    id: "00000000-0000-4000-8000-000000000001",
    created_at: "2026-12-18T06:30:00Z",
    signals: [
      {
        id: "00000000-0000-4000-8000-000000000011",
        source: "alert",
        component: "orders-load",
        observed_at: "2026-12-18T06:29:00Z",
        summary: "Orders load failed; downstream reports are stale",
      },
    ],
  },
  run: {
    schema_version: "1.0",
    id: "00000000-0000-4000-8000-000000000021",
    incident_id: "00000000-0000-4000-8000-000000000001",
    revision: 1,
    state: "awaiting_review",
    created_at: "2026-12-18T06:30:30Z",
    model_calls: 0,
    tool_calls: 4,
  },
  generated_at: "2026-12-18T06:34:00Z",
  completion: "complete",
  classification: {
    outcome: "incident",
    failure_class: "pipeline",
    severity: "high",
    rationale: "Daily order reports depend on this load and are now stale.",
    business_impact: "Daily order reports delayed",
    first_affected_component: "orders-load",
    evidence_ids: [ORDERS_EXTRACT_EVIDENCE[0].id],
  },
  evidence: ORDERS_EXTRACT_EVIDENCE,
  hypotheses: [
    {
      id: "00000000-0000-4000-8000-000000000301",
      statement: "extract_orders ran out of memory",
      status: "supported",
      supporting_evidence_ids: [ORDERS_EXTRACT_EVIDENCE[1].id],
      refuting_evidence_ids: [],
      missing_evidence: [],
    },
    {
      id: "00000000-0000-4000-8000-000000000302",
      statement: "an oversized source batch triggered the memory spike",
      status: "open",
      supporting_evidence_ids: [],
      refuting_evidence_ids: [],
      missing_evidence: ["Batch size metric for run 88"],
    },
    {
      id: "00000000-0000-4000-8000-000000000303",
      statement: "warehouse credentials expired",
      status: "rejected",
      supporting_evidence_ids: [],
      refuting_evidence_ids: [ORDERS_EXTRACT_EVIDENCE[1].id],
      missing_evidence: [],
    },
  ],
  diagnosis: {
    symptom: {
      id: "00000000-0000-4000-8000-000000000401",
      statement: "orders-load failed in run 88",
      evidence_ids: [ORDERS_EXTRACT_EVIDENCE[0].id],
    },
    root_cause: {
      id: "00000000-0000-4000-8000-000000000402",
      statement: "extract_orders exceeded its 2Gi memory limit",
      evidence_ids: [ORDERS_EXTRACT_EVIDENCE[1].id],
    },
    root_cause_location: "orders-extract",
    causal_claims: [
      {
        id: "00000000-0000-4000-8000-000000000402",
        statement: "extract_orders exceeded its 2Gi memory limit",
        evidence_ids: [ORDERS_EXTRACT_EVIDENCE[1].id],
      },
      {
        id: "00000000-0000-4000-8000-000000000401",
        statement: "orders-load failed in run 88",
        evidence_ids: [ORDERS_EXTRACT_EVIDENCE[0].id],
      },
    ],
    causal_chain: [
      {
        cause_claim_id: "00000000-0000-4000-8000-000000000402",
        effect_claim_id: "00000000-0000-4000-8000-000000000401",
        evidence_ids: [ORDERS_EXTRACT_EVIDENCE[0].id, ORDERS_EXTRACT_EVIDENCE[1].id],
      },
    ],
    confidence: 0.72,
    confidence_rationale:
      "One log line confirms the memory kill. The batch size that caused it is not in the bundle.",
    missing_evidence: ["Batch size metric for run 88"],
  },
  recommendations: [
    {
      action: "configuration",
      status: "proposed",
      description: "Cap extract_orders batches at 25,000 rows, or raise its memory limit",
      location: "deploy/orders-extract.yaml",
      proposed_patch: null,
      risks: ["Smaller batches run longer", "A higher limit raises memory cost per run"],
      impacted_components: ["orders-extract", "orders-load"],
      validation: ["Rerun extract_orders on the failed batch in staging"],
      rollback: ["Restore the previous batch size and memory limit"],
      evidence_ids: RECOMMENDATION_EVIDENCE,
    },
  ],
  tool_events: [],
  usage: [
    {
      provider: "fixture",
      model: "synthetic-fixture-v1",
      prompt_version: "fixture-1",
      model_calls: 0,
      tool_calls: 4,
      elapsed_ms: 0,
    },
  ],
  missing_evidence: ["Batch size metric for run 88"],
};

const INCIDENT_FALSE_ALARM: ApprovalPackage = {
  ...INCIDENT_READY,
  incident: {
    ...INCIDENT_READY.incident,
    id: "00000000-0000-4000-8000-000000000003",
    signals: [
      {
        id: "00000000-0000-4000-8000-000000000031",
        source: "alert",
        component: "storage-node-3",
        observed_at: "2026-12-18T06:03:00Z",
        summary: "Disk usage warning",
      },
    ],
  },
  run: { ...INCIDENT_READY.run, id: "00000000-0000-4000-8000-000000000023", incident_id: "00000000-0000-4000-8000-000000000003" },
  completion: "false_alarm",
  classification: {
    outcome: "false_alarm",
    failure_class: "unknown",
    severity: "low",
    rationale: "Disk use fell back to 61 percent after a cleanup job.",
    evidence_ids: [ORDERS_EXTRACT_EVIDENCE[0].id],
  },
  hypotheses: [],
  diagnosis: null,
  recommendations: [],
  missing_evidence: [],
};

const INCIDENT_PARTIAL: ApprovalPackage = {
  ...INCIDENT_READY,
  incident: {
    ...INCIDENT_READY.incident,
    id: "00000000-0000-4000-8000-000000000004",
  },
  run: { ...INCIDENT_READY.run, id: "00000000-0000-4000-8000-000000000024", incident_id: "00000000-0000-4000-8000-000000000004" },
  completion: "partial",
  classification: {
    outcome: "uncertain",
    failure_class: "unknown",
    severity: "unknown",
    rationale: "Two services alerted at once and no log separates them.",
    evidence_ids: [ORDERS_EXTRACT_EVIDENCE[0].id],
  },
  hypotheses: [],
  diagnosis: null,
  recommendations: [],
  missing_evidence: ["Logs for 06:00 to 07:00 were not in the bundle"],
};

export type WorkspaceResult =
  | { status: "ready"; packages: ApprovalPackage[] }
  | { status: "empty" }
  | { status: "error"; message: string };

export function loadWorkspace(view: string | undefined): WorkspaceResult {
  if (view === "empty") {
    return { status: "empty" };
  }
  if (view === "error") {
    return {
      status: "error",
      message:
        "Incidents could not be loaded. Reload the page. If this keeps happening, the API is not reachable.",
    };
  }
  return { status: "ready", packages: [INCIDENT_READY, INCIDENT_FALSE_ALARM, INCIDENT_PARTIAL] };
}
