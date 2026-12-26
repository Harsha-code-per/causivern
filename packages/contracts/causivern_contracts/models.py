"""Validated, immutable records shared by incident producers and consumers."""

from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Annotated, Literal, Protocol, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("text must not be blank")
    return value


Text = Annotated[str, Field(min_length=1, max_length=16_384), AfterValidator(nonblank)]
Identifier = Annotated[
    str, Field(min_length=1, max_length=512), AfterValidator(nonblank)
]
Nonnegative = Annotated[int, Field(ge=0)]
Revision = Annotated[int, Field(ge=1)]
Confidence = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
EvidenceRefs = Annotated[tuple[UUID, ...], Field(min_length=1)]


def to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC)
    except OverflowError as exc:
        raise ValueError("timestamp is outside the UTC datetime range") from exc


def validate_timestamp_input(value: object) -> object:
    if not isinstance(value, (str, datetime)):
        # Pydantic converts ValueError into a validation error; TypeError escapes.
        raise ValueError(  # noqa: TRY004
            "timestamp must be a timezone-aware datetime or ISO 8601 string"
        )
    return value


Timestamp = Annotated[
    AwareDatetime, BeforeValidator(validate_timestamp_input), AfterValidator(to_utc)
]
Locator = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_./:@#-]{0,511}$")]


def validate_locator(value: str) -> str:
    if "://" in value or ".." in value.split("/"):
        raise ValueError(
            "locator must be an opaque reference, not a URL or traversal path"
        )
    return value


EvidenceLocator = Annotated[Locator, AfterValidator(validate_locator)]


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, revalidate_instances="always"
    )


class FailureClass(StrEnum):
    PIPELINE = "pipeline"
    SCHEMA = "schema_contract"
    SQL = "sql_transformation"
    GCP = "gcp_service"
    IDENTITY = "identity_connectivity"
    INFRASTRUCTURE = "infrastructure_configuration"
    API = "api_dependency"
    DATA_QUALITY = "data_quality"
    APPLICATION = "application_framework"
    UNKNOWN = "unknown"


class SourceKind(StrEnum):
    ALERT = "alert"
    LOG = "log"
    METRIC = "metric"
    EXECUTION = "execution"
    CONFIG = "configuration"
    CHANGE = "change"
    CODE = "code"
    SOURCE_DATA = "source_data"
    INCIDENT = "past_incident"
    METADATA = "metadata"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class RunState(StrEnum):
    QUEUED = "queued"
    INVESTIGATING = "investigating"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    FAILED = "failed"


class Signal(Contract):
    id: UUID
    source: SourceKind
    component: Identifier
    observed_at: Timestamp
    summary: Text


class Evidence(Contract):
    id: UUID
    source: SourceKind
    component: Identifier
    locator: EvidenceLocator
    retrieved_at: Timestamp
    observed_at: Timestamp | None = None
    redacted_content: Text
    sha256: Digest
    tool_event_id: UUID

    @model_validator(mode="after")
    def validate_digest(self) -> Self:
        if sha256(self.redacted_content.encode("utf-8")).hexdigest() != self.sha256:
            raise ValueError("evidence digest does not match redacted content")
        return self


class Claim(Contract):
    id: UUID
    statement: Text
    evidence_ids: EvidenceRefs


class Classification(Contract):
    outcome: Literal["incident", "false_alarm", "uncertain"]
    failure_class: FailureClass
    severity: Severity
    rationale: Text
    business_impact: Text | None = None
    sla_impact: Text | None = None
    first_affected_component: Identifier | None = None
    related_signal_ids: tuple[UUID, ...] = ()
    evidence_ids: EvidenceRefs


class Hypothesis(Contract):
    id: UUID
    statement: Text
    status: Literal["open", "supported", "rejected"]
    supporting_evidence_ids: tuple[UUID, ...] = ()
    refuting_evidence_ids: tuple[UUID, ...] = ()
    missing_evidence: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def require_disposition_evidence(self) -> Self:
        if self.status == "supported" and not self.supporting_evidence_ids:
            raise ValueError("supported hypothesis requires supporting evidence")
        if self.status == "rejected" and not self.refuting_evidence_ids:
            raise ValueError("rejected hypothesis requires refuting evidence")
        return self


class TimelineEvent(Contract):
    id: UUID
    occurred_at: Timestamp
    component: Identifier
    description: Text
    evidence_ids: EvidenceRefs


