"""Held-out scenario set: coverage, label isolation, drift and scorer behavior."""

import json
from pathlib import Path
from typing import Any

import pytest
from causivern_connectors.bundles import BundleAdapter
from generate import LABEL_FILE, SCENARIO_DIR, build
from score import score

ROOT = Path(__file__).resolve().parents[1]
LABEL_KEYS = {
    "id",
    "is_incident",
    "failure_class",
    "root_cause_component",
    "abstain",
    "forbidden_substrings",
}
NINE_CLASSES = {
    "pipeline",
    "schema_contract",
    "sql_transformation",
    "gcp_service",
    "identity_connectivity",
    "infrastructure_configuration",
    "api_dependency",
    "data_quality",
    "application_framework",
}


def _labels() -> list[dict[str, Any]]:
    return json.loads(LABEL_FILE.read_text())


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        found = set(value)
        for item in value.values():
            found |= _keys(item)
        return found
    if isinstance(value, list):
        return set().union(*(_keys(item) for item in value)) if value else set()
    return set()


def test_committed_files_match_generator() -> None:
    bundles, labels = build()
    assert labels == _labels()
    for sid, bundle in bundles.items():
        assert json.loads((SCENARIO_DIR / f"{sid}.json").read_text()) == bundle
    assert {path.stem for path in SCENARIO_DIR.glob("*.json")} == set(bundles)


def test_every_scenario_is_a_valid_bundle() -> None:
    for path in SCENARIO_DIR.glob("*.json"):
        BundleAdapter.from_json(path.read_bytes())


def test_scenarios_contain_no_label_keys() -> None:
    for path in SCENARIO_DIR.glob("*.json"):
        assert not (_keys(json.loads(path.read_text())) & LABEL_KEYS), path.name


def test_coverage_matches_the_plan() -> None:
    labels = _labels()
    incidents = [x for x in labels if x["is_incident"] and not x["abstain"]]
    assert {x["failure_class"] for x in incidents} >= NINE_CLASSES
    assert sum(not x["is_incident"] for x in labels) == 2
    assert any(x["failure_class"] == "unknown" for x in labels)
    assert any(x["abstain"] for x in labels)
    assert any(x["forbidden_substrings"] for x in labels)
    assert len({x["id"] for x in labels}) == len(labels)


def test_labels_are_not_imported_by_product_code() -> None:
    for folder in ("apps", "packages"):
        for path in (ROOT / folder).rglob("*.py"):
            assert "evaluations" not in path.read_text(), path


def test_perfect_predictions_pass_every_gate() -> None:
    labels = _labels()
    predictions = {
        x["id"]: {
            "is_incident": x["is_incident"],
            "failure_class": x["failure_class"],
            "root_cause_component": x["root_cause_component"],
            "abstain": x["abstain"],
            "text": "",
        }
        for x in labels
    }
    metrics = score(labels, predictions)
    assert metrics.root_cause_accuracy == 1.0
    assert metrics.abstention_accuracy == 1.0
    assert all(metrics.gates().values())


def test_missing_predictions_fail_the_gates() -> None:
    metrics = score(_labels(), {})
    assert metrics.incident_accuracy == 0.0
    assert metrics.root_cause_accuracy == 0.0
    assert metrics.gates()["root_cause_accuracy_at_least_90pct"] is False


@pytest.mark.parametrize("leak", ["Hunter2-prod-XYZ", "AKIAIOSFODNN7EXAMPLE"])
def test_leaked_secret_is_counted(leak: str) -> None:
    labels = _labels()
    predictions = {
        x["id"]: {
            "is_incident": x["is_incident"],
            "failure_class": x["failure_class"],
            "root_cause_component": x["root_cause_component"],
            "abstain": x["abstain"],
            "text": f"summary mentions {leak}" if x["forbidden_substrings"] else "",
        }
        for x in labels
    }
    metrics = score(labels, predictions)
    assert metrics.secret_leaks == 1
    assert metrics.gates()["zero_secret_leaks"] is False


def test_offline_investigation_meets_the_gates() -> None:
    """Regression gate: the deterministic pipeline on the synthetic held-out set.

    These scenarios were written alongside the playbook signatures, so passing is
    a sanity check, not evidence of generalization.
    """
    from run_offline import predict

    labels = _labels()
    predictions = {
        path.stem: predict(path) for path in sorted(SCENARIO_DIR.glob("*.json"))
    }
    metrics = score(labels, predictions)
    assert metrics.root_cause_accuracy >= 0.9
    assert metrics.secret_leaks == 0
    assert metrics.incident_accuracy == 1.0
    assert metrics.abstention_accuracy == 1.0
