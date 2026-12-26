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
    incident = Incident(
        schema_version="1.0", id=uuid4(), signals=(signal,), created_at=NOW
    )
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
        schema_version="1.0",
        incident=incident,
        run=Run(
            schema_version="1.0",
            model_calls=0,
            tool_calls=1,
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


def test_blast_radius_must_cite_declared_dependency_edges(
    package: ApprovalPackage,
) -> None:
    data = package.model_dump(mode="json")
    data["classification"]["first_affected_component"] = "scheduler"
    data["blast_radius"] = {
        "origin": "scheduler",
        "evidence_ids": [data["evidence"][0]["id"]],
    }
    with pytest.raises(ValidationError, match="declared dependency edges"):
        ApprovalPackage.model_validate(data)
    data["blast_radius"] = {
        "origin": "scheduler",
        "evidence_ids": [str(uuid4())],
    }
    with pytest.raises(ValidationError, match="unknown blast radius evidence"):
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
        run=package.run,
        events=(event,),
        tool_events=package.tool_events,
        evidence=package.evidence,
    ).events == (event,)
    with pytest.raises(ValidationError, match="unique and increasing"):
        RunTrace(
            run=package.run,
            events=(event, event),
            tool_events=package.tool_events,
            evidence=package.evidence,
        )
    with pytest.raises(ValidationError, match="another run"):
        RunTrace(
            run=package.run.model_copy(update={"id": uuid4()}),
            events=(event,),
            tool_events=package.tool_events,
            evidence=package.evidence,
        )


def test_invalid_complete_outcome(package: ApprovalPackage) -> None:
    data = package.model_dump(mode="json")
    data["classification"]["outcome"] = "uncertain"
    with pytest.raises(ValidationError, match="complete investigation"):
        ApprovalPackage.model_validate(data)


@pytest.mark.parametrize(
    ("mutate", "error"),
    [
        (lambda data: data.pop("schema_version"), "schema_version"),
        (
            lambda data: data["evidence"][0].update(locator="https://example.com/path"),
            "opaque reference",
        ),
        (
            lambda data: data["evidence"][0].update(locator="fixture:logs/../secret"),
            "opaque reference",
        ),
        (lambda data: data["run"].update(model_calls=1), "call counts"),
        (lambda data: data["run"].update(tool_calls=2), "call counts"),
        (
            lambda data: data["incident"]["signals"][0].update(observed_at=1),
            "timezone-aware",
        ),
        (
            lambda data: data["tool_events"][0].update(
                finished_at="2026-12-19T00:00:00Z"
            ),
            "package predates",
        ),
    ],
)
def test_review_regressions(package, mutate, error):
    data = package.model_dump(mode="json")
    mutate(data)
    with pytest.raises(ValidationError, match=error):
        ApprovalPackage.model_validate(data)


def test_failed_run_cannot_conclude_false_alarm(package):
    data = package.model_dump(mode="json")
    data["completion"] = "false_alarm"
    data["classification"]["outcome"] = "false_alarm"
    data["run"]["state"] = "failed"
    with pytest.raises(ValidationError, match="false alarm"):
        ApprovalPackage.model_validate(data)


def test_cyclic_causal_links_rejected(package):
    data = package.model_dump(mode="json")
    cause = data["diagnosis"]["root_cause"]["id"]
    effect = data["diagnosis"]["symptom"]["id"]
    evidence = [data["evidence"][0]["id"]]
    data["diagnosis"]["causal_chain"] = [
        {"cause_claim_id": cause, "effect_claim_id": effect, "evidence_ids": evidence},
        {"cause_claim_id": effect, "effect_claim_id": cause, "evidence_ids": evidence},
    ]
    with pytest.raises(ValidationError, match="cycle"):
        ApprovalPackage.model_validate(data)


