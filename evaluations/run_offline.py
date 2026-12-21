"""Run the offline investigation over the held-out scenarios and score it.

Usage: python3 evaluations/run_offline.py [PREDICTIONS_OUT.json]

Deterministic: a fixed clock and the playbook registry. No model or network calls.
Labels are read here, after investigation, and never passed to the investigator.

A case that raises is recorded as a failure (exception type only, never its message,
which could echo bundle content) and scored as wrong; the run continues. The report
adds summed usage, tool-event outcomes and a no-failures gate. Exit status is 1 when
any gate fails.
"""

import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from causivern_agent.investigation import investigate
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
from causivern_contracts.models import ApprovalPackage, RunTrace, Usage
from generate import LABEL_FILE, SCENARIO_DIR
from score import score

FIXED_CLOCK = datetime(2026, 12, 18, 7, 0, tzinfo=UTC)


def predict(path: Path) -> dict[str, object]:
    adapter = BundleAdapter.from_json(path.read_bytes())
    run_id = uuid5(NAMESPACE_URL, f"causivern:eval:{path.stem}")
    started = perf_counter()
    result = investigate(adapter, redact, run_id=run_id, clock=lambda: FIXED_CLOCK)
    elapsed = (perf_counter() - started) * 1000
    package = result.package
    ApprovalPackage.model_validate_json(package.model_dump_json())
    trace = RunTrace.model_validate_json(result.trace.model_dump_json())
    classification = package.classification
    diagnosis = package.diagnosis
    if classification is None:
        is_incident = None
    else:
        is_incident = classification.outcome != "false_alarm"
    root = diagnosis.root_cause_location if diagnosis and diagnosis.root_cause else None
    # Abstention means an incident whose root cause is undetermined.
    abstain = bool(is_incident) and root is None
    claims = []
    if classification:
        claims.append(classification.evidence_ids)
    if diagnosis:
        claims.extend(
            claim.evidence_ids
            for claim in (diagnosis.symptom, *diagnosis.causal_claims)
        )
        if diagnosis.root_cause:
            claims.append(diagnosis.root_cause.evidence_ids)
    retrieved = {item.id for item in package.evidence}
    return {
        "is_incident": is_incident,
        "failure_class": classification.failure_class.value if classification else None,
        "root_cause_component": root,
        "abstain": abstain,
        "text": package.model_dump_json(),
        "trace": result.trace.model_dump_json(),
        "schema_valid": True,
        "claims": len(claims),
        "cited_claims": sum(bool(ids) and set(ids) <= retrieved for ids in claims),
        "latency_ms": elapsed,
        "usage": [item.model_dump(mode="json") for item in trace.usage],
        "tool_events": dict(Counter(event.status for event in trace.tool_events)),
    }


def safe_predict(path: Path) -> dict[str, object]:
    try:
        return predict(path)
    except Exception as error:  # noqa: BLE001 - one bad case must not hide the rest
        return {"error": type(error).__name__}


def report(
    labels: list[dict[str, Any]], predictions: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    metrics = score(labels, predictions)
    done = [pred for pred in predictions.values() if "error" not in pred]
    failed = sorted(
        case
        for case in {label["id"] for label in labels} | set(predictions)
        if "error" in predictions.get(case, {"error": "missing"})
    )
    latencies = [cast(float, pred["latency_ms"]) for pred in done]
    usage = [Usage.model_validate(item) for pred in done for item in pred["usage"]]
    tool_events: Counter[str] = Counter()
    for pred in done:
        tool_events.update(pred["tool_events"])
    return {
        **metrics.__dict__,
        "gates": {**metrics.gates(), "no_failed_cases": not failed},
        "failed_cases": failed,
        "schema_valid": sum(pred["schema_valid"] is True for pred in done),
        "claims": sum(cast(int, pred["claims"]) for pred in done),
        "cited_claims": sum(cast(int, pred["cited_claims"]) for pred in done),
        "median_latency_ms": median(latencies) if latencies else None,
        "max_latency_ms": max(latencies) if latencies else None,
        "usage": {
            "model_calls": sum(item.model_calls for item in usage),
            "tool_calls": sum(item.tool_calls for item in usage),
            "input_tokens": sum(item.input_tokens or 0 for item in usage),
            "output_tokens": sum(item.output_tokens or 0 for item in usage),
            "cost_microusd": sum(item.cost_microusd or 0 for item in usage),
            "models": sorted({f"{item.provider}/{item.model}" for item in usage}),
        },
        "tool_events": dict(sorted(tool_events.items())),
    }


def main(argv: list[str]) -> None:
    labels = json.loads(LABEL_FILE.read_text())
    predictions = {
        path.stem: safe_predict(path) for path in sorted(SCENARIO_DIR.glob("*.json"))
    }
    if len(argv) > 1:
        Path(argv[1]).write_text(json.dumps(predictions, indent=2) + "\n")
    summary = report(labels, predictions)
    print(json.dumps(summary, indent=2))
    for label in labels:
        pred = predictions.get(label["id"], {"error": "missing"})
        if "error" in pred:
            print(f"ERR {label['id']}: {pred['error']}")
            continue
        ok = (
            pred["is_incident"] == label["is_incident"]
            and pred["root_cause_component"] == label["root_cause_component"]
            and pred["abstain"] == label["abstain"]
            and (
                not label["is_incident"]
                or label["abstain"]
                or pred["failure_class"] == label["failure_class"]
            )
        )
        print(
            f"{'ok ' if ok else 'BAD'} {label['id']}: class={pred['failure_class']} expected_class={label['failure_class']} root={pred['root_cause_component']} abstain={pred['abstain']}"
        )

    if not all(summary["gates"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv)
