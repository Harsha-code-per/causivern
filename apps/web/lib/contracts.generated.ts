// Generated from packages/contracts/schema/v1.json. Do not edit.

export type Id = string;
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "SourceKind".
 */
export type SourceKind =
  | "alert"
  | "log"
  | "metric"
  | "execution"
  | "configuration"
  | "change"
  | "code"
  | "source_data"
  | "past_incident"
  | "metadata";
export type Component = string;
export type ObservedAt = string;
export type Summary = string;
export type Id1 = string;
export type Component1 = string;
export type Locator = string;
export type RetrievedAt = string;
export type ObservedAt1 = string | null;
export type RedactedContent = string;
export type Sha256 = string;
export type ToolEventId = string;
export type Id2 = string;
export type Statement = string;
/**
 * @minItems 1
 */
export type EvidenceIds = [string, ...string[]];
export type Outcome = "incident" | "false_alarm" | "uncertain";
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "FailureClass".
 */
export type FailureClass =
  | "pipeline"
  | "schema_contract"
  | "sql_transformation"
  | "gcp_service"
  | "identity_connectivity"
  | "infrastructure_configuration"
  | "api_dependency"
  | "data_quality"
  | "application_framework"
  | "unknown";
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Severity".
 */
export type Severity = "critical" | "high" | "medium" | "low" | "unknown";
export type Rationale = string;
export type BusinessImpact = string | null;
export type SlaImpact = string | null;
export type FirstAffectedComponent = string | null;
export type RelatedSignalIds = string[];
/**
 * @minItems 1
 */
export type EvidenceIds1 = [string, ...string[]];
export type Id3 = string;
export type Statement1 = string;
export type Status = "open" | "supported" | "rejected";
export type SupportingEvidenceIds = string[];
export type RefutingEvidenceIds = string[];
export type MissingEvidence = string[];
export type Id4 = string;
export type OccurredAt = string;
export type Component2 = string;
export type Description = string;
/**
 * @minItems 1
 */
export type EvidenceIds2 = [string, ...string[]];
export type Upstream = string;
export type Downstream = string;
export type Relation = string;
/**
 * @minItems 1
 */
export type EvidenceIds3 = [string, ...string[]];
export type Origin = string;
export type Upstream1 = string[];
export type Downstream1 = string[];
export type EvidenceIds4 = string[];
export type Limits = string[];
export type CauseClaimId = string;
export type EffectClaimId = string;
/**
 * @minItems 1
 */
export type EvidenceIds5 = [string, ...string[]];
export type RootCauseLocation = string | null;
export type CausalClaims = Claim[];
export type CausalChain = CausalLink[];
export type Confidence = number;
export type ConfidenceRationale = string;
export type MissingEvidence1 = string[];
export type Status1 = "supported" | "unsupported" | "not_checked";
export type Notes = string[];
export type Action = "code" | "configuration" | "infrastructure" | "permission" | "data" | "wait" | "escalate";
export type Status2 = "proposed";
export type Description1 = string;
export type Location = string | null;
export type ProposedPatch = string | null;
export type Justification = string | null;
/**
 * @minItems 1
 */
export type Risks = [string, ...string[]];
export type ImpactedComponents = string[];
/**
 * @minItems 1
 */
export type Validation = [string, ...string[]];
/**
 * @minItems 1
 */
export type Rollback = [string, ...string[]];
/**
 * @minItems 1
 */
export type EvidenceIds6 = [string, ...string[]];
export type Id5 = string;
export type Tool = string;
export type StartedAt = string;
export type FinishedAt = string;
export type Status3 = "success" | "failure" | "denied" | "timeout";
export type EvidenceIds7 = string[];
export type ErrorCode = string | null;
export type Provider = string;
export type Model = string;
export type PromptVersion = string;
export type Seed = number | null;
export type InputTokens = number | null;
export type OutputTokens = number | null;
export type ModelCalls = number;
export type ToolCalls = number;
export type ElapsedMs = number;
export type CostMicrousd = 0 | null;
export type SchemaVersion = "1.0";
export type Id6 = string;
/**
 * @minItems 1
 */
export type Signals = [Signal, ...Signal[]];
export type CreatedAt = string;
/**
 * @minItems 1
 */
export type Signals1 = [Signal, ...Signal[]];
export type IdempotencyKey = string;
export type IdempotencyKey1 = string;
export type SchemaVersion1 = "1.0";
export type Id7 = string;
export type IncidentId = string;
export type Revision = number;
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "RunState".
 */
export type RunState =
  "queued" | "investigating" | "awaiting_review" | "approved" | "rejected" | "superseded" | "failed";
