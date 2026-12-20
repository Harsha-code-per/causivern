# Offline Evaluation Report (#23)

Measured on `main` (`31e5bcc`, deterministic playbook registry `playbook-v1`, fixed clock `2026-12-18T07:00:00Z`, zero external model or network calls).

## Reproduction

```bash
uv run python evaluations/run_offline.py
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
| Offline median / max latency per scenario | 0.61 ms / 0.75 ms | Median < 2 min | Deterministic only |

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
3. **Offline deterministic latency only.** The measured 0.61 ms median excludes LLM network calls, provider rate limits, and multi-second inference latencies. Live synthetic single-call latencies for the free model pool are tracked separately in [model-pool.md](model-pool.md).
4. **Literal refutation matching.** Contradiction phrases are generic and literal; semantic paraphrases may leave a competing hypothesis `open` until reviewed by a human or assisted by a live model pass.
5. **No live incident benchmark in CI.** Automated checks block outbound Python network sockets to guarantee zero-cost reproducible runs.
