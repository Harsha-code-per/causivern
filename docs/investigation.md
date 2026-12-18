# Investigation pipeline

`causivern_agent.investigation.investigate` runs one bounded, deterministic investigation over an incident bundle and returns a validated `ApprovalPackage` and `RunTrace`. No model or network call is made; the "model" is the playbook registry. Model-backed reasoning is not implemented yet.

## Steps

1. **Read.** Read-only paged `list_records` calls through `ReadOnlyEvidenceTools`, bounded by `InvestigationBudget.max_tool_calls` (default 20). Every tool call is a `ToolEvent`; every record is `Evidence` with a digest.
2. **Trust filter.** Records with instruction-like text are kept as evidence but never used as cause evidence.
3. **Detect (#7).** Signals within 15 minutes of the earliest are grouped. Severity is `high` for failure or staleness words, `low` for false alarms, otherwise `medium`.
4. **Match (#10).** Each playbook has generic signatures over non-alert records. Alerts never count as causes because they report symptoms.
5. **Decide (#9, #12).** One matching class gives an incident with a root cause. Equal matches abstain. No match with recovery markers gives a false alarm. No match otherwise gives an `unknown` class with a low-confidence location, unless the evidence names two or more dependencies, which abstains.
6. **Verify (#11).** Every claim cites retrieved evidence IDs. The contract validator rejects any reference that was not retrieved. If assembly fails validation, the run is marked `failed` and no claims are reported.
7. **Recommend (#17).** Proposed-only changes with location, risks, validation and rollback. Nothing is applied.

## Confidence

Diagnosed causes start at 0.5 plus 0.1 per matching record, capped at 0.9. A competing class or recovery markers subtract 0.1 each. Fallback locations are fixed at 0.35. Abstentions are 0.3 and always list missing evidence.

## Review (#19)

`ReviewStore` records human decisions. Approval requires a `complete` or `false_alarm` package. Stale revisions, reused keys with different payloads, decisions on final runs and more than three revisions are rejected. A re-investigation records the feedback and reruns with the same deterministic pipeline, so feedback does not change the result yet.

## Evaluation

`evaluations/run_offline.py` runs the pipeline over the held-out synthetic set and scores it with `evaluations/score.py`. `tests/test_evaluations.py` enforces the gates as a regression test. The scenarios were written alongside the playbook signatures, so the results are a sanity check, not evidence of generalization.

## Not yet implemented

- Model-backed hypothesis generation and LLM-assisted playbooks.
- LangGraph state graph and NetworkX graph (the stdlib is used instead; cycles are reported).
- Clock-conflict handling in the timeline and a dependency schema beyond declared `depends_on`.
- Durable storage, multi-user authorization and a live run queue (#13).
- Live benchmark mode and latency or usage reporting against real models.
