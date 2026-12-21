# Offline Evaluation Report (#23)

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

No live run is recorded in this report (see limitation 5).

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

1. **Same-author sanity check, not generalization proof.** The 15 synthetic scenarios and the generic playbook signatures were authored within the same repository. Independent, organizer-provided or third-party held-out bundles are required before claiming >= 90% real-world accuracy.
2. **Sample size is small (n = 15, 12 eligible root-cause cases).** A single misclassification shifts accuracy by 8.3 percentage points.
3. **Offline deterministic latency only.** The measured 2.6 ms median excludes LLM network calls, provider rate limits, and multi-second inference latencies. Live synthetic single-call latencies for the free model pool are tracked separately in [model-pool.md](model-pool.md).
4. **Literal refutation matching.** Contradiction phrases are generic and literal; semantic paraphrases may leave a competing hypothesis `open` until reviewed by a human or assisted by a live model pass.
5. **No live incident benchmark in CI, and no live run recorded yet.** Automated checks block outbound Python network sockets to guarantee zero-cost reproducible runs. The opt-in live smoke above covers one scenario and one model attempt; it has not been run against a real provider for this report.
