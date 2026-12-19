# Free model discovery and routing

Authenticated discovery on the four configured keys returned 33 NVIDIA entries, 11 Groq entries, 73 Gemini entries (including non-text models), and 441 OpenRouter entries. OpenRouter reported a free-tier key, and its selected variants list zero prompt and completion price. The owner confirmed the NVIDIA, Groq and Gemini accounts are free-only or have non-billable credits with paid overage disabled. AMD remains optional because no key is configured.

We chose 18 text-generation candidates, approximately five per provider. Groq's catalog has three suitable general-purpose models with documented free-plan applicability; specialized audio/safety models and the unverified general model were excluded. This selection is based on authenticated availability, published free-tier eligibility, task suitability and the synthetic checks below. It is not a general accuracy benchmark.

## Observed synthetic benchmark

One deliberately small RCA probe requires the correct schema-contract cause and both direct supporting evidence IDs. On 18 attempted requests (including three replacement probes), nine passed. We stopped the OpenRouter group on HTTP 429 rather than repeatedly consuming its shared allowance. The table covers the selected pool; unprobed or transiently failing candidates are lower-priority fallback options, while successful candidates seed observed latency. The NVIDIA Super VL identity mismatch and Gemma 3 404 were excluded; the additional Gemini Gemma 4 probe returned 503 and was excluded.

| Provider | Exact model ID | Task tier | Synthetic result | Seconds |
|---|---|---|---|---:|
| nvidia | `nvidia/nemotron-3.5-lightning-30b-a3b` | fast | provider_completion_incomplete | 13.208 |
| nvidia | `qwen/qwen4-35b-a3b` | balanced | passed | 2.108 |
| nvidia | `z-ai/glm-5.3-flash` | balanced | provider_timeout_or_network | 26.014 |
| nvidia | `poolside/laguna-xs-2.1` | balanced | passed | 3.298 |
| nvidia | `moonshotai/kimi-k3.1-pro` | deep | passed | 17.051 |
| groq | `openai/gpt-oss-20b` | fast | passed | 0.610 |
| groq | `qwen/qwen3.8-27b` | balanced | passed | 0.278 |
| groq | `openai/gpt-oss-120b` | deep | passed | 0.952 |
| gemini | `gemini-3.1-flash-lite` | fast | passed | 0.979 |
| gemini | `gemini-3.5-flash-lite` | fast | passed | 2.003 |
| gemini | `gemini-3.6-flash` | balanced | provider_timeout_or_network | 26.024 |
| gemini | `gemini-3.8-flash` | balanced | provider_timeout_or_network | 26.026 |
| gemini | `gemini-4-hydrogen` | deep | provider_http_503 | 2.351 |
| openrouter | `nvidia/nemotron-3.5-lightning:free` | fast | passed | 17.880 |
| openrouter | `google/gemma-4-31b-it:free` | balanced | provider_http_429 | 0.417 |
| openrouter | `recursive/flint-v1.1:free` | balanced | not probed after 429 | — |
| openrouter | `nvidia/nemotron-3.5-super-vl:free` | deep | not probed after 429 | — |
| openrouter | `z-ai/glm-5.3:free` | deep | not probed after 429 | — |

## Execution policy

The [example pool](../config/free-model-pool.example.json) is safe by default: free access confirmation is false and external incident-data permission is false. Copy it to an ignored local file and confirm each provider account independently. Each selected model shares the same provider-account allowance; switching models within one key cannot multiply that allowance. The caps are deliberately conservative local limits and do not replace upstream project/account quotas. OpenRouter variants must end in :free and receive a zero price ceiling; no upstream automatic paid fallback.

One ModelPool per authorized workspace owns account quotas, per-model counters, current cooldowns and observed latency. Choose task depth (fast classification/extraction, balanced investigation, deep causal verification), then prefer proven routes, task fit, available concurrency and latency. When an account gets 429, honor Retry-After or a minimum cooldown and choose the next eligible provider immediately. Network/timeouts/5xx temporarily cool the provider; invalid output cools the model; authentication/payment errors disable the account during its lifetime. Context-incompatible candidates and exhausted quotas are skipped before sending a request. Daily counters refresh at UTC midnight; preflight rejections do not consume an upstream attempt. Every attempt shares the caller's RunBudget. Security failures, explicit provider refusals, nonzero reported cost and exhausted run budgets stop the path. Persist per-attempt usage from the RunBudget ledger; the returned completion identifies the actual winning provider/model. No redundant parallel inference per request.

The live pool smoke on the configured fast route selected Groq GPT-OSS 20B and completed in 546 ms. A separate integration probe simulated a Groq 429 using a mock transport, then performed an actual Gemini 3.1 Flash-Lite inference in 920 ms. These are measured single synthetic calls, not incident latency or throughput guarantees.

Quotas/cooldowns live in process memory; #13 must own long-lived pool instances per workspace and persist/co-ordinate quotas before multiworker use. No routing can guarantee available free capacity; when all providers are exhausted, the orchestration must return an honest partial result. Gemini free-tier use may permit provider data retention/product improvement; all profiles keep real incident-data access off until explicitly approved by the data policy.

## Reproduce

From the repo root, use the existing ignored .env key file. Discover models without inference:

```bash
uv run --env-file .env python scripts/discover_models.py > .env.model-catalog.json
```

Copy the example JSON to .env.model-pool.json, enable confirmed free accounts and adjust only verified model IDs. When changing an OpenRouter ID, also update or remove its allowed_returned_models aliases. Run one synthetic call through the pool:

```bash
CAUSIVERN_LIVE_SMOKE=1 uv run --env-file .env python scripts/pool_smoke.py .env.model-pool.json --task fast
```

For an opt-in limited benchmark of at most twenty candidates:

```bash
CAUSIVERN_LIVE_SMOKE=1 uv run --env-file .env python scripts/benchmark_pool.py .env.model-pool.json > .env.model-benchmark.json
```

## Future BYOK settings

Issue #33 implements authenticated settings and secret storage. The pool configuration and status surface are server-side; settings clients must never receive plaintext keys. The gateway supports a trusted credential-resolver injection for a workspace-owned vault reference, and default local env-file credentials. The authenticated run service must reuse tenant/account-specific pools and validate free-plan, data-policy and endpoint approvals before activation. Custom endpoints require an independent trusted server allowlist supplied to the pool and credential resolver; workspace configuration cannot grant itself that approval.

Official sources: [Groq rate limits](https://console.groq.com/docs/rate-limits), [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Gemini quotas](https://ai.google.dev/gemini-api/docs/rate-limits), [NVIDIA developer catalog](https://build.nvidia.com/explore/discover), [OpenRouter free models](https://openrouter.ai/collections/free-models). Model availability, pricing and limits change; refresh and re-evaluate before activating new models.