class DependencyEdge(Contract):
    upstream: Identifier
    downstream: Identifier
    relation: Identifier
    evidence_ids: EvidenceRefs


def dependency_reachability(
    origin: str, edges: Sequence[DependencyEdge]
) -> tuple[set[str], set[str], set[UUID]]:
    """Return reachable ancestors, descendants and their traversed citations."""

    def walk(reverse: bool) -> tuple[set[str], set[UUID]]:
        adjacency: dict[str, list[tuple[str, tuple[UUID, ...]]]] = {}
        for edge in edges:
            if edge.relation != "depends_on":
                continue
            start, end = (
                (edge.downstream, edge.upstream)
                if reverse
                else (edge.upstream, edge.downstream)
            )
            adjacency.setdefault(start, []).append((end, edge.evidence_ids))
        seen = {origin}
        pending = [origin]
        cited: set[UUID] = set()
        while pending:
            for neighbor, ids in adjacency.get(pending.pop(), []):
                cited.update(ids)
                if neighbor not in seen:
                    seen.add(neighbor)
                    pending.append(neighbor)
        return seen - {origin}, cited

    upstream, upstream_ids = walk(True)
    downstream, downstream_ids = walk(False)
    return upstream, downstream, upstream_ids | downstream_ids


class BlastRadius(Contract):
    origin: Identifier
    upstream: tuple[Identifier, ...] = ()
    downstream: tuple[Identifier, ...] = ()
    evidence_ids: tuple[UUID, ...] = ()
    limits: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def validate_components(self) -> Self:
        for label, values in (
            ("upstream", self.upstream),
            ("downstream", self.downstream),
        ):
            if len(set(values)) != len(values):
                raise ValueError(f"duplicate {label} component")
            if self.origin in values:
                raise ValueError("blast radius cannot include its origin")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("duplicate blast radius evidence id")
        return self


class CausalLink(Contract):
    cause_claim_id: UUID
    effect_claim_id: UUID
    evidence_ids: EvidenceRefs


class Diagnosis(Contract):
    symptom: Claim
    root_cause: Claim | None = None
    root_cause_location: Identifier | None = None
    causal_claims: tuple[Claim, ...] = ()
    causal_chain: tuple[CausalLink, ...] = ()
    confidence: Confidence
    confidence_rationale: Text
    missing_evidence: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def require_uncertainty(self) -> Self:
        if self.root_cause is None:
            if self.root_cause_location is not None:
                raise ValueError("location requires root cause")
            if not self.missing_evidence or self.confidence > 0.5:
                raise ValueError(
                    "undetermined root cause requires missing evidence and low confidence"
                )
        elif self.root_cause_location is None:
            raise ValueError("root cause requires a location")
        return self


class PatchCheck(Contract):
    status: Literal["supported", "unsupported", "not_checked"]
    notes: tuple[Text, ...] = ()


class Recommendation(Contract):
    action: Literal[
        "code",
        "configuration",
        "infrastructure",
        "permission",
        "data",
        "wait",
        "escalate",
    ]
    status: Literal["proposed"] = "proposed"
    description: Text
    location: Identifier | None = None
    proposed_patch: Text | None = None
    justification: Text | None = None
    patch_check: PatchCheck | None = None
    risks: Annotated[tuple[Text, ...], Field(min_length=1)]
    impacted_components: tuple[Identifier, ...]
    validation: Annotated[tuple[Text, ...], Field(min_length=1)]
    rollback: Annotated[tuple[Text, ...], Field(min_length=1)]
    evidence_ids: EvidenceRefs

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        if self.action in ("wait", "escalate"):
            if self.proposed_patch is not None:
                raise ValueError("wait or escalation cannot include a patch")
        elif self.location is None:
            raise ValueError("proposed change requires a target location")
        return self


class ToolEvent(Contract):
    id: UUID
    tool: Identifier
    started_at: Timestamp
    finished_at: Timestamp
    status: Literal["success", "failure", "denied", "timeout"]
    evidence_ids: tuple[UUID, ...] = ()
    error_code: Identifier | None = None

    @model_validator(mode="after")
    def validate_time(self) -> Self:
        if self.finished_at < self.started_at:
            raise ValueError("tool event finished before it started")
        return self


