# Final Demo and Rehearsal Runbook (#24)

Target runtime: **7 minutes** (+ 3 minutes Q&A). Always keep the offline synthetic replay ready in a second terminal so a network or provider outage never stalls the demo.

**Prerequisites:** preflight and replay scripts are available. Live UI segments require the authenticated reviewer workspace and a configured reviewer session. Otherwise, demonstrate the authenticated API and exported packages. The live API uses deterministic investigation; model routing is a standalone capability.

## Pre-Demo Checklist (T-15 min)

- [ ] Confirm `main` includes the desired PRs and run `uv run python scripts/verify_submission.py`.
- [ ] Pre-generate offline fallback artifacts: `uv run python scripts/demo_replay.py --out data/demo-replay`. Choose a new or empty output directory for each replay.
- [ ] Set an ephemeral API token in your shell: `export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"`.
- [ ] Verify no real credentials, `.env` contents, or private data appear in terminal history, screenshots, or browser tabs.
- [ ] Confirm `docker compose down` is ready for post-demo cleanup (all services use `restart: "no"`).

## Timed Demo Script (7:00)

| Window | Segment | What to Show | Exact Proof Point |
|---|---|---|---|
| `0:00–0:45` | Problem & guardrails | Show `README.md` / design diagram | Strictly read-only investigated systems, even after human approval; zero-cost local stack. |
| `0:45–2:00` | Ingest & investigate | `POST /incidents` with an unfamiliar v1 bundle, then `POST /incidents/{id}/runs` | Deterministic `BundleAdapter` + bounded `ReadOnlyEvidenceTools`; returns `202` with validated `Run`. |
| `2:00–3:30` | Evidence-grounded RCA | Open the Reviewer UI (`http://localhost:3000`) | One-screen summary (outcome, severity, class, confidence meter), visual + textual causal chain, clickable evidence jump links with SHA-256 provenance. |
| `3:30–4:30` | Security & honesty | Ingest and start runs for `ambiguous-two-candidates`, `injection-in-log`, and `secret-in-log` | Ambiguous case abstains (`confidence <= 0.5`) with missing evidence; instruction-like log flagged & excluded from causes; secrets masked before persistence/export. |
| `4:30–5:45` | Human review gate | Use a verified partial run to show disabled approval, then approve/reject a `complete` run & export Markdown | `ReviewPanel` confirmation step, replay-safe UUID `idempotency_key`, stale revision `409`, escaped Markdown download (`package.md`). |
| `5:45–6:30` | Zero-cost resilience | Show `docs/model-pool.md` & fallback drill | Show standalone free-only model pool configuration and offline synthetic replay (`manifest.json`). |
| `6:30–7:00` | Evaluation & limits | Summarize `docs/evaluation-report.md` | The measured figures in that report (`15/15` valid packages, `40/40` cited claims, `0` secret leaks, as counted by `verify_submission.py`); explicitly state small synthetic sample size and need for independent held-out bundles. |

## Offline Fallback Drill

If the live API or an optional free LLM provider fails during the presentation:
1. Switch to the pre-generated `data/demo-replay/` directory (`manifest.json` + `.package.json` + `.package.md`). Its manifest marks every artifact as offline synthetic.
2. Do not use the Next.js UI's default fixture view as the fallback: it is not labelled as offline output. State explicitly that the replay shows **`OFFLINE SYNTHETIC REPLAY`** output, and never present recorded fixtures as live inference.

## Final Deliverables Checklist

- [ ] Working source repository with one-command Compose setup and offline replay script
- [ ] Versioned JSON & readable Markdown packages for practice/evaluation incidents
- [ ] Design document (<= 4 pages) (`docs/design-document.md`)
- [ ] Measured evaluation report & limitations (`docs/evaluation-report.md`)
- [ ] Models, versions, prompts, config, tool inventory & usage declaration (`docs/usage-declaration.md`)
- [ ] Security & resilience verification report (`#21`, assigned to `Cholan-kinnera`)
- [ ] Live rehearsal completed with actual timing recorded by the team before finals (January 5, 2027)
