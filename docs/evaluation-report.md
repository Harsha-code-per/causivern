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

"Confident and wrong" means a wrong component with confidence of at least 0.7. Run 3 made 58 model calls and 133 tool calls, used 158,761 tokens and cost nothing. Run 4 made 73 model calls and 128 tool calls, used 201,150 tokens and cost nothing.

**Run 3 is not blind.** The first two runs exposed problems that we fixed before it:

1. Answers that mentioned a service account email were thrown away as sensitive. They are now masked and kept.
2. Planned maintenance was not described to the model as a kind of false alarm.
3. A rate limit on one model rested every model of that provider, so some cases ran out of models. Limits now apply per model where the provider counts that way.

None of the fixes mentions an incident, a component or a phrase from the set. Even so, the fair figure for a first encounter is run 1.

**Run 4 was worse than run 3.** Issue #109 asked the models for two more things: the impact, and the links between systems. Two components were missed:

- `false_alarm-1`: planned maintenance was called an incident with high confidence, the same mistake as in runs 1 and 2. The models must now say whether the cause is planned work, and the code sends back an answer that says so. A model that does not notice can still make this mistake. One live repeat of this incident then gave a false alarm.
- `identity_connectivity-1`: it named `GKE` where the cause was in `GCP IAM`, at 0.6 confidence.

It was also slower, probably because the free models had less quota left that day. Later changes to the links, the impact wording and the planned-work check were tested on single incidents, and all 18 have not been repeated since. Expect results between these two runs.

**Failure class is the weaker score, partly because the labels overlap.** All six misses in run 3 are on the right component. Four are permission changes that Causivern calls `identity_connectivity`, where the author chose `gcp_service` or `infrastructure_configuration`. Two are schema changes that it calls `schema_contract`, where the author chose `pipeline`. We left the labels as they were written.

Reproduce it with `uv run python evaluations/run_unseen.py`, and add `--live` with your own free keys set. Raw results: [run 1](../evaluations/unseen-runs/run-1.json), [run 2](../evaluations/unseen-runs/run-2.json), [run 3](../evaluations/unseen-runs/run-3.json), [run 4](../evaluations/unseen-results-live.json). Run 1 has 17 cases because one had not been written yet.

Nine complete runs, each with its approval package, Markdown report and reasoning trace, are in [docs/evidence](evidence/README.md).

## Fix quality on the unseen incidents (#118)

Measured offline with the deterministic playbooks only on `main` (`589736a`), **before #114 and #115 merge**. Expected fixes are in the evaluator-only file `evaluations/unseen-expected-fixes.json`, separate from the original unseen labels (which stay unchanged). The scorer is `evaluations/fix_scoring.py`; results and saved recommendations are in [fix-baseline-offline.json](../evaluations/unseen-runs/fix-baseline-offline.json). The final live comparison with the new fix step and patch check is pending those merges.

Sample size: **18 cases** — **16 incidents** and **2 false alarms** (reported separately). The incident fix score is the mean of eight checks: right action, right target, required change described, patch-check result acceptable, and presence of justification, risks, validation and rollback. Changed lines are counted from diff added/removed lines excluding file headers.

| Baseline metric (offline playbooks) | Result |
|---|---:|
| Mean incident fix score | 0.4766 |
| Right action | 10 / 16 (0.625) |
| Right target | 3 / 16 (0.1875) |
| Required change described | 0 / 16 |
| Patch-check result acceptable | 0 / 16 (`missing` on all 16) |
| Justification present | 0 / 16 |
| Risks present | 16 / 16 |
| Validation present | 16 / 16 |
| Rollback present | 16 / 16 |
| Patches proposed / changed lines | 0 / 16 patches; 0 changed lines total |
| False alarms with no proposed patch | 2 / 2 (reported separately; no misses) |

Every incident miss is listed here and in the raw results file:

| Case | Proposed action / location | Score | Failed checks |
|---|---|---:|---|
| `api_dependency-1` | configuration / carrier-integration-service | 0.5 | right target, required change, patch check, justification |
| `api_dependency-2` | configuration / airflow | 0.5 | right target, required change, patch check, justification |
| `application_framework-1` | code / carrier-ingestion-service | 0.625 | required change, patch check, justification |
| `data_quality-1` | escalate / partner-gateway-service | 0.5 | right action, required change, patch check, justification |
| `data_quality-2` | escalate / dbt-runner | 0.375 | right action, right target, required change, patch check, justification |
| `gcp_service-1` | permission / dbt | 0.5 | right target, required change, patch check, justification |
| `gcp_service-2` | permission / GCP IAM | 0.5 | right target, required change, patch check, justification |
| `identity_connectivity-1` | permission / GKE | 0.5 | right target, required change, patch check, justification |
| `infrastructure_configuration-1` | configuration / airflow | 0.5 | right target, required change, patch check, justification |
| `infrastructure_configuration-2` | permission / gcp.iam.dataset_telemetry_raw | 0.625 | required change, patch check, justification |
| `pipeline-1` | configuration / airflow.dag_inventory_analytics | 0.5 | right target, required change, patch check, justification |
| `pipeline-2` | code / dbt-analytics | 0.5 | right target, required change, patch check, justification |
| `schema_contract-1` | escalate / dbt | 0.375 | right action, right target, required change, patch check, justification |
| `schema_contract-2` | escalate / dbt-analytics | 0.375 | right action, right target, required change, patch check, justification |
| `sql_transformation-1` | configuration / dag_finance_nightly_audit | 0.375 | right action, right target, required change, patch check, justification |
| `sql_transformation-2` | escalate / GKE | 0.375 | right action, right target, required change, patch check, justification |

The baseline is weak on purpose-visible dimensions: playbooks propose no concrete patches or justifications, and the patch-check field does not exist yet. The three 16/16 fields are the existing generic risk, validation and rollback text.

**Human fix ratings: pending — 0 / 16 rated; who rated: nobody yet (`rater: null`).** A person other than the #114 author must fill [unseen-fix-ratings.json](../evaluations/unseen-fix-ratings.json) after #114 merges, using `would fix it`, `partly` or `would not` with a one-line reason per incident fix. The report keeps sample size, the rater identity, every unrated ID and every miss visible.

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
