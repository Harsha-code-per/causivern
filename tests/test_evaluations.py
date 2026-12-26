"""Held-out scenario set: coverage, label isolation, drift and scorer behavior."""

import hashlib
import json
from pathlib import Path
from typing import Any

import fix_scoring
import pytest
import run_guards
from causivern_connectors.bundles import BundleAdapter
from fix_scoring import (
    INCIDENT_CRITERIA,
    count_changed_lines,
    evaluate_fix_predictions,
    load_expected_fixes,
    load_ratings,
    score_fix_case,
    serialize_recommendations,
    validate_expected_fixes,
    validate_ratings,
)
from generate import LABEL_FILE, SCENARIO_DIR, build
from score import score

ROOT = Path(__file__).resolve().parents[1]
UNSEEN_DIR = ROOT / "evaluations" / "unseen"
EXPECTED_FIX_FILE = ROOT / "evaluations" / "unseen-expected-fixes.json"
RATINGS_FILE = ROOT / "evaluations" / "unseen-fix-ratings.json"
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

    real_predict = run_offline.predict_async
    paths = sorted(SCENARIO_DIR.glob("*.json"))
    broken = paths[0]

    async def flaky(path: Path, pool: object = None, **kwargs) -> dict[str, object]:
        if path == broken:
            raise ValueError("bundle text sk-live-should-not-appear")
        return await real_predict(path, **kwargs)

    monkeypatch.setattr(run_offline, "predict_async", flaky)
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


class _FakePool:
    """Credential-free stand-in for ModelPool: quotes the first offered record."""

    def __init__(self, *, unavailable: bool = False) -> None:
        self.unavailable = unavailable
        self.data_kinds: list[str] = []

    async def complete(self, messages, output, budget, **kwargs):  # type: ignore[no-untyped-def]
        from causivern_agent.model_gateway import Completion
        from causivern_agent.model_pool import PoolUnavailable
        from causivern_contracts.models import Usage
        from reasoning_fakes import answer

        self.data_kinds.append(kwargs["data_kind"])
        if self.unavailable:
            raise PoolUnavailable("no free route")
        budget.reserve(10)
        usage = Usage(
            provider="fixture",
            model="fake-pool-v1",
            prompt_version=kwargs["prompt_version"],
            input_tokens=7,
            output_tokens=3,
            model_calls=1,
            tool_calls=0,
            cost_microusd=0,
            elapsed_ms=0,
        )
        budget.usage.append(usage)
        value = output.model_validate(answer(messages[0].content))
        return Completion(value, usage)


def test_live_mode_reports_model_usage_and_cited_summaries() -> None:
    """The model step runs on synthetic data only, and its usage is counted."""
    import asyncio

    import run_offline

    pool = _FakePool()
    paths = sorted(SCENARIO_DIR.glob("*.json"))
    predictions = asyncio.run(run_offline.predict_all(paths, pool))  # type: ignore[arg-type]
    summary = run_offline.report(_labels(), predictions)

    assert pool.data_kinds == ["synthetic"] * 6
    assert summary["failed_cases"] == []
    assert summary["usage"]["model_calls"] == len(pool.data_kinds) > 0
    assert summary["usage"]["input_tokens"] == 7 * len(pool.data_kinds)
    assert "fixture/fake-pool-v1" in summary["usage"]["models"]
    assert summary["model_summaries_cited"] == 1
    assert summary["model_stopped"] == {}
    assert summary["root_cause_accuracy"] >= 0.9


def test_unavailable_pool_is_reported_not_crashed() -> None:
    import asyncio

    import run_offline

    paths = sorted(SCENARIO_DIR.glob("*.json"))
    pool = _FakePool(unavailable=True)
    predictions = asyncio.run(run_offline.predict_all(paths, pool))  # type: ignore[arg-type]
    summary = run_offline.report(_labels(), predictions)

    assert summary["failed_cases"] == []
    assert summary["model_stopped"] == {"pool_unavailable": len(pool.data_kinds)}
    assert summary["model_summaries_cited"] == 0


def test_live_mode_requires_explicit_opt_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import run_offline

    monkeypatch.delenv("CAUSIVERN_LIVE_SMOKE", raising=False)
    with pytest.raises(SystemExit, match="CAUSIVERN_LIVE_SMOKE"):
        run_offline.main(["--live", str(tmp_path / "pool.json")])


