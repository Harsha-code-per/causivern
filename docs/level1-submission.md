# Level 1 Submission Readiness (#16)

Repository: https://github.com/Harsha-code-per/causivern

## Preflight Verification

Run the credential-free offline preflight checker from the repository root:

```bash
uv run python scripts/verify_submission.py
```

This verifies required documentation, zero evaluator-label references inside `apps/` or `packages/`, contract validity across all 15 synthetic scenarios, 100% claim citation integrity, zero secret leaks, and the offline `>= 90%` root-cause gate. The label-isolation scan covers authored product source and skips generated dependency, build and cache directories such as `node_modules`, `.next` and `__pycache__`.

## Checklist

- [x] Shared v1 Pydantic / JSON Schema / TypeScript contracts (`packages/contracts/`)
- [x] Read-only incident bundle ingestion (`packages/connectors/bundles.py`)
- [x] Narrow read-only evidence tools with redaction, caps, hashing and injection flagging (`packages/connectors/tools.py`)
- [x] Detection, alert grouping, severity from impact/SLA/spread (`packages/agent/detect.py`)
- [x] Timeline, clock-conflict exclusion, iterative dependency blast radius (`packages/agent/timeline.py`)
- [x] Nine generic failure-class playbooks plus `unknown` fallback (`packages/agent/playbooks.py`)
- [x] Competing hypotheses, refutation search, rejected/open/supported status (`packages/agent/investigation.py`)
- [x] Authenticated Run API, durable SQLite store, Markdown export, human review state machine (`apps/api/`)
- [x] Investigation workspace UI on validated contracts (`apps/web/`)
- [x] Zero-cost multi-provider model gateway, free pool discovery/routing, and BYOK encrypted vault (`packages/agent/`)
- [ ] **Owner action before Level 1 submission:** merge open PR stack (`#52–#56`), publish presentation link (URL), record any organizer-supplied unseen bundle evaluation results.

## Presentation Slide Outline (Level 1)

1. **Problem:** Noisy data-platform alerts, unsafe ad-hoc automation, ungrounded AI guesses.
2. **Core Guarantee:** Strictly read-only systems, even after human approval. Zero execution tools.
3. **Architecture:** Contract-first v1 pipeline (`BundleAdapter` -> `ReadOnlyEvidenceTools` -> `Detect/Playbooks/Refute` -> `Timeline/BlastRadius` -> `ApprovalPackage` + `RunTrace`).
4. **Nine Failure Classes + Fallback:** Generic signatures, no incident-specific answers, alerts never count as causes, refutation search rejects contradicted hypotheses.
5. **Security & Trust:** Redaction before persistence/model/export, SHA-256 integrity hashes, prompt-injection flagging, honest abstention (`<= 0.5` confidence) with missing evidence.
6. **Zero-Cost Model Portability:** Free-only pools (NVIDIA, Groq, Gemini, OpenRouter `:free`), conservative budgets, offline CI fallback with no paid escalation.
7. **Evidence-Backed Demo:** Run `scripts/demo_replay.py` (or live API) on `pipeline-oom`, `ambiguous-two-candidates`, `injection-in-log`, and `secret-in-log`.
8. **Measured Results & Honest Limits:** 15 synthetic scenarios pass schema (`15/15`), citation (`40/40`), zero secret leaks, and accuracy gates as a sanity check — state explicitly that independent unseen evaluation bundles are still needed for generalization claims.
