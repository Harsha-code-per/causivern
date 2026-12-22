# Causivern Design Document (≤ 4 Pages)

Evidence-driven incident intelligence for the Shaastra 2027 FedEx Hackathon. Investigated systems remain strictly read-only at every stage, including after human approval.

## 1. Problem and Principles

On-call engineers face noisy alerts across pipelines, schemas, SQL transforms, cloud services, identity, infrastructure, upstream APIs, source data, and application code. Causivern turns raw incident bundles into verified causal diagnoses, proposed-only remediations, and auditable human review packages.

Non-negotiable design rules:
- **Read-only always:** No execution tools, arbitrary shell, unrestricted SQL, or outbound URL fetches.
- **Zero-cost local operation:** CPU-only local stack with no paid infrastructure, paid models, or silent paid fallback.
- **Evidence-grounded claims:** Every claim, causal link, hypothesis citation, timeline entry, dependency edge, and recommendation references retrieved, redacted evidence IDs validated by Pydantic v2 contracts.
- **Honest uncertainty:** Ambiguous or contradicted hypotheses trigger abstention. Incomplete or withheld evidence produces a partial result; low-confidence candidate locations can remain visible with missing evidence.
- **Untrusted evidence:** Instruction-like text is flagged and excluded from causal evidence. Recognized credential, email and phone patterns are masked before model calls, persistence, traces or exports. Source-specific classification is required for other sensitive content.

## 2. Architecture

```mermaid
flowchart LR
    Bundle["Incident Bundle (v1 JSON)"] --> Adapter["BundleAdapter (read-only)"]
    Adapter --> Tools["ReadOnlyEvidenceTools (redact + cap + hash)"]
    Tools --> Detect["Detection, Grouping & Severity"]
    Detect --> Playbooks["9 Generic Playbooks + Refutation Search"]
    Playbooks --> Diag["Timeline, Blast Radius & Causal Diagnosis"]
    Diag --> Rec["Proposed-Only Remediation"]
    Rec --> Pkg["ApprovalPackage (v1 JSON + Markdown)"]
    Pkg --> API["Authenticated Run API (SQLite durable store)"]
    API --> UI["Next.js Reviewer Workspace (server proxy)"]
    Pkg -.-> Pool["Optional Free ModelPool + BYOK Vault"]
```

Workspace boundaries:
- `packages/contracts`: Frozen Pydantic v2 models generating `schema/v1.json`, `schema/openapi.v1.json`, and TypeScript types (`apps/web/lib/contracts.generated.ts`).
- `packages/connectors`: `BundleAdapter` (up to 10 MiB, 1,000 signals, 10,000 records, Decimal precision preserved) and `ReadOnlyEvidenceTools` (`list_records`, `read_record`, `search` with source allowlists, 4,000-char caps, SHA-256 hashes, and prompt-injection flagging).
- `packages/agent`: Detection/grouping/severity (`detect.py`), timeline/dependency blast radius (`timeline.py`), 9 generic failure playbooks + `unknown` fallback (`playbooks.py`), bounded investigation + refutation search (`investigation.py`), review state machine (`review.py`), Markdown renderer (`render.py`), defense-in-depth redaction (`redaction.py`), zero-cost multi-provider gateway/pool (`model_gateway.py`, `model_pool.py`, `budget.py`), and encrypted BYOK vault (`byok.py`).
- `apps/api`: Authenticated Run API (`main.py`), owner-only SQLite store with HMAC conflict fingerprints (`storage.py`), and standalone BYOK settings router (`settings_api.py`).
- `apps/web`: Next.js reviewer workspace keeping API credentials strictly server-side, with authenticated live API integration through server-side proxy routes and clearly labeled offline synthetic fixtures as the default mode.
- `evaluations`: Synthetic bundle generator (`generate.py`), evaluator-only labels, offline runner (`run_offline.py`), and secret-scanning scorer (`score.py`).

## 3. Investigation, Security and Review Workflow

1. **Ingest & sanitize:** Bundles are validated, sanitized (including nested credential fields and sensitive identifiers), fingerprinted with precision-preserving canonical JSON + HMAC, and stored as owner-only (`0o600`) records.
2. **Bounded read & trust filter:** Paged read-only tool calls respect `allowed_sources` and `max_tool_calls` (default 20). Prompt-injection candidates are kept visible as data and excluded from cause/refutation evidence.
3. **Classify, match & refute:** Signals within 15 minutes are grouped. Nine generic playbooks cover all official failure classes with an `unknown` fallback; alerts never count as causes. After a complete read, generic refutation phrases search for contradicting evidence within component and time bounds. Credibly contradicted or unverified leading classes force abstention and escalation.
4. **Timeline & blast radius:** Clock-conflicting records (observed after retrieval) are excluded from the timeline. Declared `depends_on` edges compute upstream/downstream reachability iteratively (no recursion limit risk) and report cycles/missing edges as explicit limits.
5. **Diagnose & propose:** Produces a validated `ApprovalPackage` containing symptom, root cause, causal chain, heuristic confidence (capped at 0.9; abstentions at 0.3), missing evidence, and proposed-only recommendations (location, risks, validation, rollback, optional patch preview).
6. **Human review gate:** `ReviewStore` supports `approve` (complete or false-alarm only), `reject`, and `request_investigation` (capped at 3 revisions) with stale-revision checks (`409`), idempotency-key replay, secret-free feedback enforcement, and immutable prior snapshots. JSON and escaped Markdown (`GET /runs/{id}/package.md`) derive from the same validated contract.

## 4. Zero-Cost Model Portability and Evaluation

The OpenAI-compatible gateway supports explicit profiles for NVIDIA NIM, AMD/Fireworks, Groq, Gemini, OpenRouter (`:free` variants with zero price ceilings), and admin-allowlisted compatible endpoints. Before any outbound call, `ModelGateway` enforces SSRF protections (HTTPS, DNS resolution pinning, no redirects/proxies/compressed responses), explicit `free_access_confirmed` and `external_redacted_data_approved` flags, conservative token/call/time budgets, and per-account rate/daily quotas. Credentials stored via the BYOK vault use AES-256-GCM bound to `(workspace_id, provider, key_version, endpoint)` and are never returned or logged.

**Measured offline baseline** (full table in [evaluation-report.md](evaluation-report.md)): across 15 synthetic scenarios, `15/15` packages validate against v1 contracts, `40/40` claims cite retrieved evidence, incident/class/root-cause/abstention accuracy are `1.00`, secret leaks are `0`, there are no failed cases, and the offline median latency through the orchestrator is `2.6 ms`.

## 5. Known Limitations

- The 15 synthetic scenarios were authored alongside the playbook signatures; independent held-out evaluation bundles are still required to substantiate generalization claims.
- Default CI and the evaluation are deterministic and credential-free. An opt-in live smoke routes one synthetic scenario through the free model pool, but no real-provider run is recorded for this evaluation report and multi-scenario live benchmarking is not implemented.
- Local durability uses SQLite; the scoped multi-worker API supports workspace-scoped WAL storage (#47) and hosted PostgreSQL (#87). Asynchronous queued execution is follow-up work.
- Dependency graphs rely on declared `depends_on` edges only.
- Refutation matching is literal and generic; semantic contradiction handling awaits model-assisted passes.