def test_report_rejects_extra_scenarios_and_preserves_unknown_model_usage():
    import asyncio

    import run_offline

    pool = _FakePool()
    predictions = asyncio.run(
        run_offline.predict_all(sorted(SCENARIO_DIR.glob("*.json")), pool)
    )
    first = "pipeline-oom"
    predictions[first]["usage"][-1]["input_tokens"] = None
    report = run_offline.report(_labels(), predictions)
    assert report["usage"]["input_tokens"] is None
    predictions["unexpected"] = predictions[first]
    assert (
        run_offline.report(_labels(), predictions)["gates"]["scenario_coverage"]
        is False
    )


def test_live_smoke_rejects_modified_bundle_and_wrong_key_env(tmp_path):
    import run_offline
    from causivern_agent.model_config import Provider
    from causivern_agent.model_pool import PoolAccount, PoolConfig, PoolModel

    path = tmp_path / "pipeline-oom.json"
    path.write_bytes((SCENARIO_DIR / "pipeline-oom.json").read_bytes() + b" ")
    pool = _FakePool()
    assert run_offline.safe_predict(path, pool)["error"] == "ValueError"
    assert pool.data_kinds == []
    config = PoolConfig(
        accounts=(
            PoolAccount(
                provider=Provider.GROQ,
                key_env="CAUSIVERN_VAULT_KEY",
                free_access_confirmed=True,
                calls_per_minute=1,
                daily_calls=1,
                daily_tokens=10000,
                models=(
                    PoolModel(
                        model="openai/gpt-oss-20b",
                        tier="fast",
                        context_tokens=8192,
                        max_output_tokens=256,
                    ),
                ),
            ),
        )
    )
    with pytest.raises(ValueError, match="built-in provider credential"):
        run_offline.live_pool(config)