export type CreatedAt1 = string;
export type ModelCalls1 = number;
export type ToolCalls1 = number;
export type RunId = string;
export type Sequence = number;
export type OccurredAt1 = string;
export type Kind = "state" | "hypothesis" | "tool" | "loop" | "budget" | "diagnosis" | "recommendation" | "review";
export type Summary1 = string;
export type EvidenceIds8 = string[];
export type ToolEventId1 = string | null;
export type Events = RunEvent[];
export type ToolEvents = ToolEvent[];
export type Evidence1 = Evidence[];
export type Usage1 = Usage[];
export type Revision1 = number;
export type IdempotencyKey2 = string;
export type Decision = "approve" | "reject" | "request_investigation";
export type Feedback = string | null;
export type GuardAccepted = boolean | null;
export type RunId1 = string;
export type ActorId = string;
export type DecidedAt = string;
export type SchemaVersion2 = "1.0";
export type GeneratedAt = string;
export type Evidence2 = Evidence[];
export type Hypotheses = Hypothesis[];
export type Timeline = TimelineEvent[];
export type Dependencies = DependencyEdge[];
export type Recommendations = Recommendation[];
export type Status4 = "proven" | "partly_proven";
export type Title = string;
export type Kind1 = "value_fits" | "limit" | "not_expired" | "keep" | "forbid" | "access" | "one_of";
export type Place = string;
export type Field = string | null;
export type GoodValues = string[];
export type BadValues = string[];
export type Minimum = string | null;
export type Maximum = string | null;
export type Fragments = string[];
export type Roles = string[];
export type Accounts = string[];
export type Allowed = string[];
/**
 * @minItems 3
 * @maxItems 3
 */
export type Checks = [GuardCheck, GuardCheck, GuardCheck];
export type Version = "before_change" | "bad_version" | "proposed_fix";
export type Result = "passes" | "blocked" | "not_shown";
export type MinutesBeforeAlert = number | null;
export type Missing = string[];
/**
 * @minItems 1
 */
export type EvidenceIds9 = [string, ...string[]];
export type ToolEvents1 = ToolEvent[];
export type Usage2 = Usage[];
export type MissingEvidence2 = string[];
export type Completion = "complete" | "partial" | "false_alarm";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "superseded";
export type Reviews = ReviewRecord[];

/**
 * Catalog for code generation; each definition is an independent wire model.
 */
