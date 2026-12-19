"""UI fixtures: every package validates through the shared contract and is up to date (#15)."""

import importlib.util
import json
from pathlib import Path

from causivern_contracts.models import ApprovalPackage

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "apps" / "web" / "lib" / "workspace-fixtures.json"
GENERATOR = ROOT / "scripts" / "generate_ui_fixtures.py"


def _generator():
    spec = importlib.util.spec_from_file_location("generate_ui_fixtures", GENERATOR)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _packages() -> list[ApprovalPackage]:
    data = json.loads(FIXTURE.read_text())
    return [ApprovalPackage.model_validate(item) for item in data["packages"]]


def test_fixture_file_is_up_to_date_with_the_generator() -> None:
    assert FIXTURE.read_text() == _generator().render()


def test_every_package_passes_contract_validation() -> None:
    assert len(_packages()) == 3


def test_states_cover_complete_false_alarm_and_partial() -> None:
    assert {package.completion for package in _packages()} == {
        "complete",
        "false_alarm",
        "partial",
    }


def test_tool_events_match_run_call_counts() -> None:
    for package in _packages():
        assert package.run.tool_calls == len(package.tool_events) > 0


def test_digests_are_computed_from_content() -> None:
    from hashlib import sha256

    for package in _packages():
        for record in package.evidence:
            expected = sha256(record.redacted_content.encode("utf-8")).hexdigest()
            assert record.sha256 == expected


def test_alternate_states_have_evidence_matching_their_rationale() -> None:
    by_state = {package.completion: package for package in _packages()}
    false_alarm = by_state["false_alarm"]
    assert false_alarm.classification is not None
    assert false_alarm.classification.evidence_ids
    assert "cleanup" in " ".join(r.redacted_content for r in false_alarm.evidence)
    partial = by_state["partial"]
    assert partial.diagnosis is None
    assert partial.missing_evidence
    assert partial.classification is not None
    assert len(partial.classification.evidence_ids) == 2


def test_recommendations_are_proposed_only() -> None:
    for package in _packages():
        assert all(item.status == "proposed" for item in package.recommendations)
