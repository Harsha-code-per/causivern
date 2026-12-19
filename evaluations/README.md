# Held-out evaluation set (#14)

Fifteen synthetic incident bundles cover the nine official failure classes, two false alarms, one unseen class (expected `unknown`), one ambiguous case (expected abstention), one prompt-injection case and one secret-leak case.

- `dataset/scenarios/*.json`: v1 incident bundles. They contain no labels.
- `dataset/labels/held_out.json`: evaluator-only expected outcomes. Product code under `apps/` and `packages/` must never read this folder (tested).
- `generate.py`: source of truth for the dataset. Run it from the repository root with `python3 evaluations/generate.py`. Generation is exclusive: a lock file prevents concurrent runs, and the dataset is published by replacing the whole directory, so obsolete scenarios are removed. Tests fail on drift.
- `score.py`: run from the repository root with `python3 evaluations/score.py evaluations/dataset/labels/held_out.json PREDICTIONS.json`. It validates labels, rejects empty sets, requires boolean flags, and scans every string in the prediction set for forbidden values.

- `run_offline.py`: runs the deterministic investigation pipeline over the scenarios and scores it. It is the offline gate that `tests/test_evaluations.py` runs.

Offline mode only. The live benchmark, latency and usage reporting, and citation integrity need the orchestrator (#9) and are not covered by this change. Metric gates: root-cause accuracy >= 90% over eligible cases, and zero secret leaks across the whole prediction set.
