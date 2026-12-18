# Zero-cost operation and model portability

Local Docker Compose is the reference deployment, using CPU-only services and local persistence. No billing account or paid infrastructure required. An optional hosted synthetic demo may use verified free services with quota limits and no paid upgrades. Offline demo and CI must run without credentials using clearly labeled fixtures; live agent evaluation requires an actual configured model.

Model gateway interface: structured completion, model identity, timeout, usage and capability metadata. Support explicit profiles for NVIDIA NIM, AMD developer inference endpoint (verify actual endpoint/model availability), Groq, Gemini, OpenRouter and generic OpenAI-compatible services. Additional protocols plug in through adapters. Evaluate LiteLLM or small provider SDK adapters, choose the simpler reliable approach with pinned reviewed versions. Local Ollama/compatible model optional if hardware permits.

Configuration: provider, base URL, exact model ID, secret env reference, capability flags, context window, max output, request timeout, rate limits, daily/incident token and call caps, approved data policy. Example keys are placeholders. Never expose keys to browser, trace, Git or logs. Custom endpoints must be explicitly allowlisted, HTTPS except loopback development, with SSRF protection and scoped credentials. Do not send evidence to an unapproved provider.

Default cost budget is zero; only explicitly selected free models or preallocated free credits may run. No paid fallback or silent provider substitution. Free quotas and model availability can change; check provider account settings and model prices before enabling. On 429, use bounded retry/backoff or an explicitly configured approved free fallback, otherwise emit a partial package. Declare provider/model/usage even when token totals unavailable. Cache only redacted data locally with appropriate retention. Never retry indefinitely.

Offline CI uses deterministic model responses to exercise contracts and failure paths. Live benchmark jobs are opt-in and record model IDs and actual usage. A replay demo displays recorded run provenance; no fake live output.

Reference: [provider catalog](https://docs.litellm.ai/docs/providers/). Free deployment options must be validated during the deployment issue; local demonstration is the guaranteed path without cloud spend.
