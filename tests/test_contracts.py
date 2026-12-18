"""Contract validation, integrity checks and lossless serialization."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

import pytest
from causivern_contracts.models import (
    ApprovalPackage,
    Claim,
    Classification,
    Diagnosis,
    Evidence,
    FailureClass,
    Hypothesis,
    Incident,
    Recommendation,
    ReviewRequest,
    Run,
    RunState,
    Severity,
    Signal,
    SourceKind,
    ToolEvent,
    Usage,
)
from pydantic import ValidationError

NOW = datetime(2026, 12, 18, tzinfo=UTC)


@pytest.fixture
def package() -> ApprovalPackage:
    signal = Signal(
        id=uuid4(),
        source=SourceKind.ALERT,
        component="daily-load",
        observed_at=NOW,
        summary="Synthetic load stalled",
    )
    incident = Incident(id=uuid4(), signals=(signal,), created_at=NOW)
    event_id = uuid4()
    content = "  synthetic scheduler timeout\n"
    evidence = Evidence(
        id=uuid4(),
        source=SourceKind.LOG,
        component="scheduler",
        locator="fixture:log-1",
        retrieved_at=NOW,
        redacted_content=content,
        sha256=sha256(content.encode()).hexdigest(),
        tool_event_id=event_id,
    )
    event = ToolEvent(
        id=event_id,
        tool="read_logs",
        started_at=NOW,
        finished_at=NOW,
        status="success",
        evidence_ids=(evidence.id,),
    )
    symptom = Claim(id=uuid4(), statement="Load stalled", evidence_ids=(evidence.id,))
    root_cause = Claim(
        id=uuid4(), statement="Scheduler timeout", evidence_ids=(evidence.id,)
    )
    return ApprovalPackage(
        incident=incident,
        run=Run(
            id=uuid4(),
            incident_id=incident.id,
            revision=1,
            state=RunState.AWAITING_REVIEW,
            created_at=NOW,
        ),
        generated_at=NOW,
        classification=Classification(
            outcome="incident",
            failure_class=FailureClass.PIPELINE,
            severity=Severity.HIGH,
            rationale="Synthetic deadline exceeded",
            related_signal_ids=(signal.id,),
            evidence_ids=(evidence.id,),
        ),
        evidence=(evidence,),
        tool_events=(event,),
        diagnosis=Diagnosis(
            symptom=symptom,
            root_cause=root_cause,
            root_cause_location="scheduler",
            confidence=0.8,
            confidence_rationale="Synthetic evidence",
        ),
        completion="complete",
    )


def test_package_round_trip(package: ApprovalPackage) -> None:
    recovered = ApprovalPackage.model_validate_json(package.model_dump_json())
    assert recovered == package
    assert recovered.evidence[0].redacted_content == "  synthetic scheduler timeout\n"
    with pytest.raises(ValidationError, match="frozen"):
        recovered.run.revision = 2


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda data: data["diagnosis"]["root_cause"].update(evidence_ids=[uuid4()]),
            "unknown claim evidence",
        ),
        (
            lambda data: data["tool_events"][0].update(evidence_ids=[]),
            "does not reference",
        ),
        (
            lambda data: data["evidence"].append(data["evidence"][0]),
            "duplicate evidence",
        ),
        (
            lambda data: data["evidence"][0].update(redacted_content="altered"),
            "digest does not match",
        ),
        (lambda data: data["run"].update(incident_id=uuid4()), "different incident"),
        (lambda data: data["run"].update(state="queued"), "finished investigation"),
        (lambda data: data["run"].update(revision=0), "greater than or equal"),
        (lambda data: data.update(schema_version="2.0"), "1.0"),
        (lambda data: data["diagnosis"].update(confidence=1.01), "less than or equal"),
        (lambda data: data["classification"].update(evidence_ids=[]), "at least 1"),
        (lambda data: data.update(completion="partial"), "missing evidence"),
    ],
)
def test_invalid_packages(package, mutate, message) -> None:
    data = package.model_dump(mode="json")
    mutate(data)
    with pytest.raises(ValidationError, match=message):
        ApprovalPackage.model_validate(data)


def test_unresolved_diagnosis(package: ApprovalPackage) -> None:
    data = package.model_dump(mode="json")
    data["diagnosis"].update(
        root_cause=None,
        root_cause_location=None,
        confidence=0.3,
        missing_evidence=["deployment history"],
    )
    data["completion"] = "partial"
    assert ApprovalPackage.model_validate(data).diagnosis.root_cause is None


def test_timestamp_requires_offset(package: ApprovalPackage) -> None:
    data = package.incident.signals[0].model_dump()
    data["observed_at"] = "2026-12-18T12:00:00"
    with pytest.raises(ValidationError, match="timezone"):
        Signal.model_validate(data)
    data["observed_at"] = "2026-12-18T12:00:00+05:30"
    assert Signal.model_validate(data).observed_at.hour == 6


def test_hypothesis_and_review_require_evidence() -> None:
    with pytest.raises(ValidationError, match="refuting evidence"):
        Hypothesis(id=uuid4(), statement="Test", status="rejected")
    with pytest.raises(ValidationError, match="requires feedback"):
        ReviewRequest(
            revision=1, idempotency_key=uuid4(), decision="request_investigation"
        )


def test_mutation_and_paid_usage_rejected(package: ApprovalPackage) -> None:
    with pytest.raises(ValidationError, match="proposed"):
        Recommendation.model_validate(
            {
                "action": "code",
                "status": "applied",
                "description": "Test",
                "risks": ["risk"],
                "impacted_components": [],
                "validation": ["check"],
                "rollback": ["rollback"],
                "evidence_ids": [package.evidence[0].id],
            }
        )
    with pytest.raises(ValidationError, match="0"):
        Usage.model_validate(
            {
                "provider": "fixture",
                "model": "fixture",
                "prompt_version": "v1",
                "model_calls": 1,
                "tool_calls": 1,
                "elapsed_ms": 1,
                "cost_microusd": 1,
            }
        )


def test_trace_rejects_foreign_run_and_duplicate_sequence(
    package: ApprovalPackage,
) -> None:
    from causivern_contracts.models import RunEvent, RunTrace

    event = RunEvent(
        run_id=package.run.id,
        sequence=1,
        occurred_at=NOW,
        kind="tool",
        summary="Read",
        tool_event_id=package.tool_events[0].id,
    )
    assert RunTrace(
        run_id=package.run.id,
        revision=1,
        events=(event,),
        tool_events=package.tool_events,
    ).events == (event,)
    with pytest.raises(ValidationError, match="unique and increasing"):
        RunTrace(
            run_id=package.run.id,
            revision=1,
            events=(event, event),
            tool_events=package.tool_events,
        )
    with pytest.raises(ValidationError, match="another run"):
        RunTrace(
            run_id=uuid4(), revision=1, events=(event,), tool_events=package.tool_events
        )


def test_invalid_complete_outcome(package: ApprovalPackage) -> None:
    data = package.model_dump(mode="json")
    data["classification"]["outcome"] = "uncertain"
    with pytest.raises(ValidationError, match="complete investigation"):
        ApprovalPackage.model_validate(data)