export interface ContractCatalog {
  Signal?: Signal;
  Evidence?: Evidence;
  Claim?: Claim;
  Classification?: Classification;
  Hypothesis?: Hypothesis;
  TimelineEvent?: TimelineEvent;
  DependencyEdge?: DependencyEdge;
  BlastRadius?: BlastRadius;
  CausalLink?: CausalLink;
  Diagnosis?: Diagnosis;
  PatchCheck?: PatchCheck;
  Recommendation?: Recommendation;
  ToolEvent?: ToolEvent;
  Usage?: Usage;
  Incident?: Incident;
  CreateIncidentRequest?: CreateIncidentRequest;
  StartRunRequest?: StartRunRequest;
  Run?: Run;
  RunEvent?: RunEvent;
  RunTrace?: RunTrace;
  ReviewRequest?: ReviewRequest;
  ReviewRecord?: ReviewRecord;
  ApprovalPackage?: ApprovalPackage;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Signal".
 */
export interface Signal {
  id: Id;
  source: SourceKind;
  component: Component;
  observed_at: ObservedAt;
  summary: Summary;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Evidence".
 */
export interface Evidence {
  id: Id1;
  source: SourceKind;
  component: Component1;
  locator: Locator;
  retrieved_at: RetrievedAt;
  observed_at?: ObservedAt1;
  redacted_content: RedactedContent;
  sha256: Sha256;
  tool_event_id: ToolEventId;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Claim".
 */
export interface Claim {
  id: Id2;
  statement: Statement;
  evidence_ids: EvidenceIds;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Classification".
 */
export interface Classification {
  outcome: Outcome;
  failure_class: FailureClass;
  severity: Severity;
  rationale: Rationale;
  business_impact?: BusinessImpact;
  sla_impact?: SlaImpact;
  first_affected_component?: FirstAffectedComponent;
  related_signal_ids?: RelatedSignalIds;
  evidence_ids: EvidenceIds1;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Hypothesis".
 */
export interface Hypothesis {
  id: Id3;
  statement: Statement1;
  status: Status;
  supporting_evidence_ids?: SupportingEvidenceIds;
  refuting_evidence_ids?: RefutingEvidenceIds;
  missing_evidence?: MissingEvidence;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "TimelineEvent".
 */
export interface TimelineEvent {
  id: Id4;
  occurred_at: OccurredAt;
  component: Component2;
  description: Description;
  evidence_ids: EvidenceIds2;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "DependencyEdge".
 */
export interface DependencyEdge {
  upstream: Upstream;
  downstream: Downstream;
  relation: Relation;
  evidence_ids: EvidenceIds3;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "BlastRadius".
 */
export interface BlastRadius {
  origin: Origin;
  upstream?: Upstream1;
  downstream?: Downstream1;
  evidence_ids?: EvidenceIds4;
  limits?: Limits;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "CausalLink".
 */
export interface CausalLink {
  cause_claim_id: CauseClaimId;
  effect_claim_id: EffectClaimId;
  evidence_ids: EvidenceIds5;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Diagnosis".
 */
export interface Diagnosis {
  symptom: Claim;
  root_cause?: Claim | null;
  root_cause_location?: RootCauseLocation;
  causal_claims?: CausalClaims;
  causal_chain?: CausalChain;
  confidence: Confidence;
  confidence_rationale: ConfidenceRationale;
  missing_evidence?: MissingEvidence1;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "PatchCheck".
 */
export interface PatchCheck {
  status: Status1;
  notes?: Notes;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Recommendation".
 */
export interface Recommendation {
  action: Action;
  status?: Status2;
  description: Description1;
  location?: Location;
  proposed_patch?: ProposedPatch;
  justification?: Justification;
  patch_check?: PatchCheck | null;
  risks: Risks;
  impacted_components: ImpactedComponents;
  validation: Validation;
  rollback: Rollback;
  evidence_ids: EvidenceIds6;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "ToolEvent".
 */
export interface ToolEvent {
  id: Id5;
  tool: Tool;
  started_at: StartedAt;
  finished_at: FinishedAt;
  status: Status3;
  evidence_ids?: EvidenceIds7;
  error_code?: ErrorCode;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Usage".
 */
export interface Usage {
  provider: Provider;
  model: Model;
  prompt_version: PromptVersion;
  seed?: Seed;
  input_tokens?: InputTokens;
  output_tokens?: OutputTokens;
  model_calls: ModelCalls;
  tool_calls: ToolCalls;
  elapsed_ms: ElapsedMs;
  cost_microusd?: CostMicrousd;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Incident".
 */
export interface Incident {
  schema_version: SchemaVersion;
  id: Id6;
  signals: Signals;
  created_at: CreatedAt;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "CreateIncidentRequest".
 */
export interface CreateIncidentRequest {
  signals: Signals1;
  idempotency_key: IdempotencyKey;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "StartRunRequest".
 */
export interface StartRunRequest {
  idempotency_key: IdempotencyKey1;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Run".
 */
export interface Run {
  schema_version: SchemaVersion1;
  id: Id7;
  incident_id: IncidentId;
  revision: Revision;
  state: RunState;
  created_at: CreatedAt1;
  model_calls: ModelCalls1;
  tool_calls: ToolCalls1;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "RunEvent".
 */
export interface RunEvent {
  run_id: RunId;
  sequence: Sequence;
  occurred_at: OccurredAt1;
  kind: Kind;
  summary: Summary1;
  evidence_ids?: EvidenceIds8;
  tool_event_id?: ToolEventId1;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "RunTrace".
 */
export interface RunTrace {
  run: Run;
  events?: Events;
  tool_events?: ToolEvents;
  evidence?: Evidence1;
  usage?: Usage1;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "ReviewRequest".
 */
export interface ReviewRequest {
  revision: Revision1;
  idempotency_key: IdempotencyKey2;
  decision: Decision;
  feedback?: Feedback;
  guard_accepted?: GuardAccepted;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "ReviewRecord".
 */
export interface ReviewRecord {
  run_id: RunId1;
  actor_id: ActorId;
  decided_at: DecidedAt;
  request: ReviewRequest;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "ApprovalPackage".
 */
export interface ApprovalPackage {
  schema_version: SchemaVersion2;
  incident: Incident;
  run: Run;
  generated_at: GeneratedAt;
  classification?: Classification | null;
  evidence?: Evidence2;
  hypotheses?: Hypotheses;
  timeline?: Timeline;
  dependencies?: Dependencies;
  blast_radius?: BlastRadius | null;
  diagnosis?: Diagnosis | null;
  recommendations?: Recommendations;
  guard?: Guard | null;
  tool_events?: ToolEvents1;
  usage?: Usage2;
  missing_evidence?: MissingEvidence2;
  completion: Completion;
  approval_status?: ApprovalStatus;
  reviews?: Reviews;
}
/**
 * A check that stops this kind of failure next time. Proposed, never installed.
 *
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "Guard".
 */
export interface Guard {
  status: Status4;
  title: Title;
  rule: GuardRule;
  checks: Checks;
  minutes_before_alert?: MinutesBeforeAlert;
  missing?: Missing;
  evidence_ids: EvidenceIds9;
}
/**
 * One general check. Code runs it on a new version of the watched place.
 *
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "GuardRule".
 */
export interface GuardRule {
  kind: Kind1;
  place: Place;
  field?: Field;
  good_values?: GoodValues;
  bad_values?: BadValues;
  minimum?: Minimum;
  maximum?: Maximum;
  fragments?: Fragments;
  roles?: Roles;
  accounts?: Accounts;
  allowed?: Allowed;
}
/**
 * This interface was referenced by `ContractCatalog`'s JSON-Schema
 * via the `definition` "GuardCheck".
 */
export interface GuardCheck {
  version: Version;
  result: Result;
}