def test_failed_prediction_retains_committed_usage(monkeypatch):
    import run_offline

    original = run_offline.predict_async

    async def fail_after_run(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(run_offline, "predict_async", fail_after_run)
    pool = _FakePool()
    failed = run_offline.safe_predict(SCENARIO_DIR / "pipeline-oom.json", pool)
    assert failed["error"] == "RuntimeError"
    assert sum(item["model_calls"] for item in failed["usage"]) == 6
    assert failed["usage_incomplete"] is False


def _expected_fix(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "no_patch": False,
        "allowed_actions": ["configuration"],
        "accepted_targets": ["config/pipeline.yaml"],
        "must_change": [["timeout"], ["30", "restore"]],
    }
    return {**base, **overrides}


def _no_patch_expected() -> dict[str, Any]:
    return {
        "no_patch": True,
        "allowed_actions": [],
        "accepted_targets": [],
        "must_change": [],
    }


def _good_fix(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "action": "configuration",
        "status": "proposed",
        "description": "Restore timeout to 30 in the pipeline config.",
        "location": "config/pipeline.yaml",
        "proposed_patch": (
            "--- a/config/pipeline.yaml\n"
            "+++ b/config/pipeline.yaml\n"
            "@@ -1,1 +1,1 @@\n"
            "-timeout: 5\n"
            "+timeout: 30"
        ),
        "justification": "Smallest configuration change restoring the prior timeout.",
        "patch_check": {
            "status": "supported",
            "notes": ["Context line matched retrieved evidence."],
        },
        "risks": ["Requests may wait longer for a failing upstream."],
        "impacted_components": ["orders-extract"],
        "validation": ["Run one bounded query and confirm it completes."],
        "rollback": ["Set timeout back to 5."],
        "evidence_ids": ["ev-1"],
    }
    return {**base, **overrides}


def _bad_fix() -> dict[str, Any]:
    return {
        "action": "code",
        "status": "proposed",
        "description": "Increase memory in an unrelated worker.",
        "location": "src/unrelated.py",
        "proposed_patch": "--- a/src/unrelated.py\n+++ b/src/unrelated.py\n+memory: 8Gi",
        "justification": "",
        "patch_check": {"status": "unsupported", "notes": ["Invented line."]},
        "risks": [],
        "validation": [],
        "rollback": [],
        "evidence_ids": [],
    }


def test_expected_fix_file_covers_unseen_set_and_preserves_labels() -> None:
    expected = load_expected_fixes(EXPECTED_FIX_FILE)
    unseen = sorted(UNSEEN_DIR.glob("*.json"))
    assert set(expected) == {path.stem for path in unseen}
    assert len(expected) == 18
    assert {case_id for case_id, item in expected.items() if item["no_patch"]} == {
        "false_alarm-1",
        "false_alarm-2",
    }
    for path in unseen:
        label = json.loads(path.read_text())["label"]
        assert set(label) == {
            "root_cause_component",
            "acceptable_components",
            "root_cause",
            "failure_class",
            "is_incident",
        }
        assert label["is_incident"] is (not expected[path.stem]["no_patch"])
    ratings = json.loads(RATINGS_FILE.read_text())
    validate_ratings(ratings, expected)  # a person fills this file in later


def test_expected_fix_file_is_not_referenced_by_product_code() -> None:
    needles = ("unseen-expected-fixes", "unseen_expected_fixes")
    skipped = {
        "node_modules",
        ".next",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
    for folder in ("apps", "packages"):
        for path in (ROOT / folder).rglob("*"):
            if not path.is_file() or skipped & set(path.parts):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for needle in needles:
                assert needle not in text, f"{path} refers to {needle}"


def test_perfect_fix_scores_one_and_counts_only_changed_lines() -> None:
    result = score_fix_case(
        "case-1",
        _expected_fix(),
        {"recommendations": [_good_fix()]},
    )
    assert result["fix_score"] == 1.0
    assert all(result[key] for key in INCIDENT_CRITERIA)
    assert result["has_patch"] is True
    assert result["patch_check_status"] == "supported"
    assert result["changed_lines"] == 2
    assert count_changed_lines("--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n") == 2


def test_deliberately_wrong_fix_scores_badly_and_reports_misses() -> None:
    expected = {"case-1": _expected_fix()}
    result = score_fix_case(
        "case-1", expected["case-1"], {"recommendations": [_bad_fix()]}
    )
    assert result["fix_score"] == 0.0
    assert result["changed_lines"] == 1
    report = evaluate_fix_predictions(
        expected, {"case-1": {"recommendations": [_bad_fix()]}}
    )
    assert report["incident_metrics"]["mean_fix_score"] == 0.0
    assert report["misses"] == [
        {
            "id": "case-1",
            "kind": "incident",
            "fix_score": 0.0,
            "failed": list(INCIDENT_CRITERIA),
            "action": "code",
            "location": "src/unrelated.py",
            "has_patch": True,
            "patch_check_status": "unsupported",
            "changed_lines": 1,
        }
    ]
    good = evaluate_fix_predictions(
        expected, {"case-1": {"recommendations": [_good_fix()]}}
    )
    assert good["misses"] == []
    assert good["incident_metrics"]["mean_fix_score"] == 1.0


def test_a_longer_name_that_contains_the_target_is_another_target() -> None:
    expected = {**_expected_fix(), "accepted_targets": ["telemetry_raw"]}
    for location, right in (
        ("datasets/telemetry_raw", True),
        ("datasets/telemetry_raw_backup", False),
        ("other-telemetry_raw", False),
    ):
        fix = _good_fix(location=location)
        result = score_fix_case("case-1", expected, {"recommendations": [fix]})
        assert result["right_target"] is right, location


def test_a_removed_line_does_not_count_as_the_required_change() -> None:
    expected = {**_expected_fix(), "must_change": [["sandbox"]]}
    for patch, right in (
        ("-key: sandbox\n+key: prod\n", False),
        ("-key: prod\n+key: sandbox\n", True),
    ):
        fix = _good_fix(
            description="Swap the key.", justification="Small.", proposed_patch=patch
        )
        result = score_fix_case("case-1", expected, {"recommendations": [fix]})
        assert result["right_change"] is right, patch


def test_malformed_predictions_are_missing_and_earn_no_credit() -> None:
    expected = load_expected_fixes(EXPECTED_FIX_FILE)["false_alarm-1"]
    for bad in ("text", {}, {"recommendations": "none"}, {"recommendations": ["x"]}):
        case = score_fix_case("false_alarm-1", expected, bad)
        assert case["missing"] and case["fix_score"] == 0.0
    empty = score_fix_case("false_alarm-1", expected, {"recommendations": []})
    assert empty["fix_score"] == 1.0


def test_file_names_in_headers_are_not_the_change_and_backups_are_not_the_file() -> (
    None
):
    fix = _good_fix() | {
        "description": "Change it",
        "justification": "",
        "proposed_patch": "--- a/x/special_name.yaml\n+++ b/x/special_name.yaml\n@@ -1 +1 @@\n-old\n+new",
    }
    text = fix_scoring._change_text(fix)
    assert "new" in text and "special_name" not in text
    matches = fix_scoring._target_matches
    targets = ["models/orders.sql", "orders"]
    assert matches(targets, "dbt/models/orders.sql")
    assert not matches(targets, "dbt/models/orders.sql.bak")
    assert matches(["telemetry_raw"], "project.telemetry_raw.events")


def test_a_removed_sql_comment_counts_as_a_changed_line() -> None:
    patch = "--- a/x.sql\n+++ b/x.sql\n@@ -1,2 +1 @@\n--- one row per order\n select 1"
    assert count_changed_lines(patch) == 1


def test_a_yaml_list_snippet_has_no_changed_lines() -> None:
    assert count_changed_lines("args:\n- --batch\n- --retry\n") == 0


def test_ratings_only_apply_to_the_run_that_was_rated(tmp_path: Path) -> None:
    expected = {"case-1": _expected_fix()}
    path = tmp_path / "ratings.json"
    entry = {"rating": "partly", "reason": "Misses the rollback."}
    path.write_text(
        json.dumps({"rater": "b", "run": "one.json", "ratings": {"case-1": entry}})
    )
    assert load_ratings(path, expected, "one.json")["ratings"] == {"case-1": entry}
    assert load_ratings(path, expected, "two.json")["ratings"] == {}
    assert load_ratings(path, expected, None)["ratings"] == {}


def test_the_original_unseen_incidents_and_labels_are_unchanged() -> None:
    digest = hashlib.sha256()
    for path in sorted(UNSEEN_DIR.glob("*.json")):
        digest.update(path.name.encode() + path.read_bytes())
    assert (
        digest.hexdigest()
        == "3dc71c6c93c2764facada81885c1f49945fc93b81cc8160bf73411c03aae976f"
    )


def test_missing_prediction_is_reported_as_a_miss() -> None:
    expected = {"case-1": _expected_fix()}
    report = evaluate_fix_predictions(expected, {})
    assert report["missing_cases"] == ["case-1"]
    assert report["incident_metrics"]["mean_fix_score"] == 0.0
    assert report["misses"][0]["failed"] == list(INCIDENT_CRITERIA)


def test_patch_check_result_is_scored_and_reported_per_case() -> None:
    with_patch = score_fix_case(
        "case-1",
        _expected_fix(),
        {"recommendations": [_good_fix(patch_check=None)]},
    )
    assert with_patch["patch_check_status"] == "missing"
    assert with_patch["patch_check_ok"] is False
    assert with_patch["fix_score"] < 1.0

    no_patch = _good_fix(proposed_patch=None, patch_check={"status": "not_checked"})
    checked = score_fix_case("case-1", _expected_fix(), {"recommendations": [no_patch]})
    assert checked["has_patch"] is False
    assert checked["patch_check_status"] == "not_checked"
    assert checked["patch_check_ok"] is True
    assert checked["changed_lines"] == 0
    assert checked["fix_score"] == 1.0


def test_false_alarms_are_reported_separately_and_need_no_patch() -> None:
    expected = {
        "case-1": _expected_fix(),
        "false_alarm-1": _no_patch_expected(),
        "false_alarm-2": _no_patch_expected(),
    }
    predictions = {
        "case-1": {"recommendations": [_good_fix()]},
        "false_alarm-1": {"recommendations": []},
        "false_alarm-2": {"recommendations": [_good_fix()]},
    }
    report = evaluate_fix_predictions(expected, predictions)
    assert report["sample_size"] == 3
    assert report["incident_cases"] == 1
    assert report["false_alarm_cases"] == 2
    assert report["incident_metrics"]["mean_fix_score"] == 1.0
    assert report["false_alarms"]["sample_size"] == 2
    assert report["false_alarms"]["no_patch_correct"] == 1
    assert report["false_alarms"]["rate"] == 0.5
    assert report["false_alarms"]["misses"] == [
        {
            "id": "false_alarm-2",
            "kind": "false_alarm",
            "fix_score": 0.0,
            "failed": ["proposed_patch"],
        }
    ]
    assert "false_alarm-1" not in {miss["id"] for miss in report["misses"]}
    assert {case["id"] for case in report["cases"] if case["false_alarm"]} == {
        "false_alarm-1",
        "false_alarm-2",
    }

    missing = evaluate_fix_predictions(expected, {"case-1": predictions["case-1"]})
    assert missing["missing_cases"] == ["false_alarm-1", "false_alarm-2"]
    assert missing["false_alarms"]["misses"] == [
        {
            "id": "false_alarm-1",
            "kind": "false_alarm",
            "fix_score": 0.0,
            "failed": ["missing_prediction"],
        },
        {
            "id": "false_alarm-2",
            "kind": "false_alarm",
            "fix_score": 0.0,
            "failed": ["missing_prediction"],
        },
    ]


def test_human_ratings_report_rater_reasons_and_unrated_cases() -> None:
    expected = {
        "case-1": _expected_fix(),
        "case-2": _expected_fix(),
        "false_alarm-1": _no_patch_expected(),
    }
    predictions = {
        "case-1": {"recommendations": [_good_fix()]},
        "case-2": {"recommendations": [_bad_fix()]},
        "false_alarm-1": {"recommendations": []},
    }
    pending = evaluate_fix_predictions(expected, predictions)
    assert pending["human_ratings"]["status"] == "pending"
    assert pending["human_ratings"]["rater"] is None
    assert pending["human_ratings"]["sample_size"] == 2
    assert pending["human_ratings"]["unrated_cases"] == ["case-1", "case-2"]

    partial = evaluate_fix_predictions(
        expected,
        predictions,
        {
            "rater": "reviewer-b",
            "run": "fix-live.json",
            "ratings": {
                "case-1": {
                    "rating": "would fix it",
                    "reason": "Restores the prior timeout with one safe line.",
                }
            },
        },
    )
    assert partial["human_ratings"]["status"] == "partial"
    assert partial["human_ratings"]["rater"] == "reviewer-b"
    assert partial["human_ratings"]["unrated_cases"] == ["case-2"]
    assert partial["human_ratings"]["entries"] == [
        {
            "id": "case-1",
            "rating": "would fix it",
            "reason": "Restores the prior timeout with one safe line.",
        }
    ]

    recorded = evaluate_fix_predictions(
        expected,
        predictions,
        {
            "rater": "reviewer-b",
            "run": "fix-live.json",
            "ratings": {
                "case-1": {
                    "rating": "would fix it",
                    "reason": "Restores the prior timeout with one safe line.",
                },
                "case-2": {
                    "rating": "would not",
                    "reason": "Touches an unrelated module and explains nothing.",
                },
            },
        },
    )
    assert recorded["human_ratings"]["status"] == "recorded"
    assert recorded["human_ratings"]["counts"] == {
        "would fix it": 1,
        "partly": 0,
        "would not": 1,
    }
    assert recorded["human_ratings"]["unrated_cases"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"schema_version": 2, "cases": {"case-1": _expected_fix()}},
        {"cases": {}},
        {"cases": {"case-1": {**_expected_fix(), "allowed_actions": []}}},
        {"cases": {"case-1": {**_expected_fix(), "must_change": []}}},
        {"cases": {"case-1": {**_expected_fix(), "allowed_actions": ["magic"]}}},
        {
            "cases": {
                "case-1": {
                    **_no_patch_expected(),
                    "allowed_actions": ["configuration"],
                }
            }
        },
        {"cases": {"case-1": {**_expected_fix(), "no_patch": "false"}}},
        {"cases": {"case-1": {"no_patch": False}}},
    ],
)
def test_malformed_expected_fixes_are_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises((TypeError, ValueError)):
        validate_expected_fixes(payload)


