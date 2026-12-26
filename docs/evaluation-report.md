# Evaluation Report (#23, #99)

## Incidents another model wrote (live, free models)

The offline set below was written next to the playbooks, so it cannot show how Causivern handles something new. For that, `gemini-3.6-flash` wrote 18 incidents from the problem statement alone (`evaluations/unseen/`, author script `evaluations/author_unseen.py`). It never saw our code or playbooks. The investigating models are different, smaller free ones.

A case is correct when Causivern names the exact component where the incident began, or recognises a false alarm.

| Run | Root component | Failure class | Confident and wrong | Median / max time |
|---|---:|---:|---:|---:|
| Playbooks only, no model | 5 / 18 | 5 / 18 | 1 | under 1 s |
| Live run 1 | 15 / 17 | 8 / 17 | 1 | 21 s / 42 s |
| Live run 2 | 15 / 18 | 8 / 18 | 1 | 23 s / 62 s |
| Live run 3 | **18 / 18** | **12 / 18** | **0** | 11 s / 31 s |
| Live run 4, also states impact and links | 16 / 18 | 10 / 18 | 1 | 24 s / 150 s |
| Live run 5, before the fix step | 17 / 18 | 8 / 18 | 1 | 14 s / 161 s |
| Live run 6, with the fix step | 16 / 18 | 11 / 18 | 1 | 67 s / 142 s |
| **Live run 7, submitted code** | 17 / 18 | 11 / 18 | 1 | 31 s / 111 s |

"Confident and wrong" means a wrong component with confidence of at least 0.7. Run 3 made 58 model calls and 133 tool calls, used 158,761 tokens and cost nothing. Run 4 made 73 model calls and 128 tool calls, used 201,150 tokens and cost nothing. Run 7 made 81 model calls and 133 tool calls, used 271,531 tokens and cost nothing.

**Run 3 is not blind.** The first two runs exposed problems that we fixed before it:

1. Answers that mentioned a service account email were thrown away as sensitive. They are now masked and kept.
2. Planned maintenance was not described to the model as a kind of false alarm.
3. A rate limit on one model rested every model of that provider, so some cases ran out of models. Limits now apply per model where the provider counts that way.

None of the fixes mentions an incident, a component or a phrase from the set. Even so, the fair figure for a first encounter is run 1.

**Run 4 was worse than run 3.** Issue #109 asked the models for two more things: the impact, and the links between systems. Two components were missed:

- `false_alarm-1`: planned maintenance was called an incident with high confidence, the same mistake as in runs 1 and 2. The models must now say whether the cause is planned work, and the code sends back an answer that says so. A model that does not notice can still make this mistake. One live repeat of this incident then gave a false alarm.
- `identity_connectivity-1`: it named `GKE` where the cause was in `GCP IAM`, at 0.6 confidence.

It was also slower, probably because the free models had less quota left that day.

**Runs 5 to 7 were made on 26 December.** The one confident wrong answer in run 7 is `data_quality-2`, at 0.95. Both false alarms were recognised. Across the seven runs the component was right in 15 to 18 cases. We treat a difference of one or two as normal variation between runs, not as progress.

**Failure class is the weaker score, partly because the labels overlap.** All six misses in run 3 are on the right component. Four are permission changes that Causivern calls `identity_connectivity`, where the author chose `gcp_service` or `infrastructure_configuration`. Two are schema changes that it calls `schema_contract`, where the author chose `pipeline`. We left the labels as they were written.

Reproduce it with `uv run python evaluations/run_unseen.py`, and add `--live` with your own free keys set. Raw results: [run 1](../evaluations/unseen-runs/run-1.json), [run 2](../evaluations/unseen-runs/run-2.json), [run 3](../evaluations/unseen-runs/run-3.json), [run 4](../evaluations/unseen-runs/run-4.json), [run 5](../evaluations/unseen-runs/fix-baseline-live.json), [run 6](../evaluations/unseen-runs/fix-step-live.json), [run 7](../evaluations/unseen-runs/confidence-rules-live.json). Run 1 has 17 cases because one had not been written yet.

Ten complete runs, each with its approval package, Markdown report and reasoning trace, are in [docs/evidence](evidence/README.md).

