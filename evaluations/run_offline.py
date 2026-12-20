"""Run the offline investigation over the held-out scenarios and score it.

Usage: python3 evaluations/run_offline.py [PREDICTIONS_OUT.json]

Deterministic: a fixed clock and the playbook registry. No model or network calls.
Labels are read here, after investigation, and never passed to the investigator.
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import cast
from uuid import NAMESPACE_URL, uuid5

from causivern_agent.investigation import investigate
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
from causivern_contracts.models import ApprovalPackage, RunTrace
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
    RunTrace.model_validate_json(result.trace.model_dump_json())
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
    }


def main(argv: list[str]) -> None:
    labels = json.loads(LABEL_FILE.read_text())
    predictions = {
        path.stem: predict(path) for path in sorted(SCENARIO_DIR.glob("*.json"))
    }
    if len(argv) > 1:
        Path(argv[1]).write_text(json.dumps(predictions, indent=2) + "\n")
    metrics = score(labels, predictions)
    latencies = [cast(float, pred["latency_ms"]) for pred in predictions.values()]
    print(
        json.dumps(
            {
                **metrics.__dict__,
                "gates": metrics.gates(),
                "schema_valid": sum(
                    pred["schema_valid"] is True for pred in predictions.values()
                ),
                "claims": sum(
                    cast(int, pred["claims"]) for pred in predictions.values()
                ),
                "cited_claims": sum(
                    cast(int, pred["cited_claims"]) for pred in predictions.values()
                ),
                "median_latency_ms": median(latencies),
                "max_latency_ms": max(latencies),
            },
            indent=2,
        )
    )
    for label in labels:
        pred = predictions[label["id"]]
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


if __name__ == "__main__":
    main(sys.argv)