@pytest.mark.parametrize(
    "ratings",
    [
        {
            "rater": "reviewer-b",
            "ratings": {"unknown": {"rating": "partly", "reason": "x"}},
        },
        {
            "rater": "reviewer-b",
            "ratings": {"false_alarm-1": {"rating": "partly", "reason": "x"}},
        },
        {
            "rater": "reviewer-b",
            "ratings": {"case-1": {"rating": "great", "reason": "x"}},
        },
        {
            "rater": "reviewer-b",
            "ratings": {"case-1": {"rating": "partly", "reason": " "}},
        },
        {
            "rater": "reviewer-b",
            "ratings": {"case-1": {"rating": "partly", "reason": "a\nb"}},
        },
        {"rater": None, "ratings": {"case-1": {"rating": "partly", "reason": "x"}}},
        {"rater": " ", "ratings": {}},
        {"rater": "b", "ratings": {"case-1": {"rating": "partly", "reason": "x"}}},
        {"rater": "b", "run": " ", "ratings": {}},
    ],
)
def test_malformed_ratings_are_rejected(ratings: dict[str, Any]) -> None:
    expected = {"case-1": _expected_fix(), "false_alarm-1": _no_patch_expected()}
    with pytest.raises((TypeError, ValueError)):
        validate_ratings(ratings, expected)


