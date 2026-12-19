# Investigation pipeline

`causivern_agent.investigation.investigate` runs one bounded, deterministic investigation over an incident bundle and returns a validated `ApprovalPackage` and `RunTrace`. No model or network call is made; the "model" is the playbook registry. Model-backed reasoning is not implemented yet.

## Steps

1. **Read.** Read-only paged `list_records` calls through `ReadOnlyEvidenceTools`, bounded by `InvestigationBudget.max_tool_calls` (default 20). Paging continues while the source returns full pages, counting records before the permitted-source filter. A read is complete only when the last page is short or the bundle's maximum record count has been reached. Every tool call is a `ToolEvent`; every record is `Evidence` with a digest.
2. **Trust filter.** Records with instruction-like text are kept as evidence but never used as cause evidence. Their IDs are listed in `missing_evidence`.
3. **Detect (#7, #43).** Signals within 15 minutes of the earliest are grouped. Severity comes from the bundle's typed `impact` and `sla` declarations and from downstream dependency spread, never from signal wording. A false alarm is `low`. For incidents, the declared impact level (`low`, `medium`, `high`, `critical`) is raised one step for an SLA breach (`elapsed_minutes > target_minutes`) and one step when at least one downstream component depends on the first affected component, capped at `critical`. If no usable impact declaration was retrieved (absent, source not permitted, unread or flagged), severity is explicitly `unknown`, `business_impact` states unknown, and `missing_evidence` records that business impact was unavailable. `sla_impact` states breached or met only when the SLA record was retrieved.
4. **Match (#10).** Each playbook has generic signatures over non-alert records. A signature can require a context marker in the same record, e.g. a SQL clause must appear with a change marker such as "was". Corroborating signatures (an expiry date, a timeout setting) count only alongside a primary match, so ordinary configuration or queries never become a root cause alone. Alerts never count as causes because they report symptoms. Recovery phrases preceded by negation (e.g. "not back to baseline") do not count as recovery. Impact and SLA metadata records are excluded from cause matching, timeline, dependency parsing and blast radius so they cannot become evidence of a failure class.
5. **Analyze (#8, #44).** Timeline events are ordered by observed time and exclude records whose observed time is after retrieval. Dependency edges come only from records that declare `depends_on`; cycles are reported once as loop events. `blast_radius` starts at the earliest signal's component (`first_affected_component`) and iteratively walks declared edges to list the components it depends on (`upstream`) and the components that depend on it (`downstream`). It cites the evidence IDs of every traversed edge. The walk does not recurse, so deep chains are bounded by the record limit. A cycle is reported as a limit rather than a traversal conclusion, and when no declared edge connects to the origin the limit says the blast radius is limited to the origin.
6. **Decide (#9, #12).** One matching class gives an incident with a root cause. Equal matches abstain. No match with recovery markers gives a false alarm. No match otherwise gives an `unknown` class with a low-confidence location, unless the evidence names two or more dependencies, which abstains. The symptom cites records from the signal's component, or observed-effect records (metric, log, execution, source data) within 15 minutes; with neither, the package is partial with no diagnosis. Classification cites the cause evidence plus any retrieved impact/SLA metadata records and, when downstream spread raised severity, the dependency-edge evidence. A result is `complete` or a `false_alarm` only after a complete read; an incomplete read is `partial` and cannot be approved.
7. **Verify (#11).** Every claim cites retrieved evidence IDs. Blast-radius evidence must be among the declared dependency-edge evidence IDs. Impact/SLA metadata records undergo the same read-only permission, redaction, digest and trust checks as other evidence. The contract validator rejects any reference that was not retrieved. If assembly fails validation, the run is marked `failed` and no claims are reported.
8. **Recommend (#17).** Proposed-only changes with location, risks, validation and rollback. Nothing is applied.

## Confidence

Diagnosed causes start at 0.5 plus 0.1 per matching record, capped at 0.9. A competing class or recovery markers subtract 0.1 each. Fallback locations are fixed at 0.35. Abstentions are 0.3 and always list missing evidence.

## Review (#19)

`ReviewStore` records human decisions. Approval requires a `complete` or `false_alarm` package. Stale revisions, reused keys with different payloads, decisions on final runs and more than three revisions are rejected. A failed investigation is `failed` and not reviewable. A re-investigation runs before any state changes, so a failed re-run leaves the run awaiting review. Each superseded revision stays retrievable with `GET /runs/{id}/package?revision=N` (and `/trace`). Event numbers continue across revisions, so an event cursor from an earlier revision selects only newer events. Re-investigation reruns the same deterministic pipeline, so feedback does not change the result yet.

## Evaluation

`evaluations/run_offline.py` runs the pipeline over the held-out synthetic set and scores it with `evaluations/score.py`. `tests/test_evaluations.py` enforces the gates as a regression test. The scenarios were written alongside the playbook signatures, so the results are a sanity check, not evidence of generalization.

## Not yet implemented

- Model-backed hypothesis generation and LLM-assisted playbooks.
- LangGraph state graph and NetworkX graph (the stdlib is used instead; cycles are reported).
- Dependency inference beyond records that explicitly declare `depends_on`.
- Durable storage, multi-user authorization and a live run queue (#13).
- Live benchmark mode and latency or usage reporting against real models.
