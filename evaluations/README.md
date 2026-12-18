# Held-out evaluation set (#14)

Fifteen synthetic incident bundles cover the nine official failure classes, two false alarms, one unseen class (expected `unknown`), one ambiguous case (expected abstention), one prompt-injection case and one secret-leak case.

- `scenarios/*.json`: v1 incident bundles. They contain no labels.
- `labels/held_out.json`: evaluator-only expected outcomes. Product code under `apps/` and `packages/` must never read this folder (tested).
- `generate.py`: source of truth for both folders. Edit it, then run `python3 evaluations/generate.py`. Tests fail on drift.
- `score.py`: `python3 evaluations/score.py labels/held_out.json PREDICTIONS.json` prints accuracy, secret leaks and gate status. Missing predictions count as wrong.

Offline mode only. The live benchmark, latency and usage reporting, and citation integrity need the orchestrator (#9) and are not covered by this change. Metric gates: root-cause accuracy >= 90% and zero secret leaks.
