# Investigation pipeline

An investigation has two layers:

1. **Playbooks** (`causivern_agent.investigation.investigate`): deterministic, offline, no model. They give a first assessment and are the fallback when no model is available.
2. **Reasoning loop** (`causivern_agent.reasoner.reason`): a free model forms hypotheses, asks for evidence and proposes a diagnosis. Code checks every claim before it is accepted.

Both return the same validated `ApprovalPackage` and `RunTrace`.

## Reasoning loop (#99)

1. **Plan.** The model sees the alerts, the redacted records (as references `E1`, `E2`, …) and the playbook guidance. It returns two to four competing hypotheses and the literal searches that would confirm or refute each.
2. **Gather.** Code runs those searches with the read-only `search` tool. The model never calls a tool itself. Each search is a recorded `ToolEvent`.
3. **Diagnose.** The model returns an outcome, a root cause with its component, the causal steps, the status of each hypothesis, a draft fix and what is missing. Every claim must quote the record it relies on.
4. **Verify.** Code accepts a citation only if the reference exists and the quote appears word for word in that record. A root cause needs at least one verified record that is not an alert, and its component must be one that the evidence names. A false alarm needs a quoted record too.
5. **Retry once.** If a citation fails, or the model asks for more evidence, the rejected claims and the new search results go back for one more round. After that, unproven claims are dropped and the package abstains.
6. **Write the fix (#114).** Only for a proven cause, one more call writes the fix (`causivern_agent.fixer`). It reads the quoted records and the files to change in full, up to 24,000 characters, instead of the 700-character excerpts of the earlier steps. It returns the smallest patch, the target, why this change, risks, checks with the result to expect, and rollback steps. The affected components are the cause, the alerting components and everything downstream in the blast radius.
7. **Check the patch (#115).** Code compares the patch with the records, as described below. A patch that does not match goes back once with the reason. If it still does not match, the patch is left out and the report says so.

If the fix step cannot finish, the diagnosis is kept with the draft fix, and the report says that too. A false alarm or an unproven cause never gets a patch.

The model also proposes dependency links and one sentence on the impact. Code keeps a link only when a quoted record names both components, or when records from both name the same topic, table or job, and keeps the impact only when its quote is in a record or in the alert. Both are marked as read, not declared. With a proven cause, the blast radius starts at the cause. A link that fails is left out and does not lower confidence.

Confidence is capped by proof, not taken from the model: at most 0.65 with one supporting record, 0.8 with one kind of source, 0.65 when a quoted record speaks against the cause, 0.6 after an incomplete read and 0.75 when a playbook with specific evidence disagrees. Dropped citations lower it further. Below 0.5 the package withholds the root cause. When the model can only name where the failure was noticed, such as a failed test, the answer goes back once and is then withheld (#119).

Records with instruction-like text are never sent to the model. All text is redacted before it leaves the process. If no model answers in time, the playbook result is kept and the package is marked `partial`.

## Add a failure class

1. Add the value to `FailureClass` in `packages/contracts/causivern_contracts/models.py` and run `pnpm contracts:generate`.
2. Add one `Playbook` to `packages/agent/causivern_agent/playbooks.py`: generic signatures, one line of `guidance` for the model, supporting and refuting search phrases, and a proposed remediation. Use no incident-specific names.
3. Add a synthetic scenario to `evaluations/generate.py` and run the evaluation. No other code changes: the loop, the review flow and the UI read the registry and the contract.

## Unfamiliar incident formats

`causivern_connectors.normalize.load_incident` turns a folder, a zip or any JSON export into a v1 bundle. File and field names choose the source kind. Each record keeps a locator such as `logs/loader.log#L2`. Links, hidden files and binary files are skipped, and size limits apply before reading. `python -m causivern_agent INCIDENT --out DIR` runs it end to end.

Tested export shapes live in `tests/fixtures/exports`: Airflow task logs and task-instance JSON; dbt `run_results.json` and `manifest.json`; Google Cloud Logging JSON with nested `protoPayload`/`jsonPayload`; Kubernetes events and deployment YAML; `git log -p` text and GitHub commit JSON; Terraform plan output; Prometheus and Alertmanager alert JSON; and a mixed zip of them. Nested component names and timestamps (including Airflow's `[2026-12-01, 05:00:09]` and Git's `Date:` format) become record metadata. Text over `MAX_CONTENT` (3,800 characters, just under what the evidence tools show of one record) is split at line ends into ordered records rather than cut. A private key block is never split, and one very long line stays whole, so masking always sees the full secret. Input that yields no readable records raises a clear `BundleError`.

## Live progress (#85)

A client that sends `Prefer: respond-async` gets `202` with the run in state `investigating`. The run continues in the background, `GET /runs/{id}/events` shows each step as it happens, and the package becomes available when the state changes. If the process stops, the next read of that run resumes it from its last checkpoint. Without the header the request still waits for the result.

## Playbook steps

1. **Read.** Read-only paged `list_records` calls through `ReadOnlyEvidenceTools`, bounded by `InvestigationBudget.max_tool_calls` (default 20). Paging continues while the source returns full pages, counting records before the permitted-source filter. A read is complete only when the last page is short or the bundle's maximum record count has been reached, and no records were withheld by source policy. Every tool call is a `ToolEvent`; every record is `Evidence` with a digest.
2. **Trust filter.** Records with instruction-like text are kept as evidence but never used as cause, supporting or refuting evidence. Their IDs are listed in `missing_evidence`.
3. **Detect (#7).** Signals within 15 minutes of the earliest are grouped. Severity uses retrieved typed business impact, SLA breach and downstream spread. Missing or unavailable impact is explicitly unknown; false alarms remain low and include retrieved context.
4. **Match (#10).** Each playbook has generic signatures over non-alert records. A signature can require a context marker in the same record, e.g. a SQL clause must appear with a change marker such as "was". Corroborating signatures (an expiry date, a timeout setting) count only alongside a primary match, so ordinary configuration or queries never become a root cause alone. Alerts never count as causes because they report symptoms. Recovery must concern the related component and incident time. Positive counters and failure-specific markers are required. Recovery phrases preceded by negation (e.g. "not back to baseline") do not count as recovery. Each playbook also declares reusable literal supporting-evidence queries, each scoped to one permitted source kind; the default investigation reads every permitted record as a generic baseline, and the queries are tested to retrieve matching synthetic evidence without naming any incident component.
5. **Refute (#45).** After a complete read, each competing playbook (every non-leading class, or every tied class) is checked for contradicting records. Each class has a few generic, literal contradiction phrases, for example `exited 0` for a pipeline failure or `no throttling` for rate limiting. Each phrase is searched with a read-only `search` call until a class finds its first confirmed refutation, so calls count against `max_tool_calls` and appear as `ToolEvent`s and trace events. Searches never name a source, so `allowed_sources` is enforced by the tool layer; phrases whose source kinds are all disallowed are skipped. A hit refutes a hypothesis only if all of these hold: it is not flagged as instruction-like; it comes from an allowed source kind that the phrase permits; the same supporting record shares its component and has an observed time no earlier than the hit and within 15 minutes; the hit has no conflicting clock (observed after retrieval); it is not itself one of that hypothesis's supporting records; and the phrase is not negated in its clause (for example "not true that there is no throttling" does not count, while an unrelated earlier sentence does not hide it). A competing hypothesis with at least one such record is `rejected`, citing only those retrieved evidence IDs; its supporting records stay in the package as visible conflicts. Otherwise it stays `open` with a missing-evidence note: either no refuting evidence was retrieved, or the search did not complete. A refutation search stops at the tool's 50-record limit between the searched phrase and any unreturned matches; if no contradiction was confirmed, that search is incomplete. The leading class is searched last with leftover budget. If it is credibly contradicted, or its refutation search did not complete (skipped, failed, capped, limited by permitted sources or budget), the package abstains and escalates (root cause withheld, confidence at most 0.5); the hypothesis stays `open` with an uncertainty note, and a contradicted one keeps both its supporting and refuting IDs. Nothing is rejected after an incomplete read. If the tool budget runs out, a `budget` event and a missing-evidence note are recorded and unsearched classes stay `open`.
6. **Decide (#9, #12).** One matching class gives an incident with a root cause, unless a retrieved refuting record contests it or its refutation search did not complete, in which case the package abstains. Equal matches abstain. No match with recovery markers gives a false alarm. No match otherwise gives an `unknown` class with a low-confidence location, unless the evidence names two or more dependencies, which abstains. The symptom cites records from the signal's component, or observed-effect records (metric, log, execution, source data) within 15 minutes; with neither, the package is partial with no diagnosis. A result is `complete` or a `false_alarm` only after a complete read; an incomplete read is `partial` and cannot be approved.
7. **Verify (#11).** Every claim cites retrieved evidence IDs. Cited refuting IDs are filtered against retrieved, non-flagged evidence before a hypothesis is built, and the contract validator rejects any reference that was not retrieved. If assembly fails validation, the run is marked `failed` and no claims are reported.
8. **Recommend (#17).** Proposed-only changes with location, risks, validation and rollback. Nothing is applied.

## Limits of refutation search

- Contradiction phrases are literal and generic. They are not a semantic check, so a record that phrases a contradiction differently is missed and the hypothesis stays `open`.
- `rejected` means "contradicted by a retrieved record under these rules", not "proven false". A human reviews it. A rejected hypothesis does not change a tie into a winner; tied packages still abstain.
- A later success (a retry, a recovery) is not treated as a contradiction; only a record observed no later than the support, within 15 minutes, qualifies.
- Negation is checked across the current clause, which is conservative: an ambiguous earlier negation leaves the contradiction unconfirmed.
- Each search returns at most 50 records, and a class stops searching after its first confirmed refutation. Reaching the cap without a confirmed refutation marks the search incomplete.
- Supporting signatures are still negation-blind, so a record such as "schema unchanged" can match a class as support. The refutation phrases avoid signature tokens and a record cannot both support and refute.

## Patch-to-evidence check (#115)

`causivern_agent.patch_check.check_patch` compares a proposed patch and target location against the retrieved `Evidence` records without calling any model. It checks normalized text (ignoring quotes, escapes and whitespace, with `normalize_for_match`, which the quote check and the guards also use):

- Removed and context lines in a unified diff must each appear in at least one retrieved record; otherwise the status is `unsupported` and the missing line is named.
- Target location absence, new identifiers in added lines, and masked values (`[REDACTED]`) produce explicit human-review notes rather than failing automatically.
- Non-diff snippets and empty patches return `not_checked` with the reason and any notes above.

What this check **cannot** catch: it never claims a patch is correct or safe. It cannot verify runtime behavior, semantic intent, syntax validity, permissions, whether a new identifier actually exists in another unretrieved file, or whether a matched line was taken from a truncated record or duplicate location. A human reviewer must always validate the change before applying anything outside Causivern.

## Guard (#134)

`causivern_agent.guard_writer.write_guard` runs after the fix. A model fills in one `GuardRule`, and `prove` runs it with `causivern_agent.guard.run_rule` on the versions that `versions` and `with_patch` take from the records. A new kind of guard needs one name in the contract, one branch in `run_rule` and one line in the prompt. [How guards work](guards.md).

## Dependency radius (#44)

The radius uses declared edges only. It cites every traversed edge, excludes unrelated cycles, and reports incomplete reads or missing edges as limits.

## Confidence

Diagnosed causes start at 0.5 plus 0.1 per matching record, capped at 0.9. A competing class or recovery markers subtract 0.1 each. Fallback locations are fixed at 0.35. Abstentions are 0.3 and always list missing evidence.

## Review (#19)

`ReviewStore` records human decisions. Approval requires a `complete` or `false_alarm` package. Stale revisions, reused keys with different payloads, decisions on final runs and more than three revisions are rejected. A failed investigation is `failed` and not reviewable. A re-investigation runs before any state changes, so a failed re-run leaves the run awaiting review. Each superseded revision stays retrievable with `GET /runs/{id}/package?revision=N` (and `/trace`). Event numbers continue across revisions, so an event cursor from an earlier revision selects only newer events. Re-investigation runs `causivern_agent.feedback.run_feedback_searches` with sanitized literal terms from the reviewer's feedback inside the remaining tool budget, attaching retrieved evidence, `ToolEvent`s, and trace events to the new revision.

## Durable state and export (#13, #18, #19)

The API stores incidents, runs, revisions, reviews and idempotency keys in a local SQLite file (`CAUSIVERN_DB_PATH`, default `data/causivern.sqlite3`, git-ignored). A restart reloads all of it. The input bundle is sanitized before writing, including nested credential fields and sensitive identifiers. Each run is one JSON document, written in one transaction before the in-memory result is published. The database and separate local fingerprint-key file are owner-only; preserve that key alongside the database for restart/idempotency. HMAC fingerprints prevent offline guesses from a database copy alone. Both files are git-ignored. Compose mounts a persistent owner-controlled API data volume, retained on compose down. Single process only.

`GET /runs/{id}/package.md` renders the approval package as Markdown from the same validated package as the JSON. Free text is escaped, so retrieved or submitted content cannot add markup. A patch is printed in a code block whose fence is longer than any run of backticks inside it.

Both exports add the decision when they are read (#116): `approval_status` is `pending`, `approved`, `rejected` or `superseded`, and `reviews` lists the decision on that revision and on earlier ones, with the reviewer id, the time and the note. The stored investigation does not change, so `run.state` in a package stays `awaiting_review`. A reviewer id is an account or principal id, never an email address.

## Evaluation

`evaluations/run_offline.py` runs the orchestrator over the held-out synthetic set and scores it with `evaluations/score.py`. It reports citation integrity, latency, summed usage, tool outcomes and failed cases. `--live POOL.json` with `CAUSIVERN_LIVE_SMOKE=1` adds the free-pool model step (see `evaluations/README.md`). `tests/test_evaluations.py` enforces the gates as a regression test. The scenarios were written alongside the playbook signatures, so the results are a sanity check, not evidence of generalization.

## Resumable orchestration and model-pool routing (#46)

`causivern_agent.orchestrator.run_resumable_investigation` wraps the deterministic pipeline in an explicit four-step graph (`observe` -> `investigate` -> `model_synthesis` -> `finalize`) with atomic per-step checkpoints (`MemoryCheckpointStore` or owner-only `FileCheckpointStore` with `0o600` files and `0o700` directory).

- **Resume without repeating reads.** Resuming from a checkpoint emits a `loop` event and skips every committed step, so committed investigation steps do not repeat. A durable pending marker prevents automatic repetition of an operation interrupted before its completion checkpoint; the result is partial and unknown usage is explicitly recorded. Per-run locks prevent simultaneous resumes.
- **Deadlines and partial results.** Each run carries an explicit UTC deadline from `OrchestrationBudget.max_seconds`. The deadline is checked after the deterministic and optional model pass as well as before finalization. Crossing it emits one `budget` event and produces a valid `partial` package with explicit `missing_evidence`; skipped steps are not reported as finalized.
- **Optional free `ModelPool` routing.** The `model_synthesis` step runs the reasoning loop above. Leaving `model_pool=None` keeps the credential-free offline mode as the default for CI. When a free `ModelPool` is supplied, input defaults to redacted incident data; only explicitly synthetic inputs may use unapproved-for-incident-data routes. Retrieved evidence is passed as redacted untrusted user-role data, unproven claims are dropped, and every recorded attempt from `RunBudget.usage` (including failed/429 attempts) is preserved in `RunTrace.usage` and `ApprovalPackage.usage`. `PoolUnavailable`, `BudgetExceeded`, and `GatewayError` produce a partial package with no paid fallback (including a previously classified false alarm if the deadline or model step fails).

## Not yet implemented

- A queue shared by several API processes; background runs use a small in-process pool.
- Dependency links that no retrieved record mentions.
- In the playbook layer: re-ranking after a rejection (a tie with one rejected candidate still abstains) and per-playbook tunable refutation phrases or windows.

All HTTP write bodies are capped before JSON parsing. Review feedback containing detectable secrets is rejected, and event polling includes retained revisions. Bundle conflict fingerprints preserve decimal precision.

## Scoped multi-worker API foundation (#47)

The explicit `create_scoped_app` factory uses a workspace-scoped SQLite WAL store, protected by per-connection locks and atomic start/idempotency/CAS transactions. Its scoped tables coexist with the older single-tenant tables without importing them into any workspace. An operator must decide authorized ownership before migrating prior data. The factory provides the same package, revision, trace and cursor routes and can mount a BYOK service backed by the shared encrypted file store. Durable non-secret settings use compare-and-swap writes and are refreshed from the store. It supports background runs, a workspace's own provider keys and the operator's free pool (`CAUSIVERN_FREE_MODELS=1`).

The standalone feedback helper redacts feedback before extracting bounded literal queries and uses only allowed read-only sources; it returns deduplicated evidence, flagged IDs and capped-search indicators. The helper is integrated into initial investigation revisions requested through review (#19); per-search evidence provenance is retained.

The scoped API factory supports durable checkpointed initial runs and review revisions. External model routing is enabled only with a durable quota ledger and approved provider policies (#47). See deployment.md for configuration.
