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
    return value.astimezone(UTC)


Timestamp = Annotated[AwareDatetime, AfterValidator(to_utc)]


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
    locator: Identifier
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
    cost_microusd: Literal[0] = 0


class Incident(Contract):
    schema_version: Literal["1.0"] = "1.0"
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
    schema_version: Literal["1.0"] = "1.0"
    id: UUID
    incident_id: UUID
    revision: Revision
    state: RunState
    created_at: Timestamp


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
    run_id: UUID
    revision: Revision
    events: tuple[RunEvent, ...] = ()
    tool_events: tuple[ToolEvent, ...] = ()

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        sequences = tuple(event.sequence for event in self.events)
        if sequences != tuple(sorted(set(sequences))):
            raise ValueError("run event sequences must be unique and increasing")
        tool_ids = unique_ids(self.tool_events, "tool event")
        for event in self.events:
            if event.run_id != self.run_id:
                raise ValueError("event references another run")
            if event.tool_event_id is not None and event.tool_event_id not in tool_ids:
                raise ValueError("run event references unknown tool event")
        return self


class ReviewRequest(Contract):
    revision: Revision
    idempotency_key: UUID
    decision: Literal["approve", "reject", "request_investigation"]
    feedback: Text | None = None

    @model_validator(mode="after")
    def require_feedback(self) -> Self:
        if self.decision == "request_investigation" and self.feedback is None:
            raise ValueError("additional investigation requires feedback")
        return self


class ReviewRecord(Contract):
    run_id: UUID
    actor_id: Identifier
    decided_at: Timestamp
    request: ReviewRequest


class ApprovalPackage(Contract):
    schema_version: Literal["1.0"] = "1.0"
    incident: Incident
    run: Run
    generated_at: Timestamp
    classification: Classification | None = None
    evidence: tuple[Evidence, ...] = ()
    hypotheses: tuple[Hypothesis, ...] = ()
    timeline: tuple[TimelineEvent, ...] = ()
    dependencies: tuple[DependencyEdge, ...] = ()
    diagnosis: Diagnosis | None = None
    recommendations: tuple[Recommendation, ...] = ()
    tool_events: tuple[ToolEvent, ...] = ()
    usage: tuple[Usage, ...] = ()
    missing_evidence: tuple[Text, ...] = ()
    completion: Literal["complete", "partial", "false_alarm"]

    @model_validator(mode="after")
    def validate_integrity(self) -> Self:
        if self.run.state not in (RunState.AWAITING_REVIEW, RunState.FAILED):
            raise ValueError("package requires a finished investigation snapshot")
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
            self.classification is None or self.classification.outcome != "false_alarm"
        ):
            raise ValueError("false alarm requires false alarm classification")
        if self.classification and (
            self.classification.outcome == "false_alarm"
            and self.completion != "false_alarm"
        ):
            raise ValueError("false alarm classification requires matching completion")

        signal_ids = unique_ids(self.incident.signals, "signal")
        evidence_ids = unique_ids(self.evidence, "evidence")
        tool_ids = unique_ids(self.tool_events, "tool event")
        unique_ids(self.hypotheses, "hypothesis")
        unique_ids(self.timeline, "timeline event")
        events = {event.id: event for event in self.tool_events}
        evidence_by_id = {record.id: record for record in self.evidence}
        for record in self.evidence:
            if record.tool_event_id not in tool_ids:
                raise ValueError("evidence references unknown tool event")
            if record.id not in events[record.tool_event_id].evidence_ids:
                raise ValueError("tool event does not reference its evidence")
        for event in self.tool_events:
            require_refs(event.evidence_ids, evidence_ids, "tool evidence")
            if any(
                evidence_by_id[item].tool_event_id != event.id
                for item in event.evidence_ids
            ):
                raise ValueError("tool event references evidence from another event")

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
        for item in (*self.timeline, *self.dependencies, *self.recommendations):
            require_refs(item.evidence_ids, evidence_ids, "evidence")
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
