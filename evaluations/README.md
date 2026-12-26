# Evaluation

- `unseen/`: 18 incidents that another model wrote from the problem statement (`author_unseen.py`). `run_unseen.py` scores them with the playbooks only, or with free models using `--live`. It saves each case's proposed recommendations and fix score alongside the cause metrics. Results are in `unseen-runs/`, and the [evaluation report](../docs/evaluation-report.md) explains them.
- `unseen-2/`: a second set, written after the guard code was frozen, by models that never investigate. `run_unseen.py --live --cases evaluations/unseen-2` runs it. See [Guards](#guards-134).
- `dataset/`: our own 15-case regression set, described below.

## Fix scoring on the unseen incidents (#118)

- `unseen-expected-fixes.json`: evaluator-only expected fixes for the 18 unseen cases. Each incident lists allowed actions, accepted targets/settings and `must_change` phrase groups; false alarms require `no_patch: true` with no fix. These were written from each incident and its existing label before inspecting the run output. The original labels under `unseen/` are unchanged. Product code under `apps/` and `packages/` must never read or mention this file (tested).
- `fix_scoring.py`: deterministic scorer. For each incident it checks the right action, right target, required change description, patch-check result, changed-line count, and presence of justification, risks, validation and rollback. False alarms are reported separately: the right answer is no proposed patch. It validates malformed expected-fix and rating files instead of scoring them.
- `unseen-fix-ratings.json`: human rating template. A person other than the #114 author fills it after #114 merges, rating every incident fix `would fix it`, `partly` or `would not`, each with a one-line reason:

```json
{
  "rater": "name or handle",
  "run": "confidence-rules-live.json",
  "ratings": {
    "api_dependency-1": {
      "rating": "would fix it",
      "reason": "One-line reason."
    }
  }
}
```

`run` names the results file that was rated, so an old rating never attaches to a new fix. After rating, run `uv run python evaluations/run_unseen.py --rescore evaluations/unseen-runs/FILE` to add the ratings to that file.

False alarms are not human-rated as fixes; their no-patch result is scored separately. The report shows the rater, rated and unrated case IDs, counts, and one-line reasons, and keeps `pending`/`partial` status visible instead of hiding gaps.
- `unseen-runs/fix-baseline-offline.json`: offline playbook-only baseline recorded before #114 and #115 merge. It includes each case's saved recommendations, per-case fix result, all misses, and the pending human-ratings block.

Run the offline baseline (no credentials or network calls):

```bash
uv run python evaluations/run_unseen.py --out FILE
```

Live run with free models. `scripts/generate_proof.py` lists the saved runs that the results page shows:

```bash
CAUSIVERN_FREE_MODELS=1 uv run python evaluations/run_unseen.py --live --out FILE
```

## Guards (#134)

A guard is proven on its own incident. This measures it on versions it has never seen.

1. `author_unseen.py OUT_DIR [EARLIER_DIR]` has outside models write incidents. With an earlier folder, it asks for causes that the earlier set does not have. The models that write incidents never investigate them.
2. `run_unseen.py --live --cases DIR --out RUN` investigates them. Each case keeps its guard.
3. `run_guards.py RUN CASES VERSIONS --author --out FILE` has an outside model write five versions of the changed place for each incident: three that fail in the same way in another form, and two harmless edits. It does not see the guard. The guard then judges each version, with no model.

Without `--author`, step 3 scores the saved versions again. A guard should stop the first three and let the other two through. "Cannot be judged" counts as a miss for both.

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