class Usage(Contract):
    provider: Identifier
    model: Identifier
    prompt_version: Identifier
    seed: int | None = None
    input_tokens: Nonnegative | None = None
    output_tokens: Nonnegative | None = None
    model_calls: Nonnegative
    tool_calls: Nonnegative
    elapsed_ms: Nonnegative
    cost_microusd: Literal[0] | None = None


class Incident(Contract):
    schema_version: Literal["1.0"]
    id: UUID
    signals: Annotated[tuple[Signal, ...], Field(min_length=1)]
    created_at: Timestamp

    @model_validator(mode="after")
    def validate_signals(self) -> Self:
        unique_ids(self.signals, "signal")
        return self


class CreateIncidentRequest(Contract):
    signals: Annotated[tuple[Signal, ...], Field(min_length=1)]
    idempotency_key: UUID

    @model_validator(mode="after")
    def validate_signals(self) -> Self:
        unique_ids(self.signals, "signal")
        return self


class StartRunRequest(Contract):
    idempotency_key: UUID


class Run(Contract):
    schema_version: Literal["1.0"]
    id: UUID
    incident_id: UUID
    revision: Revision
    state: RunState
    created_at: Timestamp
    model_calls: Nonnegative
    tool_calls: Nonnegative


class RunEvent(Contract):
    run_id: UUID
    sequence: Revision
    occurred_at: Timestamp
    kind: Literal[
        "state",
        "hypothesis",
        "tool",
        "loop",
        "budget",
        "diagnosis",
        "recommendation",
        "review",
    ]
    summary: Text
    evidence_ids: tuple[UUID, ...] = ()
    tool_event_id: UUID | None = None


class RunTrace(Contract):
    run: Run
    events: tuple[RunEvent, ...] = ()
    tool_events: tuple[ToolEvent, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    usage: tuple[Usage, ...] = ()

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        sequences = tuple(event.sequence for event in self.events)
        if sequences != tuple(sorted(set(sequences))):
            raise ValueError("run event sequences must be unique and increasing")
        evidence_ids, tool_ids = validate_provenance(
            self.run, self.evidence, self.tool_events, self.usage
        )
        for event in self.events:
            if event.run_id != self.run.id:
                raise ValueError("event references another run")
            if event.tool_event_id is not None and event.tool_event_id not in tool_ids:
                raise ValueError("run event references unknown tool event")
            require_refs(event.evidence_ids, evidence_ids, "run event evidence")
        return self


class GuardRule(Contract):
    """One general check. Code runs it on a new version of the watched place."""

    kind: Literal[
        "value_fits",
        "limit",
        "not_expired",
        "keep",
        "forbid",
        "access",
        "one_of",
    ]
    place: Text
    field: Text | None = None
    good_values: tuple[Text, ...] = ()
    bad_values: tuple[Text, ...] = ()
    minimum: Text | None = None
    maximum: Text | None = None
    fragments: tuple[Text, ...] = ()
    roles: tuple[Text, ...] = ()
    accounts: tuple[Text, ...] = ()
    allowed: tuple[Text, ...] = ()


class GuardCheck(Contract):
    version: Literal["before_change", "bad_version", "proposed_fix"]
    result: Literal["passes", "blocked", "not_shown"]


class Guard(Contract):
    """A check that stops this kind of failure next time. Proposed, never installed."""

    status: Literal["proven", "partly_proven"]
    title: Text
    rule: GuardRule
    checks: Annotated[tuple[GuardCheck, ...], Field(min_length=3, max_length=3)]
    minutes_before_alert: Annotated[int, Field(gt=0)] | None = None
    missing: tuple[Text, ...] = ()
    evidence_ids: EvidenceRefs

    @model_validator(mode="after")
    def validate_proof(self) -> Self:
        results = {check.version: check.result for check in self.checks}
        if len(results) != 3:
            raise ValueError("a guard needs one result for each version")
        if results["bad_version"] != "blocked":
            raise ValueError("a guard must block the version that failed")
        if "blocked" in (results["before_change"], results["proposed_fix"]):
            raise ValueError("a guard must not block a working version")
        if (self.status == "proven") != ("not_shown" not in results.values()):
            raise ValueError("only a guard shown on every version is proven")
        if self.status == "partly_proven" and not self.missing:
            raise ValueError("a partly proven guard must say what is missing")
        return self


class ReviewRequest(Contract):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {
                "properties": {"decision": {"const": "request_investigation"}},
                "required": ["decision"],
            },
            "then": {
                "required": ["feedback"],
                "properties": {"feedback": {"type": "string", "minLength": 1}},
            },
        }
    )
    revision: Revision
    idempotency_key: UUID
    decision: Literal["approve", "reject", "request_investigation"]
    feedback: Text | None = None
    guard_accepted: bool | None = None

    @model_validator(mode="after")
    def require_feedback(self) -> Self:
        if self.guard_accepted is not None and self.decision == "request_investigation":
            raise ValueError(
                "a guard is decided together with an approval or rejection"
            )
        if self.decision == "request_investigation" and self.feedback is None:
            raise ValueError("additional investigation requires feedback")
        return self