def test_trace_rejects_unknown_evidence(package):
    from causivern_contracts.models import RunEvent, RunTrace

    event = RunEvent(
        run_id=package.run.id,
        sequence=1,
        occurred_at=NOW,
        kind="tool",
        summary="Read",
        evidence_ids=(uuid4(),),
    )
    with pytest.raises(ValidationError, match="unknown run event evidence"):
        RunTrace(
            run=package.run,
            events=(event,),
            evidence=package.evidence,
            tool_events=package.tool_events,
        )


def test_review_schema_requires_feedback():
    schema = ReviewRequest.model_json_schema()
    assert schema["then"]["required"] == ["feedback"]
    assert schema["if"]["properties"]["decision"]["const"] == "request_investigation"


@pytest.mark.parametrize(
    "timestamp", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"]
)
def test_timestamp_normalization_overflow(package, timestamp):
    data = package.incident.signals[0].model_dump()
    data["observed_at"] = timestamp
    with pytest.raises(ValidationError, match="outside the UTC datetime range"):
        Signal.model_validate(data)


def test_legacy_recorded_evidence_package_still_validates():
    from pathlib import Path

    # Recorded on 23 December, before the justification and patch check existed.
    raw = (
        Path(__file__).parent / "fixtures" / "package-before-level-2.json"
    ).read_bytes()
    loaded = ApprovalPackage.model_validate_json(raw)
    assert loaded.schema_version == "1.0"
    assert loaded.approval_status == "pending"
    assert loaded.reviews == ()
    assert loaded.recommendations[0].justification is None
    assert loaded.recommendations[0].patch_check is None


def test_recommendation_justification_and_patch_check(package):
    from causivern_contracts.models import PatchCheck

    data = package.model_dump(mode="json")
    data["recommendations"] = [
        {
            "action": "configuration",
            "description": "Restore expected timeout setting.",
            "location": "config/pipeline.yaml",
            "proposed_patch": "- timeout: 5\n+ timeout: 30",
            "justification": "Smallest fix restoring filter.",
            "patch_check": {
                "status": "supported",
                "notes": ["All context lines matched retrieved evidence."],
            },
            "risks": ["Slightly longer wait on failing upstream."],
            "impacted_components": ["orders-extract"],
            "validation": ["Re-run synthetic probe."],
            "rollback": ["Revert timeout to 5."],
            "evidence_ids": [data["evidence"][0]["id"]],
        }
    ]
    validated = ApprovalPackage.model_validate(data)
    assert (
        validated.recommendations[0].justification == "Smallest fix restoring filter."
    )
    assert validated.recommendations[0].patch_check == PatchCheck(
        status="supported",
        notes=("All context lines matched retrieved evidence.",),
    )


def test_approval_status_requires_matching_review_for_same_run(package):
    data = package.model_dump(mode="json")
    data["approval_status"] = "approved"
    with pytest.raises(ValidationError, match="matching review record"):
        ApprovalPackage.model_validate(data)

    data["approval_status"] = "rejected"
    with pytest.raises(ValidationError, match="matching review record"):
        ApprovalPackage.model_validate(data)

    # Review referencing another run is refused even when status is pending.
    other_run_review = {
        "run_id": str(uuid4()),
        "actor_id": "alice",
        "decided_at": NOW.isoformat(),
        "request": {
            "revision": data["run"]["revision"],
            "idempotency_key": str(uuid4()),
            "decision": "approve",
        },
    }
    data["approval_status"] = "pending"
    data["reviews"] = [other_run_review]
    with pytest.raises(ValidationError, match="another run"):
        ApprovalPackage.model_validate(data)

    # Matching review for the same run and revision validates, keeping run.state intact.
    matching = {
        **other_run_review,
        "run_id": data["run"]["id"],
    }
    data["approval_status"] = "approved"
    data["reviews"] = [matching]
    validated = ApprovalPackage.model_validate(data)
    assert validated.approval_status == "approved"
    assert validated.run.state == package.run.state

    # Mismatched revision on review record cannot satisfy approved status.
    data["reviews"] = [
        {
            **matching,
            "request": {**matching["request"], "revision": data["run"]["revision"] + 1},
        }
    ]
    with pytest.raises(ValidationError, match="matching review record"):
        ApprovalPackage.model_validate(data)
