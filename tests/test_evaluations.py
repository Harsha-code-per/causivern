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


def _perfect() -> dict[str, dict[str, Any]]:
    return {
        x["id"]: {
            "is_incident": x["is_incident"],
            "failure_class": x["failure_class"],
            "root_cause_component": x["root_cause_component"],
            "abstain": x["abstain"],
            "text": "",
        }
        for x in _labels()
    }


def _label(**overrides: Any) -> dict[str, Any]:
    base = {
        "id": "case-1",
        "is_incident": True,
        "failure_class": "pipeline",
        "root_cause_component": "orders-extract",
        "abstain": False,
        "forbidden_substrings": [],
    }
    return {**base, **overrides}


def test_empty_label_set_is_rejected() -> None:
    with pytest.raises(ValueError):
        score([], {})


def test_malformed_label_flags_are_rejected() -> None:
    with pytest.raises(ValueError):
        score([_label(abstain="false")], {})
    with pytest.raises(ValueError):
        score([_label(is_incident=1)], {})


def test_eligible_case_without_root_cause_label_is_rejected() -> None:
    with pytest.raises(ValueError):
        score([_label(root_cause_component=None)], {})


def test_string_abstain_value_counts_as_wrong() -> None:
    labels = _labels()
    predictions = _perfect()
    abstainer = next(x["id"] for x in labels if x["abstain"])
    predictions[abstainer]["abstain"] = "false"
    assert score(labels, predictions).abstention_accuracy < 1.0


def test_false_abstention_on_an_eligible_case_is_counted() -> None:
    labels = _labels()
    predictions = _perfect()
    eligible = next(x["id"] for x in labels if x["is_incident"] and not x["abstain"])
    predictions[eligible]["abstain"] = True
    metrics = score(labels, predictions)
    assert metrics.abstention_accuracy < 1.0


def test_leak_in_an_extra_prediction_is_counted() -> None:
    labels = _labels()
    predictions = _perfect()
    predictions["not-a-label"] = {"text": "Hunter2-prod-XYZ"}
    metrics = score(labels, predictions)
    assert metrics.secret_leaks >= 1
    assert metrics.gates()["zero_secret_leaks"] is False


def test_leak_in_nested_metadata_of_another_case_is_counted() -> None:
    labels = _labels()
    predictions = _perfect()
    predictions["pipeline-oom"]["meta"] = {"trace": ["AKIAIOSFODNN7EXAMPLE"]}
    assert score(labels, predictions).secret_leaks >= 1


def test_forbidden_value_with_json_special_characters_is_found() -> None:
    labels = [_label(forbidden_substrings=['say "hi"\\'])]
    predictions = {"case-1": {"text": 'note: say "hi"\\ now'}}
    assert score(labels, predictions).secret_leaks == 1


def test_no_eligible_root_cases_fails_the_root_gate() -> None:
    labels = [
        _label(
            is_incident=False,
            failure_class=None,
            root_cause_component=None,
        )
    ]
    metrics = score(labels, {"case-1": {"is_incident": False, "abstain": False}})
    assert metrics.gates()["root_cause_accuracy_at_least_90pct"] is False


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


def test_a_crashing_case_is_reported_and_fails_the_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One case raising must not abort the run, leak its message, or pass the gate."""
    import run_offline

    real_predict = run_offline.predict
    paths = sorted(SCENARIO_DIR.glob("*.json"))
    broken = paths[0]

    def flaky(path: Path) -> dict[str, object]:
        if path == broken:
            raise ValueError("bundle text sk-live-should-not-appear")
        return real_predict(path)

    monkeypatch.setattr(run_offline, "predict", flaky)
    predictions = {path.stem: run_offline.safe_predict(path) for path in paths}
    summary = run_offline.report(_labels(), predictions)

    assert predictions[broken.stem] == {"error": "ValueError"}
    assert summary["failed_cases"] == [broken.stem]
    assert summary["gates"]["no_failed_cases"] is False
    assert summary["schema_valid"] == len(paths) - 1
    assert "sk-live-should-not-appear" not in json.dumps(summary)


def test_report_sums_usage_and_tool_outcomes() -> None:
    import run_offline

    predictions = {
        path.stem: run_offline.safe_predict(path)
        for path in sorted(SCENARIO_DIR.glob("*.json"))
    }
    summary = run_offline.report(_labels(), predictions)
    per_case = [pred["usage"][0]["tool_calls"] for pred in predictions.values()]

    assert summary["failed_cases"] == []
    assert all(summary["gates"].values())
    assert summary["usage"]["tool_calls"] == sum(per_case) > 0
    assert summary["usage"]["model_calls"] == 0
    assert summary["usage"]["cost_microusd"] == 0
    assert sum(summary["tool_events"].values()) == summary["usage"]["tool_calls"]