class ReviewRecord(Contract):
    run_id: UUID
    actor_id: Identifier
    decided_at: Timestamp
    request: ReviewRequest


class ApprovalPackage(Contract):
    schema_version: Literal["1.0"]
    incident: Incident
    run: Run
    generated_at: Timestamp
    classification: Classification | None = None
    evidence: tuple[Evidence, ...] = ()
    hypotheses: tuple[Hypothesis, ...] = ()
    timeline: tuple[TimelineEvent, ...] = ()
    dependencies: tuple[DependencyEdge, ...] = ()
    blast_radius: BlastRadius | None = None
    diagnosis: Diagnosis | None = None
    recommendations: tuple[Recommendation, ...] = ()
    guard: Guard | None = None
    tool_events: tuple[ToolEvent, ...] = ()
    usage: tuple[Usage, ...] = ()
    missing_evidence: tuple[Text, ...] = ()
    completion: Literal["complete", "partial", "false_alarm"]
    approval_status: Literal["pending", "approved", "rejected", "superseded"] = (
        "pending"
    )
    reviews: tuple[ReviewRecord, ...] = ()

    @model_validator(mode="after")
    def validate_integrity(self) -> Self:
        if self.run.state not in (RunState.AWAITING_REVIEW, RunState.FAILED):
            raise ValueError("package requires a finished investigation snapshot")
        if any(review.run_id != self.run.id for review in self.reviews):
            raise ValueError("review record references another run")
        if self.approval_status in ("approved", "rejected"):
            expected_decision = (
                "approve" if self.approval_status == "approved" else "reject"
            )
            if not any(
                review.request.decision == expected_decision
                and review.request.revision == self.run.revision
                for review in self.reviews
            ):
                raise ValueError(
                    f"{self.approval_status} package requires a matching review record"
                )
        if self.incident.id != self.run.incident_id:
            raise ValueError("run references a different incident")
        if self.generated_at < self.run.created_at:
            raise ValueError("package predates run")
        if self.completion == "complete" and (
            self.run.state == RunState.FAILED
            or self.classification is None
            or self.classification.outcome != "incident"
            or self.diagnosis is None
            or self.diagnosis.root_cause is None
        ):
            raise ValueError(
                "complete investigation requires classification and root cause"
            )
        if self.completion == "partial" and not (
            self.missing_evidence
            or (self.diagnosis and self.diagnosis.missing_evidence)
        ):
            raise ValueError("partial investigation must identify missing evidence")
        if self.completion == "false_alarm" and (
            self.run.state == RunState.FAILED
            or self.classification is None
            or self.classification.outcome != "false_alarm"
        ):
            raise ValueError("false alarm requires false alarm classification")
        if self.classification and (
            self.classification.outcome == "false_alarm"
            and self.completion != "false_alarm"
        ):
            raise ValueError("false alarm classification requires matching completion")

        signal_ids = unique_ids(self.incident.signals, "signal")
        evidence_ids, _ = validate_provenance(
            self.run, self.evidence, self.tool_events, self.usage
        )
        unique_ids(self.hypotheses, "hypothesis")
        unique_ids(self.timeline, "timeline event")
        if any(
            record.retrieved_at > self.generated_at for record in self.evidence
        ) or any(event.finished_at > self.generated_at for event in self.tool_events):
            raise ValueError("package predates included evidence or tool events")

        if self.classification:
            require_refs(
                self.classification.related_signal_ids, signal_ids, "related signal"
            )
            require_refs(
                self.classification.evidence_ids,
                evidence_ids,
                "classification evidence",
            )
        for hypothesis in self.hypotheses:
            require_refs(
                hypothesis.supporting_evidence_ids, evidence_ids, "supporting evidence"
            )
            require_refs(
                hypothesis.refuting_evidence_ids, evidence_ids, "refuting evidence"
            )
        cited_items: tuple[TimelineEvent | DependencyEdge | Recommendation, ...] = (
            *self.timeline,
            *self.dependencies,
            *self.recommendations,
        )
        for item in cited_items:
            require_refs(item.evidence_ids, evidence_ids, "evidence")
        if self.guard:
            require_refs(self.guard.evidence_ids, evidence_ids, "guard evidence")
        if self.blast_radius:
            require_refs(
                self.blast_radius.evidence_ids,
                evidence_ids,
                "blast radius evidence",
            )
            radius = self.blast_radius
            if (
                self.classification
                and self.classification.first_affected_component != radius.origin
            ):
                raise ValueError("blast radius origin must match classification")
            upstream, downstream, cited = dependency_reachability(
                radius.origin, self.dependencies
            )
            if (
                set(radius.upstream) != upstream
                or set(radius.downstream) != downstream
                or set(radius.evidence_ids) != cited
            ):
                raise ValueError("blast radius must match declared dependency edges")
        if self.diagnosis:
            diagnosis = self.diagnosis
            claims = (diagnosis.symptom, *diagnosis.causal_claims)
            if diagnosis.root_cause:
                claims += (diagnosis.root_cause,)
            claim_ids = unique_ids(claims, "claim")
            for claim in claims:
                require_refs(claim.evidence_ids, evidence_ids, "claim evidence")
            for link in diagnosis.causal_chain:
                require_refs(
                    (link.cause_claim_id, link.effect_claim_id),
                    claim_ids,
                    "causal claim",
                )
                require_refs(link.evidence_ids, evidence_ids, "causal evidence")
            validate_causal_graph(claim_ids, diagnosis.causal_chain)
        return self


