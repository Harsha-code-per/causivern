# Zero-cost operation and model portability

Local Docker Compose is the reference deployment, using CPU-only services and local persistence. No billing account or paid infrastructure required. An optional hosted synthetic demo may use verified free services with quota limits and no paid upgrades. Offline demo and CI must run without credentials using clearly labeled fixtures; live agent evaluation requires an actual configured model.

Model gateway interface: structured completion, model identity, timeout, usage and capability metadata. Support explicit profiles for NVIDIA NIM, AMD developer inference endpoint (verify actual endpoint/model availability), Groq, Gemini, OpenRouter and generic OpenAI-compatible services. Additional protocols plug in through adapters. Evaluate LiteLLM or small provider SDK adapters, choose the simpler reliable approach with pinned reviewed versions. Local Ollama/compatible model optional if hardware permits.

Configuration: provider, base URL, exact model ID, secret env reference, capability flags, context window, max output, request timeout, rate limits, daily/incident token and call caps, approved data policy. Example keys are placeholders. Never expose keys to browser, trace, Git or logs. Custom endpoints must be explicitly allowlisted, HTTPS except loopback development, with SSRF protection and scoped credentials. Do not send evidence to an unapproved provider.

Default cost budget is zero; only explicitly selected free models or preallocated free credits may run. No paid fallback or silent provider substitution. The explicit free model pool may fail over across approved accounts; actual providers/models and every attempt are recorded. Free quotas and model availability can change; check provider account settings and model prices before enabling. On 429, use bounded retry/backoff or an explicitly configured approved free fallback, otherwise emit a partial package. Declare provider/model/usage even when token totals unavailable. Cache only redacted data locally with appropriate retention. Never retry indefinitely.

Offline CI uses deterministic model responses to exercise contracts and failure paths. Live benchmark jobs are opt-in and record model IDs and actual usage. A replay demo displays recorded run provenance; no fake live output.

Reference: [provider catalog](https://docs.litellm.ai/docs/providers/). Free deployment options must be validated during the deployment issue; local demonstration is the guaranteed path without cloud spend.

## Model gateway v1

See [free model discovery and routing](model-pool.md) for the authenticated shortlist, shared account limits, benchmarks and model-pool configuration.

The agent package exposes `ModelProfile`, `ModelGateway.complete`, `RunBudget` and `FixtureGateway`. The gateway uses the OpenAI-compatible chat completions protocol and validates JSON locally against an application-owned Pydantic model. Configure a capability explicitly (`prompt_json`, `json_object`, or `json_schema`); schema mode uses best-effort provider constraints plus local validation, with bounded retries. No provider SDK or paid gateway service is required.

| Profile | Default base URL | Key environment variable |
|---|---|---|
| nvidia | https://integrate.api.nvidia.com/v1 | NVIDIA_API_KEY |
| amd | https://api.fireworks.ai/inference/v1 | FIREWORKS_API_KEY |
| groq | https://api.groq.com/openai/v1 | GROQ_API_KEY |
| gemini | https://generativelanguage.googleapis.com/v1beta/openai | GEMINI_API_KEY |
| openrouter | https://openrouter.ai/api/v1 | OPENROUTER_API_KEY |
| compatible | explicit admin-approved HTTPS endpoint | dedicated key environment name |

AMD's developer program describes Fireworks as an AMD-hosted inference option with promotional credits; direct AMD developer cloud models may use the compatible profile and their own endpoint. Access and credit expiry must be verified before activating them. NVIDIA, Groq and Gemini free quotas also require account verification. OpenRouter requests must use an exact model ending in `:free`, with price ceilings of zero and provider fallback disabled. Explicitly approve any returned model alias; the actual returned model is recorded. No model is hardcoded.

Example local profile JSON (save as an ignored `.env.model-profile.json` file, replacing the placeholder model with a verified free available model). Configure keys in the process environment, never in the JSON file.

```json
{
  "provider": "groq",
  "model": "REPLACE_WITH_APPROVED_MODEL_ID",
  "free_access_confirmed": false,
  "external_redacted_data_approved": false,
  "response_mode": "prompt_json",
  "context_tokens": 16000,
  "max_output_tokens": 512,
  "calls_per_minute": 5,
  "daily_calls": 20,
  "daily_tokens": 100000,
  "timeout_seconds": 30,
  "retry_limit": 1
}
```

Set `free_access_confirmed` only after verifying a free-only account or non-billable credits with paid overage disabled. Keep `external_redacted_data_approved` false unless the incident data policy explicitly allows that provider. Profiles are trusted administrator configuration, never HTTP request parameters or evidence-derived values. Custom endpoints need an exact allowlist entry and a dedicated credential environment variable. HTTPS is mandatory except explicitly approved loopback. The gateway denies URL credentials, traversal, query parameters, nonpublic IP literals, cross-provider key environment names, redirects and ambient proxies; it resolves custom endpoints once, rejects nonpublic destinations, pins the HTTP connection to a validated numeric address, and preserves the original Host header and TLS SNI/certificate hostname verification. Redirects, ambient proxies and compressed response bodies are disabled. Production egress restrictions remain defense in depth. The connector remains responsible for data classification and redaction; the gateway applies common-pattern and configured-key masks again and rejects sensitive-looking model responses.

Reserve conservative UTF-8 input and output estimates before each attempt; enforce context, per-run call/token/time budgets, per-profile rate and daily quota, bounded retries and response size. Failed attempts still count. Actual tokens are null when unavailable; the budget ledger carries one usage record per attempted request, including failures and known token counts. Completion's aggregate usage is for display; persist the budget ledger to avoid double-counting. Unknown amounts remain null even when other attempts report known values. Estimates are conservative but not provider tokenizers. The gateway requires an explicit shared ProfileQuota coordinator for its trusted profile; the run service must retain one coordinator per profile/account and reuse it across runs. Standalone profile counters are in-memory; the scoped Run API requires a durable per-workspace/provider ledger for external inference, preserving account limits across worker restarts. Caller messages may use user and assistant roles only, and untrusted evidence belongs in user-role data. Internal schema/guardrail instructions are generated by the gateway. Free-only upstream account settings remain essential.

Credential-free fixtures use explicit recorded JSON responses and declare provider `fixture`; they do not call a model. The opt-in live smoke command performs one synthetic call only:

```bash
CAUSIVERN_LIVE_SMOKE=1 uv run python scripts/model_smoke.py .env.model-profile.json
```

Live calls are not part of CI. Provider protocols were checked against [NVIDIA](https://docs.api.nvidia.com/nim/reference/llm-apis), [AMD credits](https://www.amd.com/en/developer/resources/technical-articles/2026/how-to-claim-amd-cloud-credits.html), [Fireworks](https://docs.fireworks.ai/tools-sdks/openai-compatibility), [Groq](https://console.groq.com/docs/overview), [Gemini](https://ai.google.dev/gemini-api/docs/openai) and [OpenRouter free models](https://openrouter.ai/collections/free-models). Availability and quotas can change.
