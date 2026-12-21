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
    """Credential-free stand-in for ModelPool: cites the first offered evidence ID."""

    def __init__(self, *, unavailable: bool = False) -> None:
        self.unavailable = unavailable
        self.data_kinds: list[str] = []

    async def complete(self, messages, output, budget, **kwargs):  # type: ignore[no-untyped-def]
        import re

        from causivern_agent.model_gateway import Completion
        from causivern_agent.model_pool import PoolUnavailable
        from causivern_contracts.models import Usage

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
        cited = re.findall(r"id=([0-9a-f-]{36})", messages[0].content)[:1]
        value = output.model_validate(
            {"summary": "Synthetic summary.", "cited_evidence_ids": cited}
        )
        return Completion(value, usage)


def test_live_mode_reports_model_usage_and_cited_summaries() -> None:
    """The model step runs on synthetic data only, and its usage is counted."""
    import asyncio

    import run_offline

    pool = _FakePool()
    paths = sorted(SCENARIO_DIR.glob("*.json"))
    predictions = asyncio.run(run_offline.predict_all(paths, pool))  # type: ignore[arg-type]
    summary = run_offline.report(_labels(), predictions)

    assert pool.data_kinds == ["synthetic"]
    assert summary["failed_cases"] == []
    assert summary["usage"]["model_calls"] == len(pool.data_kinds) > 0
    assert summary["usage"]["input_tokens"] == 7 * len(pool.data_kinds)
    assert "fixture/fake-pool-v1" in summary["usage"]["models"]
    assert summary["model_summaries_cited"] == len(pool.data_kinds)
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
    assert sum(item["model_calls"] for item in failed["usage"]) == 1
    assert failed["usage_incomplete"] is False
