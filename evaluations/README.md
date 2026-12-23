# Evaluation

- `unseen/`: 18 incidents that another model wrote from the problem statement (`author_unseen.py`). `run_unseen.py` scores them with the playbooks only, or with free models using `--live`. Results are in `unseen-runs/` and `unseen-results-live.json`, and the [evaluation report](../docs/evaluation-report.md) explains them.
- `dataset/`: our own 15-case regression set, described below.

## Regression set (#14)

Fifteen synthetic incident bundles cover the nine official failure classes, two false alarms, one unseen class (expected `unknown`), one ambiguous case (expected abstention), one prompt-injection case and one secret-leak case.

- `dataset/scenarios/*.json`: v1 incident bundles. They contain no labels.
- `dataset/labels/held_out.json`: evaluator-only expected outcomes. Product code under `apps/` and `packages/` must never read this folder (tested).
- `generate.py`: source of truth for the dataset. Run it from the repository root with `python3 evaluations/generate.py`. Generation is exclusive: a lock file prevents concurrent runs, and the dataset is published by replacing the whole directory, so obsolete scenarios are removed. Tests fail on drift.
- `score.py`: run from the repository root with `python3 evaluations/score.py evaluations/dataset/labels/held_out.json PREDICTIONS.json`. It validates labels, rejects empty sets, requires boolean flags, and scans every string in the prediction set for forbidden values.

- `run_offline.py`: runs the deterministic investigation pipeline over the scenarios and scores it. It is the offline gate that `tests/test_evaluations.py` runs. Besides accuracy it reports schema validity, claim citation integrity (claims whose evidence IDs were all retrieved), median and max latency, summed `Usage` from each run trace (model calls, tool calls, tokens, cost, models), tool-event outcomes by status, and `failed_cases`. A case that raises is recorded by exception type only, never its message, and scored as wrong; the remaining cases still run. The process exits 1 when any gate fails.

Metric gates: root-cause accuracy >= 90% over eligible cases, zero secret leaks across the whole prediction set, and no failed cases.

Cases run through `run_resumable_investigation`, the same orchestrator the API uses. Offline (the default, and what CI runs): fixed clock, no model or network calls. Live mode is opt-in and for confirmed free accounts only:

```bash
CAUSIVERN_LIVE_SMOKE=1 uv run python evaluations/run_offline.py --live POOL_CONFIG.json
```

Only the generator-verified synthetic scenario selected by --live-scenario (default pipeline-oom) also goes through the free ModelPool's `model_synthesis` step (`data_kind="synthetic"`, real clock and deadline). The report adds model calls, tokens and cost under `usage`, `model_summaries_cited` (summaries retained with at least one retrieved evidence ID; unsupported IDs are removed), and `model_stopped` (counts of `pool_unavailable`, `budget_exhausted` or gateway categories). Up to six model attempts are permitted per invocation; all other scenarios remain offline. Only built-in provider credential environment names are accepted. A model diagnosis replaces the playbook result only when its quotes are verified. If the model step stops, the package becomes `partial` and a false alarm is downgraded to `uncertain`, so live accuracy shows the cost of an unavailable or exhausted pool.