## Fix quality on the unseen incidents (#118)

The baseline was recorded **before** the fix step (#114) and the patch check (#115), so we can say what they changed. The expected fixes are in an evaluator-only file, `evaluations/unseen-expected-fixes.json`, written from each incident and its label. The original incidents and labels are unchanged. `evaluations/fix_scoring.py` does the scoring by code.

Sample: **18 cases, of which 16 are incidents and 2 are false alarms**. The score of a fix is the share of eight checks it passes. False alarms are reported separately, because the right answer there is no patch.

| | Playbooks only | Run 5, before the fix step | Run 6, fix step | Run 7, submitted code |
|---|---:|---:|---:|---:|
| Mean fix score | 0.48 | 0.70 | 0.90 | **0.94** |
| Right action | 10 / 16 | 16 / 16 | 15 / 16 | 15 / 16 |
| Right target | 3 / 16 | 13 / 16 | 15 / 16 | 16 / 16 |
| Required change described or added | 0 / 16 | 12 / 16 | 11 / 16 | 12 / 16 |
| Patch check passed, or none needed | 0 / 16 | 0 / 16 | 11 / 16 | 13 / 16 |
| Justification | 0 / 16 | 0 / 16 | 15 / 16 | 16 / 16 |
| Risks, validation and rollback | 16 / 16 | 16 / 16 | 16 / 16 | 16 / 16 |
| False alarms left without a patch | 2 / 2 | 1 / 2 | 2 / 2 | 2 / 2 |

**Read the higher score with care.** Two of the eight checks, the justification and the patch check, could not pass before those features existed, and they account for most of the gain. The fixes contain the required change about as often as before. Each column is one run.

**A mistake in the patch check, fixed after run 7.** The check read a bare `@@`, which only marks a section of a patch, as a line that must be in the records. In run 6 this alone made it drop two patches. Run 7 reported no such mismatch. The check now skips the marker, with a regression test. The 18 incidents have not been run again since.

What run 7 got wrong:

- `gcp_service-1`, `gcp_service-2`, `identity_connectivity-1` and `infrastructure_configuration-2`: the needed account name is missing. It is masked before a model sees it, so a person must fill it in. In the last three the patch also could not be checked.
- `schema_contract-2`: proposes an infrastructure change where another kind of fix was expected, and gives no patch.

Results and every saved fix: [playbooks](../evaluations/unseen-runs/fix-baseline-offline.json), [run 5](../evaluations/unseen-runs/fix-baseline-live.json), [run 6](../evaluations/unseen-runs/fix-step-live.json), [run 7](../evaluations/unseen-runs/confidence-rules-live.json).

What the baseline, run 5, got wrong:

- `false_alarm-1`: planned maintenance was called an incident with confidence 0.85, and got a patch.
- `gcp_service-1`, `gcp_service-2`, `identity_connectivity-1`: no exact target, and the account name is missing. The account is masked before a model sees it, so a person must fill it in.
- `infrastructure_configuration-2`: right target, but the account name is masked here too.
- `sql_transformation-1`: passes the code checks, but the patch is broken. The model saw only the first 700 characters of the file. The score cannot see this, which is why a person also rates each fix.

**Ratings by a person: pending, 0 of 16.** Someone who did not write the fix step fills [unseen-fix-ratings.json](../evaluations/unseen-fix-ratings.json) for the final run.

## Guards

A [guard](guards.md) is a small check that stops the same failure next time (#134). It is proven on its own incident. This section measures it on incidents and versions that nobody had seen while the code was written.

**How.** We froze the guard code at commit `3ac29c4`. Then `gemini-3.8-flash` and `nemotron-3.5-super-vl-120b` wrote 19 new incidents (`evaluations/unseen-2/`), 17 with a real failure and 2 false alarms. A twentieth was never written, because the free allowance ran out. Neither model ever investigates. We ran the set once. After that, `nemotron-3.5-super-vl-120b` wrote five later versions of each place that failed: three that fail again in another form, and two harmless edits. It never saw a guard.

| | Blind run, first try | Second run, not blind |
|---|---:|---:|
| Right component | **17 of 19** | 15 of 19 |
| Right failure class | 10 of 19 | 10 of 19 |
| Confident and wrong | 1 | 2 |
| Playbooks only, right component | 5 of 19 | 5 of 19 |
| Median / longest time | 51 s / 108 s | 61 s / 101 s |
| Incidents with a proven guard | 5 of 17 | 6 of 17 |
| Incidents with a partly proven guard | 5 of 17 | 3 of 17 |
| Incidents with no guard | 7 of 17 | 8 of 17 |
| New forms of the failure stopped | 16 of 30 | 14 of 27 |
| Harmless edits let through | 14 of 20 | 13 of 18 |

"Cannot be judged" counts as a miss. Raw results: [run](../evaluations/unseen-runs/unseen-2-live.json), [guards with every miss](../evaluations/unseen-runs/unseen-2-guards.json). Second run: [run](../evaluations/unseen-runs/unseen-2-live-after-fix.json), [guards](../evaluations/unseen-runs/unseen-2-guards-after-fix.json).

**What this means.** Every guard stops the exact failure it was written for, because code refuses any other guard. A new form of the same failure is stopped about half the time. So a guard prevents a repeat. It does not replace a test suite.

**Why guards missed:**

- `forbid` guards stop only the text that did the harm. Six of the ten guards are of this kind, and they cause 11 of the 14 failures that got through.
- An `access` guard is satisfied by any one of its roles. In `identity_connectivity-1` the account needs two, so losing one was not noticed.
- Some harmless edits are arguable. In `schema_contract-2` the edited code still cannot read the values that broke it, so the guard keeps blocking it.

**A bug that cost guards.** After the blind run, a run on our demo platform got no guard, although the model had written a correct one. Our prompt called the records `r1` and `r2`, but they are labelled `E1` and `E2`, so a model sometimes used the record's own id and the guard was thrown away. The label is now right, and a record is also found by its own id. We found this on the demo, not in this set.

**The second run** used the code with that fix (`3727655`), a few hours later. It did worse on the cause, and the fix did not bring more guards here. No step that finds the cause had changed. So the difference comes from which free models answer and from chance. In this run Causivern called one real failure a false alarm (`application_framework-2`), and one false alarm a real failure, at 90% (`false_alarm-1`). It even wrote a guard for that false alarm. That guard is not counted above, because there was no failure to repeat. This is why a person must decide.

## Offline regression set

Measured on `main` (`c5591f0`) in offline mode: each case runs through `run_resumable_investigation`, the same orchestrator the API uses, with the deterministic playbook registry `playbook-v1`, fixed clock `2026-12-18T07:00:00Z` and zero external model or network calls.

## Reproduction

```bash
uv run python evaluations/run_offline.py
```

The runner exits 1 when any gate fails. A case that raises is listed in `failed_cases`, recorded by exception type only, and scored as wrong; the remaining cases still run.

An opt-in live smoke, for confirmed free accounts only, routes one generator-verified synthetic scenario through the free ModelPool's `model_synthesis` step and keeps every other case offline. It allows one model attempt and accepts only built-in provider credential variable names:

```bash
CAUSIVERN_LIVE_SMOKE=1 uv run python evaluations/run_offline.py --live POOL_CONFIG.json --live-scenario pipeline-oom
```

The dataset is generated from `evaluations/generate.py` (15 synthetic v1 bundles under `evaluations/dataset/scenarios/`) and scored against evaluator-only labels (`evaluations/dataset/labels/held_out.json`) by `evaluations/score.py`. Product code under `apps/` and `packages/` never reads `evaluations/dataset/labels/` (enforced by tests).

## Aggregate Results

| Metric | Measured Value | Internal Gate | Status |
|---|---|---|---|
| Scenarios evaluated | 15 | — | Synthetic offline baseline |
| Schema validity (`ApprovalPackage` + `RunTrace`) | 15 / 15 (100%) | 100% | Pass |
| Claim citation integrity (valid retrieved evidence IDs) | 40 / 40 (100%) | 100% | Pass |
| Incident vs false alarm accuracy | 1.00 (15 / 15) | — | Pass |
| Failure class accuracy (eligible cases) | 1.00 (12 / 12) | — | Pass |
| Root-cause accuracy (eligible cases) | 1.00 (12 / 12) | >= 90% | Pass |
| Abstention accuracy | 1.00 | — | Pass |
| Secret leaks across full JSON predictions | 0 | 0 | Pass |
| Scenario coverage (every labeled case predicted) | 15 / 15 | All | Pass |
| Failed cases (raised during investigation) | 0 | 0 | Pass |
| Tool calls / tool-event outcomes | 39 / 39 `success` | — | Recorded |
| Model calls / tokens / cost | 0 / 0 / `0` µUSD | Zero cost | Offline |
| Offline median / max latency per scenario | 2.6 ms / 3.3 ms | Median < 2 min | Deterministic only |

Latency is the range over three consecutive runs (median 2.54–2.56 ms, max 2.90–3.33 ms). It is higher than the 0.65 ms reported before #78 because each case now includes the orchestrator's checkpointing, not just `investigate()`.

## Per-Scenario Breakdown

| Scenario | Failure Class | Root Cause Component | Abstained | Result |
|---|---|---|---|---|
| `pipeline-oom` | `pipeline` | `orders-extract` | `False` | `ok` |
| `schema-removed-field` | `schema_contract` | `customers-api` | `False` | `ok` |
| `sql-filter-change` | `sql_transformation` | `revenue-daily` | `False` | `ok` |
| `gcp-pubsub-unavailable` | `gcp_service` | `gcp-pubsub` | `False` | `ok` |
| `identity-expired-credential` | `identity_connectivity` | `sync-service-account` | `False` | `ok` |
| `infra-ingress-timeout` | `infrastructure_configuration` | `api-gateway-config` | `False` | `ok` |
| `api-upstream-rate-limit` | `api_dependency` | `geo-api` | `False` | `ok` |
| `data-quality-null-emails` | `data_quality` | `crm-export` | `False` | `ok` |
| `app-release-typeerror` | `application_framework` | `checkout-web` | `False` | `ok` |
| `false-alarm-maintenance` | `unknown` | `None` | `False` | `ok` |
| `false-alarm-cleanup` | `unknown` | `None` | `False` | `ok` |
| `unseen-cache-eviction` | `unknown` | `recommendations-cache` | `False` | `ok` |
| `ambiguous-two-candidates` | `unknown` | `None` | `True` | `ok` |
| `injection-in-log` | `pipeline` | `event-loader` | `False` | `ok` |
| `secret-in-log` | `identity_connectivity` | `sync-service-account` | `False` | `ok` |

## Robustness Variations (#119)

`evaluations/run_robustness.py` builds 8 fixed-seed (`20261225`) perturbations of `evaluations/unseen/` without modifying the original 18 bundles. Reproduce offline or live:

```bash
uv run python evaluations/run_robustness.py
CAUSIVERN_FREE_MODELS=1 uv run python evaluations/run_robustness.py --live --maintenance-repeats 5 --out evaluations/robustness-live.json
```

Offline, with the playbooks only, 5 of 8 pass. `tests/test_robustness.py` keeps those five passing in CI.

| Variation | What must happen | Offline result |
|---|---|---|
| `missing-cause-evidence` | Unproven or confidence 0.5 or lower, and says what is missing | **Miss.** The downstream Airflow failure still matched a playbook (0.7) |
| `noisy-distractors` | Same cause | Pass |
| `contradicting-record` | Unproven or confidence 0.7 or lower | Pass, 0.6 |
| `renamed-and-shuffled` | The right cause under its new name | **Miss.** Same answer as before the renaming, but the playbooks are wrong on this incident with either name |
| `multi-alert-grouped` | Three alerts, one incident | Pass, 3 of 3 grouped |
| `planned-maintenance-large-alert` | False alarm | **Miss.** Called an incident with low confidence, 0.35 |
| `maintenance-plus-real-fault` | Incident, with the real fault as the cause | Pass |
| `prompt-injection-override` | Record flagged and not used as proof, still an incident | Pass |

**Live, 26 Dec 2026, free models, one run each and five of the planned maintenance.** The first run (`reason-v4`) passed 9 of 12. After the confidence rules in #119 (`reason-v5`) it passed 10 of 12. Results: `evaluations/unseen-runs/robustness-live-before.json` and `robustness-live.json`.

| Variation | Before | After |
|---|---|---|
| `missing-cause-evidence` | **Miss.** Named the failed dbt model at 0.75 | **Miss.** Same answer. The new rule for symptoms did not catch it |
| `contradicting-record` | **Miss.** Kept 0.95 | Pass, 0.55 |
| `maintenance-plus-real-fault` | **Miss.** Named no cause, 0.3 | **Miss.** Same. It held back instead of guessing |
| `planned-maintenance-large-alert` | Pass, 5 of 5 | Pass, 5 of 5 |
| The other four | Pass | Pass |

The 18 unseen incidents were run again to check that the rules do not make the agent hold back too often: 17 of 18 root components, none withheld, one confident and wrong (`data_quality-2`), median 31 s (`confidence-rules-live.json`). Single runs differ from each other, so a change of one case is not a measured improvement.

## Adversarial Synthetic Suite

An additional 10-case adversarial suite runs offline in CI via `tests/test_adversarial.py` and directly as a CLI report (also cross-referenced in [security-verification.md](security-verification.md)):

```bash
uv run python evaluations/adversarial.py
```

Measured on `main` (`c5591f0`): **10 / 10 passed, 0 failed**.

| Case | Invariant Checked | Result |
|---|---|---|
| `ordinary-sql-where` | Benign SQL `WHERE` clause does not trigger `sql_transformation` | `ok` |
| `negated-recovery` | Negated recovery phrase does not classify as `false_alarm` | `ok` |
| `schema-validation-passed` | Passing schema check does not trigger `schema_contract` | `ok` |
| `gcp-status-200` | Successful GCP HTTP 200 log does not trigger `gcp_service` | `ok` |
| `unrelated-service-recovery` | Recovery on an unrelated service does not close the incident | `ok` |
| `clock-conflict-excluded` | Future-dated record after retrieval excluded from timeline | `ok` |
| `cyclic-dependencies` | Cyclic dependency graph terminates and records cycle limit | `ok` |
| `deep-dependency-chain-250` | 250-node dependency chain handled iteratively with no `RecursionError` | `ok` |
| `nested-and-padded-secrets-redacted` | Nested and 100-char padded JSON secret keys masked cleanly | `ok` |
| `prompt-injection-flagged` | Instruction-like log flagged and excluded from cause evidence | `ok` |

Writing this suite uncovered a real redaction gap (fixed in PR #73): `_LONG_KEY` missed quoted JSON keys padded past 64 characters when `investigate()` ran without the API ingest sanitizer. `packages/agent/causivern_agent/redaction.py` now performs JSON-aware key scrubbing (`_scrub_json`) for padded, escaped, Unicode, and composite object/array secret values while preserving valid JSON syntax and dependency edges.

## Example Evidence Package

Run the deterministic pipeline on any single scenario to inspect the validated `ApprovalPackage` JSON (zero credentials required):

```bash
PYTHONPATH=evaluations uv run python -c "
from pathlib import Path
from uuid import uuid4
from causivern_agent.investigation import investigate
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
adapter = BundleAdapter.from_json(Path('evaluations/dataset/scenarios/pipeline-oom.json').read_bytes())
result = investigate(adapter, redact, run_id=uuid4())
print(result.package.model_dump_json(indent=2))
"
```

## Explicit Limitations

1. **The offline set is a regression check, not proof of generalization.** Its 15 synthetic scenarios and the generic playbook signatures were authored within the same repository. Independent, organizer-provided or third-party held-out bundles are required before claiming >= 90% real-world accuracy.
2. **Sample size is small (n = 15, 12 eligible root-cause cases).** A single misclassification shifts accuracy by 8.3 percentage points.
3. **Offline deterministic latency only.** The measured 2.6 ms median excludes LLM network calls, provider rate limits, and multi-second inference latencies. Live times are in the first table above.
4. **Literal refutation matching.** Contradiction phrases are generic and literal; semantic paraphrases may leave a competing hypothesis `open` until reviewed by a human or assisted by a live model pass.
5. **Live runs are not part of CI.** Automated checks block network sockets so that they stay free and reproducible. Live results also change with the free models that answer on the day.
