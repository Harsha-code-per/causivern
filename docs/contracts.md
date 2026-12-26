# Version 1 contracts

The shared Python package is `causivern-contracts`, installed through the uv workspace. Import models from `causivern_contracts.models`. The same definitions generate [JSON Schema](../packages/contracts/schema/v1.json), [OpenAPI design specification](../packages/contracts/schema/openapi.v1.json) and [TypeScript types](../apps/web/lib/contracts.generated.ts). Use `pnpm contracts:generate` after a deliberate schema change and `pnpm contracts:check` to verify generated files. JSON Schema describes the wire shape; Pydantic also validates cross-record invariants that JSON Schema alone cannot express.

## Identity and provenance

All incident, run, signal, claim, hypothesis, evidence and tool event IDs are UUIDs. Timestamps require time zones and normalize to UTC. Evidence locators are opaque, bounded references such as fixture:log-1 or repo:path/to/file#L12; URL and traversal patterns are rejected. Connectors must resolve locators only through approved read-only tools. Evidence stores only redacted content; SHA-256 hashes the exact UTF-8 redacted content including whitespace. A package binds evidence to the tool event that returned it and validates every citation against the evidence ledger. The connector must establish actual provenance and redact before constructing Evidence. A valid schema alone cannot verify that a claim follows from the retrieved evidence.

Records are frozen and nested collections are tuples. Use `model_validate` on materialized data when creating revisions; never use unvalidated model construction or copy-with-update for untrusted inputs. Persist package revisions and review decisions as separate records; applying a review changes only internal run state. Package snapshots reference their original run ID and positive revision. A complete package requires diagnosed root cause; partial packages identify missing evidence; false alarms have matching classification. An undetermined root cause requires confidence at most 0.5 and missing evidence. Confidence calibration remains the RCA implementation's responsibility.

`ApprovalPackage.blast_radius` is optional and additive (`BlastRadius`: `origin`, `upstream`, `downstream`, `evidence_ids`, `limits`). Its evidence IDs must belong to the declared dependency edges included in the same package.

Level 2 adds four backward-compatible fields while keeping `schema_version` at `"1.0"`:

- `Recommendation.justification` (optional `Text`): why this fix was chosen and why it is the smallest safe change.
- `Recommendation.patch_check` (optional `PatchCheck`): deterministic verification result with `status` (`"supported"`, `"unsupported"`, or `"not_checked"`) and `notes` (tuple of short text items).
- `ApprovalPackage.guard` (optional `Guard`): a check that stops this kind of failure next time. `status` is `"proven"` or `"partly_proven"`, `rule` is one of seven kinds, and `checks` holds the result on the version before the change, the bad version and the proposed fix. Validation refuses a guard that lets the failure through or blocks a working version. Packages without the field still load.
- `ReviewRequest.guard_accepted` (optional boolean): the reviewer's decision on the guard. It is refused when the package has no guard, and with `request_investigation`.
- `ApprovalPackage.approval_status` (default `"pending"`): `"pending"`, `"approved"`, `"rejected"`, or `"superseded"`. This sits beside the immutable investigation snapshot (`run.state` keeps its existing finished-snapshot rule: `awaiting_review` or `failed`).
- `ApprovalPackage.reviews` (default `()`): tuple of `ReviewRecord` entries for this run. Every entry must match `run.id`; `"approved"` or `"rejected"` requires a matching `ReviewRecord` (`approve` or `reject`) for `run.revision`.

## HTTP contract

The API implementation is tracked by #13 and #19. The table defines agreed payloads without publishing unimplemented routes. Requests carrying an idempotency key must be replay-safe; authenticated server supplies actor identity and validates the current revision.

| Method and path | Request | Response | Success |
|---|---|---|---|
| POST /incidents | CreateIncidentRequest | Incident | 201 |
| GET /incidents | limit, offset | list[Incident] | 200 |
| GET /incidents/{id}/runs | limit | list[Run] | 200 |
| POST /incidents/{id}/runs | StartRunRequest | Run | 202 |
| GET /runs/{id} | — | Run | 200 |
| GET /runs/{id}/events | after sequence cursor | RunEvent stream | 200 |
| GET /runs/{id}/package | — | ApprovalPackage | 200 |
| GET /runs/{id}/package.md | optional revision | Markdown export | 200 |
| GET /runs/{id}/trace | — | RunTrace | 200 |
| POST /runs/{id}/review | ReviewRequest | ReviewRecord | 201 |

Use 401/403 for authentication/authorization failures, 404 for inaccessible or absent records, 409 for stale revisions, conflicting idempotency keys or invalid state transitions, 422 for invalid payloads. Never expose source credentials or raw logs in errors. ReviewRequest contains no actor override, applied state or execution action.

Create a new run revision when an engineer requests additional investigation. Preserve original package bytes and prior review decisions. RunEvent sequence is positive, unique and increasing in a trace. RunTrace embeds its Run snapshot, evidence and usage ledger so every event citation can resolve. Run records require actual model and tool call counts; validation compares these against the included usage and tool records. The service must capture actual counts independently. The event stream may resume after the last sequence. Use bounded pagination or streaming for long traces. Usage records identify provider, model, prompt version, optional seed and available token counts; unknown usage and unreported cost remain null; the zero-cost gateway refuses a provider-reported nonzero cost. Every model call must be independently authorized against free quota and explicit budget before execution.

Breaking changes require a coordinated new version and regenerated frontend definitions. Read [architecture](architecture.md) and [competition constraints](requirements.md) before adding fields.

The optional blast-radius field was coordinated in #44 during the pre-release v1.0 development period. Regenerate and deploy readers and writers together: older strict v1.0 consumers must update before receiving packages with this field. Its origin, reachability and citations are validated against declared dependency edges.
