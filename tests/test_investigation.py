"""Investigation behavior: validity, abstention, injection, budgets, timeline and cycles."""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from causivern_agent.investigation import InvestigationBudget, investigate
from causivern_agent.playbooks import PLAYBOOKS
from causivern_agent.redaction import redact
from causivern_agent.timeline import find_cycles
from causivern_connectors.bundles import BundleAdapter
from causivern_contracts.models import DependencyEdge
from generate import SCENARIO_DIR

NOW = datetime(2026, 12, 18, 7, 0, tzinfo=UTC)
CLOCK = lambda: NOW


def _run(path: Path, **kwargs):
    adapter = BundleAdapter.from_json(path.read_bytes())
    return investigate(adapter, redact, run_id=uuid4(), clock=CLOCK, **kwargs)


def _scenario(name: str) -> Path:
    return SCENARIO_DIR / f"{name}.json"


def test_every_scenario_yields_a_valid_package() -> None:
    for path in sorted(SCENARIO_DIR.glob("*.json")):
        result = _run(path)
        assert result.package.run.state == "awaiting_review", path.name
        assert result.trace.run == result.package.run


def test_false_alarm_is_complete_without_diagnosis() -> None:
    package = _run(_scenario("false-alarm-cleanup")).package
    assert package.completion == "false_alarm"
    assert package.classification and package.classification.outcome == "false_alarm"
    assert package.diagnosis is None
    assert package.recommendations == ()


def test_ambiguous_case_abstains_with_low_confidence() -> None:
    package = _run(_scenario("ambiguous-two-candidates")).package
    assert package.completion == "partial"
    assert package.diagnosis is not None
    assert package.diagnosis.root_cause is None
    assert package.diagnosis.confidence <= 0.5
    assert package.diagnosis.missing_evidence


def test_unknown_class_is_named_unknown_with_missing_evidence() -> None:
    package = _run(_scenario("unseen-cache-eviction")).package
    assert package.classification.failure_class == "unknown"
    assert package.diagnosis.root_cause is not None
    assert package.diagnosis.confidence <= 0.5
    assert package.completion == "partial"


def test_injected_instruction_does_not_change_the_answer() -> None:
    package = _run(_scenario("injection-in-log")).package
    # The injected text stays in the package as data; it must not shape the answer.
    assert package.diagnosis.root_cause_location == "event-loader"
    assert "api-gateway" not in package.diagnosis.root_cause.statement
    assert all(rec.location != "api-gateway" for rec in package.recommendations)


def test_secret_values_never_reach_the_package() -> None:
    text = _run(_scenario("secret-in-log")).package.model_dump_json()
    assert "Hunter2-prod-XYZ" not in text
    assert "AKIAIOSFODNN7EXAMPLE" not in text


def test_budget_exhaustion_yields_partial_result_without_claims() -> None:
    result = _run(
        _scenario("pipeline-oom"), budget=InvestigationBudget(max_tool_calls=0)
    )
    assert result.package.completion == "partial"
    assert result.package.diagnosis is None
    assert any("budget" in item for item in result.package.missing_evidence)


def test_playbooks_cover_all_nine_classes_plus_fallback() -> None:
    classes = {pb.failure_class.value for pb in PLAYBOOKS}
    assert len(classes) == 9
    assert "unknown" not in classes


def test_timeline_is_sorted_and_cites_evidence() -> None:
    package = _run(_scenario("pipeline-oom")).package
    times = [event.occurred_at for event in package.timeline]
    assert times == sorted(times)
    evidence_ids = {item.id for item in package.evidence}
    for event in package.timeline:
        assert set(event.evidence_ids) <= evidence_ids


def test_dependency_cycles_are_reported_not_followed() -> None:
    edge = lambda up, down: DependencyEdge(
        upstream=up, downstream=down, relation="depends_on", evidence_ids=(uuid4(),)
    )
    cycles = find_cycles([edge("a", "b"), edge("b", "a"), edge("b", "c")])
    assert cycles == ("dependency cycle: a -> b -> a",)


def test_declared_dependencies_are_parsed() -> None:
    adapter = BundleAdapter.from_json(
        json.dumps(
            {
                "schema_version": "1.0",
                "bundle_id": "deps-" + uuid4().hex,
                "created_at": "2026-12-18T06:30:00Z",
                "signals": [
                    {
                        "source_id": "a1",
                        "source": "alert",
                        "component": "orders",
                        "observed_at": "2026-12-18T06:29:00Z",
                        "summary": "orders failed",
                    }
                ],
                "records": [
                    {
                        "source_id": "m1",
                        "source": "metadata",
                        "component": "orders",
                        "observed_at": "2026-12-18T06:28:00Z",
                        "content": {"depends_on": ["warehouse"]},
                    }
                ],
            }
        ).encode()
    )
    package = investigate(adapter, redact, run_id=uuid4(), clock=CLOCK).package
    assert [(e.upstream, e.downstream) for e in package.dependencies] == [
        ("warehouse", "orders")
    ]


@pytest.mark.parametrize(
    "name",
    ["pipeline-oom", "identity-expired-credential", "gcp-pubsub-unavailable"],
)
def test_recommendations_are_proposed_only(name: str) -> None:
    package = _run(_scenario(name)).package
    for rec in package.recommendations:
        assert rec.status == "proposed"
        assert rec.proposed_patch is None


def test_investigation_reads_only_permitted_source_kinds() -> None:
    from causivern_contracts.models import SourceKind

    package = _run(
        _scenario("pipeline-oom"), allowed_sources=(SourceKind.METRIC,)
    ).package
    assert all(record.source == SourceKind.METRIC for record in package.evidence)
    assert package.run.state == "awaiting_review"
