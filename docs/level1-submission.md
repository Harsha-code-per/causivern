# Submission Readiness, Levels 1 and 2 (#16, #112)

The file keeps its first name so that links from the Level 1 submission still work.

- Repository: https://github.com/Harsha-code-per/causivern
- Presentation, 24 slides: https://drive.google.com/file/d/1NjEt-ZcAC0eTKM2FIcFH3Slu0C283xer/view
- Demonstration video, 5 min 48 s: https://drive.google.com/file/d/1XbePSc-RWpRxFQg5wtdY1WBYX-qiTdiZ/view
- Live site: https://causivern.vercel.app

## Preflight Verification

Run the credential-free offline preflight checker from the repository root:

```bash
uv run python scripts/verify_submission.py
```

This verifies all required deliverable documentation exists (including the design document, evaluation report, usage declaration, security verification report, demo runbook and deployment guide), that each recorded package has a reason and a patch check for its fix, an approval status and none of the planted secrets, zero evaluator-label references inside `apps/` or `packages/`, contract validity across all 15 synthetic scenarios, one valid matching `RunTrace` export per scenario, 100% claim citation integrity, zero secret leaks, and the offline `>= 90%` root-cause gate. The label-isolation scan covers authored product source and skips generated dependency, build and cache directories such as `node_modules`, `.next` and `__pycache__`.

Latest local offline preflight, 2026-12-24: `ok: true`, 15 scenarios, 15 validated traces, every claim cited, 0 secret leaks, all gates passing. See [security-verification.md](security-verification.md) for the full release verification record.

## Evidence and Trace Export

- **Recorded agent runs:** [docs/evidence](evidence/README.md) holds ten live runs with free models, each with `package.json`, `package.md` and `trace.json`. `uv run python scripts/record_runs.py` records them again.
- **Offline synthetic packages, traces and Markdown:** `uv run python scripts/demo_replay.py --out data/demo-replay` runs the deterministic investigator with zero credentials or network calls. Choose a new or empty output directory. It writes validated `.offline-replay.package.json`, `.offline-replay.trace.json` and `.offline-replay.package.md` files plus a labeled `manifest.json` (`OFFLINE SYNTHETIC REPLAY`).
- **Live authenticated API:** `GET /runs/{run_id}/package` returns the validated `ApprovalPackage`, `GET /runs/{run_id}/trace` returns the exported `RunTrace`, and `GET /runs/{run_id}/package.md` returns the escaped Markdown report. Every request requires the configured bearer token; artifacts derive from the same validated contract and stay read-only.
- **Reviewer UI downloads (live mode):** Next to the Markdown export in the Human review panel, authenticated reviewers can download the revision-bound JSON approval package (`/api/runs/{run_id}/package.json?revision=N`) and audit trace (`/api/runs/{run_id}/trace?revision=N`). Both proxy routes enforce reviewer auth, UUID/revision validation, `Cache-Control: no-store`, and `X-Content-Type-Options: nosniff`; the API token remains strictly server-side.

## For judges: running your own incident

Create an account at https://causivern.vercel.app/signup, then run a sample or upload a zip or JSON file. No password from us is needed. To run many incidents, use the command line in the [README](../README.md#quick-start), which has no daily limit.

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
- [x] Model reasoning loop with quotes verified in code, one retry and honest withholding (`packages/agent/reasoner.py`)
- [x] Any folder, zip or JSON export accepted (`packages/connectors/normalize.py`)
- [x] Fix step with a reason, exact location, risks, validation, rollback and optional patch (`packages/agent/fixer.py`)
- [x] Every removed or unchanged line of a patch compared with the retrieved records; a snippet with no such lines is marked `not_checked` for the reviewer (`packages/agent/patch_check.py`)
- [x] Approval status and every human decision in the API, JSON, Markdown and review page (`packages/agent/review.py`)
- [x] Fixes scored on 16 unseen incidents, and 8 kinds of difficult evidence tested ([report](evaluation-report.md))
- [x] A small platform to break live (`demo/platform`)
- [x] Live evaluation on 18 incidents written by another model ([report](evaluation-report.md))
- [x] Self-service accounts with private workspaces, and a public demo (`apps/api/causivern_api/accounts.py`)
- [x] Zero-cost multi-provider model gateway, free pool discovery/routing, and BYOK encrypted vault (`packages/agent/`)
- [x] Level 1 submitted on 24 December 2026
- [ ] **Owner actions for Level 2:** submit on Unstop before 29 December 2026, 23:59 IST, and record results on organizer incidents if they give us any.
- [ ] A person who did not write the fix step rates the 16 fixes (`evaluations/unseen-fix-ratings.json`)

## Verified Limitations

- All incidents are synthetic. The live set was written by another model, not by an organizer, and its last run came after fixes that earlier runs prompted.
- Live results depend on which free models answer that day.
- Without a model, refutation matching is literal and generic, and dependency graphs use declared `depends_on` edges only (dangling upstream declarations are accepted and not reported separately).
- Manual assistive-technology verification (screen reader) and 200% browser zoom checks remain pending; automated keyboard/reflow/reduced-motion/axe checks pass on synthetic workspaces.
- The timed live rehearsal remains an owner/team action tracked by #24. See [demo-rehearsal.md](demo-rehearsal.md) for the detailed known-limitations list.

## Demo Sequence (Summary)

The full timed 7-minute script and fallback drill live in [demo-rehearsal.md](demo-rehearsal.md). The sequence is: problem and read-only/zero-cost guardrails; ingest an unfamiliar v1 bundle and start a run; review the evidence-grounded one-screen RCA with clickable citations; demonstrate ambiguity abstention, injection exclusion and secret masking; exercise the human review confirmation and Markdown export; show free-only pool configuration and offline replay fallback; close with measured evaluation results, security verification and explicit limitations.

## Presentation Slide Outline

1. **Problem:** Noisy data-platform alerts, unsafe ad-hoc automation, ungrounded AI guesses.
2. **Core Guarantee:** Strictly read-only systems, even after human approval. Zero execution tools.
3. **Architecture:** Contract-first v1 pipeline (`BundleAdapter` -> `ReadOnlyEvidenceTools` -> `Detect/Playbooks/Refute` -> `Timeline/BlastRadius` -> `ApprovalPackage` + `RunTrace`).
4. **How it reasons:** Competing hypotheses, searches that could prove or refute them, a quote behind every claim, code that checks each quote, one retry, and playbooks for all nine classes as the fallback.
5. **Security & Trust:** Redaction before persistence/model/export, SHA-256 integrity hashes, prompt-injection flagging, honest abstention (`<= 0.5` confidence) with missing evidence.
6. **Zero-Cost Model Portability:** Free-only pools (NVIDIA, Groq, Gemini, OpenRouter `:free`), conservative budgets, offline CI fallback with no paid escalation.
7. **Evidence-Backed Demo:** Run `scripts/demo_replay.py` (or live API) on `pipeline-oom`, `ambiguous-two-candidates`, `injection-in-log`, and `secret-in-log`.
8. **Measured Results & Honest Limits:** 18 incidents written by another model: 15/17 on the first run and 17/18 on the submitted code, against 5/18 for the playbooks alone. Class 11 of 18. Fixes: right place 16/16, needed change 12/16. Say that all incidents are synthetic.