class Identified(Protocol):
    @property
    def id(self) -> UUID: ...


def unique_ids(records: Sequence[Identified], label: str) -> set[UUID]:
    ids = {record.id for record in records}
    if len(ids) != len(records):
        raise ValueError(f"duplicate {label} id")
    return ids


def require_refs(refs: tuple[UUID, ...], known: set[UUID], label: str) -> None:
    if not set(refs) <= known:
        raise ValueError(f"unknown {label} reference")


def validate_provenance(
    run: Run,
    evidence: tuple[Evidence, ...],
    events: tuple[ToolEvent, ...],
    usage: tuple[Usage, ...],
) -> tuple[set[UUID], set[UUID]]:
    evidence_ids = unique_ids(evidence, "evidence")
    tool_ids = unique_ids(events, "tool event")
    if run.tool_calls != len(events) or run.model_calls != sum(
        record.model_calls for record in usage
    ):
        raise ValueError("run call counts do not match provenance records")
    events_by_id = {event.id: event for event in events}
    evidence_by_id = {record.id: record for record in evidence}
    for record in evidence:
        if record.tool_event_id not in tool_ids:
            raise ValueError("evidence references unknown tool event")
        source_event = events_by_id[record.tool_event_id]
        if record.id not in source_event.evidence_ids:
            raise ValueError("tool event does not reference its evidence")
        if (
            not source_event.started_at
            <= record.retrieved_at
            <= source_event.finished_at
        ):
            raise ValueError("evidence retrieval timestamp is outside the tool event")
    for event in events:
        require_refs(event.evidence_ids, evidence_ids, "tool evidence")
        if any(
            evidence_by_id[item].tool_event_id != event.id
            for item in event.evidence_ids
        ):
            raise ValueError("tool event references evidence from another event")
    return evidence_ids, tool_ids


def validate_causal_graph(claim_ids: set[UUID], links: tuple[CausalLink, ...]) -> None:
    outgoing: dict[UUID, list[UUID]] = {claim: [] for claim in claim_ids}
    incoming = dict.fromkeys(claim_ids, 0)
    for link in links:
        outgoing[link.cause_claim_id].append(link.effect_claim_id)
        incoming[link.effect_claim_id] += 1
    ready = [claim for claim, count in incoming.items() if count == 0]
    visited = 0
    while ready:
        claim = ready.pop()
        visited += 1
        for effect in outgoing[claim]:
            incoming[effect] -= 1
            if incoming[effect] == 0:
                ready.append(effect)
    if visited != len(claim_ids):
        raise ValueError("causal graph contains a cycle")
