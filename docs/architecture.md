# Architecture proposal

Python 3.12, FastAPI, Pydantic, LangGraph, NetworkX, PostgreSQL (local container), Next.js/TypeScript, Tailwind and Docker Compose. Prefer pinned dependencies and offline synthetic fixture runs. OpenTelemetry locally; no external telemetry by default.

## Boundaries

- apps/api: HTTP, authentication, run lifecycle and review; background worker with durable state.
- packages/contracts: versioned Pydantic schemas and generated JSON Schema / OpenAPI for TypeScript.
- packages/agent: bounded state graph, playbook registry, model interface, evidence verification and recommendation.
- packages/connectors: typed read-only tools, fixture and live adapters, redaction and evidence references.
- apps/web: investigation workspace and review UI consuming API contracts.
- evaluations: synthetic generator, held-out cases, metrics and traces; expected labels are evaluator-only.

## Data contract proposal

Version 1 is defined in [shared contracts](contracts.md). Use UUIDs, UTC timestamps, explicit schema version, immutable run revision and typed status. Evidence records include id, source, retrieval time, locator, redacted content, integrity digest and tool event id. Hypotheses have status, supporting/refuting evidence and missing evidence. Claims link to evidence ids. Dependency edges and timeline events cite evidence. Incident classification includes severity rationale, business impact and SLA. RCA includes symptom, root cause location, causal edges, calibrated confidence and uncertainty. Recommendations include proposed-only patch/description, risks, impact, validation, rollback. Package includes usage and the original run snapshot. Full trace and review decisions have separate contracts, joined using run ID and revision.

API contract: POST /incidents (ingest), POST /incidents/{id}/runs (start), GET /runs/{id} (status), GET /runs/{id}/events (SSE or polling), GET /runs/{id}/package, GET /runs/{id}/trace, POST /runs/{id}/review (decision with revision/idempotency). Review writes only internal records. Reject stale decisions and duplicate runs; prevent review before completion.

## Workflow

Normalize signal, classify and group, build hypotheses, retrieve evidence, reconstruct timeline/dependencies, verify supported claims, produce diagnosis. Bounded loops revisit evidence; time/tool/token ceilings enforced outside LLM. Stage 2 adds recommendation and package, then waits for authenticated review. Request-more-investigation creates a new revision with feedback and fresh budget. Approve/reject terminate. Failures and missing data produce honest partial results, never fabricated claims.

Tools expose typed, narrow queries with source-specific permissions. No arbitrary shell, unconstrained SQL or URL fetch. Restrict egress and source paths, sanitize all untrusted data, retain redacted audit events. Model outputs validate before tool execution or persistence. Use schema-constrained outputs where supported and bounded parsing/repair otherwise.

Decision record: approved planning stack; exact dependencies and schemas frozen by bootstrap/contract issues. Shared code changes use issue coordination.
