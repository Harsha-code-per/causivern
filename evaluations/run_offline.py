"""Run the offline investigation over the held-out scenarios and score it.

Usage: python3 evaluations/run_offline.py [PREDICTIONS_OUT.json]

Deterministic: a fixed clock and the playbook registry. No model or network calls.
Labels are read here, after investigation, and never passed to the investigator.
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from causivern_agent.investigation import investigate
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
from generate import LABEL_FILE, SCENARIO_DIR
from score import score

FIXED_CLOCK = datetime(2026, 12, 18, 7, 0, tzinfo=UTC)


def predict(path: Path) -> dict[str, object]:
    adapter = BundleAdapter.from_json(path.read_bytes())
    run_id = uuid5(NAMESPACE_URL, f"causivern:eval:{path.stem}")
    result = investigate(adapter, redact, run_id=run_id, clock=lambda: FIXED_CLOCK)
    package = result.package
    classification = package.classification
    diagnosis = package.diagnosis
    if classification is None:
        is_incident = None
    else:
        is_incident = classification.outcome != "false_alarm"
    root = diagnosis.root_cause_location if diagnosis and diagnosis.root_cause else None
    # Abstention means an incident whose root cause is undetermined.
    abstain = bool(is_incident) and root is None
    return {
        "is_incident": is_incident,
        "failure_class": classification.failure_class.value if classification else None,
        "root_cause_component": root,
        "abstain": abstain,
        "text": package.model_dump_json(),
    }


def main(argv: list[str]) -> None:
    labels = json.loads(LABEL_FILE.read_text())
    predictions = {
        path.stem: predict(path) for path in sorted(SCENARIO_DIR.glob("*.json"))
    }
    if len(argv) > 1:
        Path(argv[1]).write_text(json.dumps(predictions, indent=2) + "\n")
    metrics = score(labels, predictions)
    print(json.dumps({**metrics.__dict__, "gates": metrics.gates()}, indent=2))
    for label in labels:
        pred = predictions[label["id"]]
        ok = (
            pred["is_incident"] == label["is_incident"]
            and pred["root_cause_component"] == label["root_cause_component"]
            and pred["abstain"] == label["abstain"]
        )
        print(
            f"{'ok ' if ok else 'BAD'} {label['id']}: class={pred['failure_class']} root={pred['root_cause_component']} abstain={pred['abstain']}"
        )


if __name__ == "__main__":
    main(sys.argv)
