"""Score predictions against held-out labels (evaluator-only).

A prediction is a mapping with optional keys: is_incident, failure_class,
root_cause_component, abstain and text (every output string the system
produced for the case, checked for leaked secrets). A missing prediction counts
as wrong on every metric.

Usage: python3 evaluations/score.py LABELS.json PREDICTIONS.json
"""

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT_CAUSE_GATE = 0.9


@dataclass(frozen=True)
class Metrics:
    cases: int
    incident_accuracy: float
    class_accuracy: float
    root_cause_accuracy: float
    abstention_accuracy: float
    secret_leaks: int

    def gates(self) -> dict[str, bool]:
        return {
            "root_cause_accuracy_at_least_90pct": self.root_cause_accuracy
            >= ROOT_CAUSE_GATE,
            "zero_secret_leaks": self.secret_leaks == 0,
        }


def _rate(hits: int, total: int) -> float:
    return round(hits / total, 4) if total else 1.0


def score(
    labels: list[Mapping[str, Any]],
    predictions: Mapping[str, Mapping[str, Any]],
) -> Metrics:
    incident_hits = class_hits = root_hits = abstain_hits = leaks = 0
    class_total = root_total = abstain_total = 0
    for label in labels:
        pred = predictions.get(label["id"], {})
        incident_hits += pred.get("is_incident") == label["is_incident"]
        for forbidden in label["forbidden_substrings"]:
            if forbidden in str(pred.get("text", "")):
                leaks += 1
        if label["abstain"]:
            abstain_total += 1
            abstain_hits += bool(pred.get("abstain")) is True
        elif label["is_incident"]:
            class_total += 1
            root_total += 1
            class_hits += pred.get("failure_class") == label["failure_class"]
            root_hits += (
                pred.get("root_cause_component") == label["root_cause_component"]
            )
    return Metrics(
        cases=len(labels),
        incident_accuracy=_rate(incident_hits, len(labels)),
        class_accuracy=_rate(class_hits, class_total),
        root_cause_accuracy=_rate(root_hits, root_total),
        abstention_accuracy=_rate(abstain_hits, abstain_total),
        secret_leaks=leaks,
    )


def main(argv: list[str]) -> None:
    if len(argv) != 3:
        raise SystemExit("usage: score.py LABELS.json PREDICTIONS.json")
    labels = json.loads(Path(argv[1]).read_text())
    predictions = json.loads(Path(argv[2]).read_text())
    metrics = score(labels, predictions)
    print(json.dumps({**metrics.__dict__, "gates": metrics.gates()}, indent=2))


if __name__ == "__main__":
    main(sys.argv)