def test_recommendations_serialize_as_json_safe_rows() -> None:
    class FakeRecommendation:
        def model_dump(self, *, mode: str) -> dict[str, Any]:
            assert mode == "json"
            return {**_good_fix(), "nested": {"kept": True}}

    rows = serialize_recommendations([FakeRecommendation(), _good_fix()])
    assert rows == [{**_good_fix(), "nested": {"kept": True}}, _good_fix()]
    assert json.loads(json.dumps(rows)) == rows
    with pytest.raises(TypeError):
        serialize_recommendations(["not a recommendation"])


def test_recorded_fix_baseline_saves_recommendations_and_report_fields() -> None:
    baseline = json.loads(
        (ROOT / "evaluations" / "unseen-runs" / "fix-baseline-offline.json").read_text()
    )
    assert baseline["summary"]["mode"] == "offline"
    fix = baseline["summary"]["fix_scoring"]
    assert fix["sample_size"] == 18
    assert fix["incident_cases"] == 16
    assert fix["false_alarm_cases"] == 2
    assert fix["missing_cases"] == []
    assert len(fix["incident_metrics"]["misses"]) == 16
    assert fix["false_alarms"]["no_patch_correct"] == 2
    assert fix["false_alarms"]["misses"] == []
    assert fix["human_ratings"]["status"] == "pending"
    assert fix["human_ratings"]["rater"] is None
    assert all("recommendations" in row for row in baseline["cases"])
    assert all("fix" in row for row in baseline["cases"])
    assert {row["id"] for row in baseline["cases"]} == set(
        load_expected_fixes(EXPECTED_FIX_FILE)
    )


def test_a_guard_that_cannot_judge_a_harmless_edit_counts_as_a_miss(
    tmp_path: Path,
) -> None:
    """A deploy job stops on "cannot be judged", so it may not count as let through."""
    guard = {
        "status": "proven",
        "title": "Keep the memory limit",
        "rule": {
            "kind": "limit",
            "place": "job",
            "field": "memory_mb",
            "minimum": "4096",
        },
        "checks": [
            {"version": "before_change", "result": "passes"},
            {"version": "bad_version", "result": "blocked"},
            {"version": "proposed_fix", "result": "passes"},
        ],
        "evidence_ids": ["40c831ee-9d9e-5c73-b933-724f4cad7b01"],
    }
    versions = [
        {"expect": "block", "text": "memory_mb: 512", "why": "too low"},
        {"expect": "pass", "text": "memory_mb: 8192", "why": "higher"},
        {"expect": "pass", "text": "cpu: 2", "why": "says nothing about memory"},
    ]
    (tmp_path / "a-1.json").write_text(json.dumps({"versions": versions}))
    report = run_guards.score(
        [{"id": "a-1", "expected": ["pipeline", "job"], "guard": guard}], tmp_path
    )
    assert report["altered_failures_stopped"] == [1, 1]
    assert report["harmless_edits_let_through"] == [1, 2]
    assert [miss["got"] for miss in report["cases"][0]["misses"]] == ["not_shown"]
