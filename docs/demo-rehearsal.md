# Demo Runbook (#24)

Target runtime: **7 minutes** (+ 3 minutes Q&A). Always keep the offline synthetic replay ready in a second terminal so a network or provider outage never stalls the demo.

**Prerequisites:** preflight and replay scripts are available. Live UI segments need an account: create one at `/signup`. Otherwise, demonstrate the authenticated API and exported packages. The live site investigates with free models and falls back to the offline playbooks when none answers.

## Pre-Demo Checklist (T-15 min)

- [ ] Confirm `main` includes the desired PRs and run `uv run python scripts/verify_submission.py`.
- [ ] Run the demo readiness check: `uv run python scripts/demo_preflight.py`. It verifies required owner-ready deliverables exist and replays every default offline fallback scenario into a temporary directory with offline labeling, without network calls or repository writes.
- [ ] Pre-generate offline fallback artifacts: `uv run python scripts/demo_replay.py --out data/demo-replay`. Choose a new or empty output directory for each replay.
- [ ] Set an ephemeral API token in your shell: `export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"`.
- [ ] Verify no real credentials, `.env` contents, or private data appear in terminal history, screenshots, or browser tabs.
- [ ] Confirm `docker compose down` is ready for post-demo cleanup (all services use `restart: "no"`).

## Timed Demo Script (7:00)

| Window | Segment | What to Show | Exact Proof Point |
|---|---|---|---|
| `0:00–0:45` | Problem & guardrails | Show `README.md` / design diagram | Strictly read-only investigated systems, even after human approval; zero-cost local stack. |
| `0:45–2:00` | Ingest & investigate | Upload an unfamiliar v1 bundle in the workspace (or via `POST /incidents` and `POST /incidents/{id}/runs`) | Deterministic `BundleAdapter` + bounded `ReadOnlyEvidenceTools`; returns `201` for the incident and `202` with a validated `Run` through the CSRF-checked server-side proxy. |
| `2:00–3:30` | Evidence-grounded RCA | Open the workspace (`http://localhost:3000`) | One-screen summary (outcome, severity, class, confidence meter), visual + textual causal chain, clickable evidence jump links with SHA-256 provenance. |
| `3:30–4:30` | Security & honesty | Ingest and start runs for `ambiguous-two-candidates`, `injection-in-log`, and `secret-in-log` | Ambiguous case abstains (`confidence <= 0.5`) with missing evidence. With live models it can name a cause at about 60% instead ([a recorded example](evidence/README.md)), so show the recorded offline run, or say so; instruction-like log flagged & excluded from causes; secrets masked before persistence/export. |
| `4:30–5:45` | Human review gate | Use a verified partial run to show disabled approval, then approve/reject a `complete` run & export Markdown | The fix with its reason, patch check and rollback; `ReviewPanel` confirmation step; the decision, reviewer and reason in the export; replay-safe UUID `idempotency_key`, stale revision `409`, escaped Markdown download (`package.md`). |
| `5:45–6:30` | Zero-cost resilience | Show `docs/model-pool.md` & fallback drill | Show standalone free-only model pool configuration and offline synthetic replay (`manifest.json`). |
| `6:30–7:00` | Evaluation & limits | Summarize `docs/evaluation-report.md` and `docs/security-verification.md` | The measured figures in the evaluation report (`15/15` valid packages, `40/40` cited claims, `0` secret leaks, as counted by `verify_submission.py`), the adversarial synthetic suite (`10/10` passing cases), and explicit small-sample/independent-held-out limitations. |

## Offline Fallback Drill

If the live API or an optional free LLM provider fails during the presentation:

1. Switch to the pre-generated `data/demo-replay/` directory (`manifest.json` + `.offline-replay.package.json` + `.offline-replay.trace.json` + `.offline-replay.package.md`). Its manifest marks every artifact as offline synthetic.
2. Do not use the Next.js UI's default fixture view as the fallback: it is not labelled as offline output. State explicitly that the replay shows **`OFFLINE SYNTHETIC REPLAY`** output, and never present recorded fixtures as live inference.
3. Run `uv run python scripts/demo_preflight.py` if time allows; it checks deliverable presence and validates the labeled offline replay into a temporary directory without touching `data/demo-replay/`.

## Live breakable platform drill

A synthetic parcel pipeline can be broken on purpose without any cloud service or prewritten logs:

```bash
uv run python -m demo.platform reset
uv run python -m demo.platform run
uv run python -m demo.platform break wrong-join
uv run python -m demo.platform investigate
```

Then show the guard. This is the strongest minute of the demo:

```bash
uv run python -m demo.platform install-guard
uv run python -m demo.platform break wrong-join   # stopped before anything is loaded
```

If the package has no guard, run `investigate` once more: free models vary. `wrong-join` and `memory-limit` get one, the other two faults do not.

The four faults (`renamed-field`, `wrong-join`, `expired-credential`, `memory-limit`) fail the real check and write an alert; `planned-maintenance` is a false alarm. `investigate` packs only the exported files and starts the existing CLI. See [demo/platform/README.md](../demo/platform/README.md) for all choices and test instructions.

## Q&A Grounding Notes

Use these answers with the linked artifacts; avoid claims beyond the verified evidence.

- **Does approval change production systems?** No. Approval records a human decision only; investigated systems stay strictly read-only at every stage, and no execution, shell, arbitrary SQL, or unrestricted HTTP tool exists. See [design-document.md](design-document.md) and [requirements.md](requirements.md).
- **Is anything paid or billed?** No. Default operation is an offline CPU-only stack requiring no credentials. The optional model pool is free-only with conservative caps and no silent paid fallback; exhausted quota or repeated failures emit an honest `partial` package with missing evidence. See [zero-cost.md](zero-cost.md) and [model-pool.md](model-pool.md).
- **How are diagnostic claims grounded?** Every claim cites retrieved evidence IDs validated by the v1 Pydantic contracts; unknown evidence IDs are rejected. The submission preflight (`scripts/verify_submission.py`) reports `40/40` cited claims across the synthetic scenarios. See [design-document.md](design-document.md) and [evaluation-report.md](evaluation-report.md).
- **What happens with prompt injection, secrets, or ambiguity?** Instruction-like records are flagged and excluded from cause evidence; ambiguous or contradicted leading hypotheses abstain with missing evidence; recognized credentials are redacted across nested/padded JSON keys, duplicate-key input fails closed, and exports are secret-scanned. See [security-verification.md](security-verification.md) and `evaluations/adversarial.py`.
- **Does it work on truly unseen incidents?** Other AI models wrote two sets from the problem statement alone. On the first try the root component was right in `15/17` and `17/19`, so `32/36`. The second set was written after we froze the code. The `15`-scenario offline suite is our own regression check, not proof of generalization. Organizer or third-party incidents are still required before claiming real-world accuracy. See [evaluation-report.md](evaluation-report.md) and [evidence](evidence/README.md).
- **Why should the same failure not come back?** Causivern leaves a guard: a small check in plain code, proven on the incident's own records, that a person installs. It stops the same failure. On new forms of a failure it stopped `16/30`, so it does not replace tests. See [guards.md](guards.md).
- **What if the network or a free provider fails during the demo?** Use the pre-generated offline replay fallback above, and state clearly that it is offline synthetic output rather than live inference. Live model calls are optional and never required for the deterministic investigation demo.
- **How are new failure classes handled?** Nine generic playbooks cover the official classes and an `unknown` fallback handles new signatures, returning `partial` with missing evidence rather than looking up incident-specific answers. See [design-document.md](design-document.md).
- **What about accessibility?** Automated keyboard, reflow, focus, reduced-motion and axe checks pass on synthetic workspaces; a manual screen-reader pass remains a known limitation. See [ACCESSIBILITY.md](../ACCESSIBILITY.md) and issues #20/#33.
- **Where are the presentation and demo video?** Both are published in [level1-submission.md](level1-submission.md) and linked from the [README](../README.md): the [24-slide presentation](https://drive.google.com/file/d/1ZnIetctB1zVTdMOwoIK0qj48nnoUp5XJ/view) and the [5 min 48 s demonstration video](https://drive.google.com/file/d/1XbePSc-RWpRxFQg5wtdY1WBYX-qiTdiZ/view).

## Known Limitations to State Explicitly

- The 15 offline synthetic scenarios and playbook signatures were authored in the same repository. The 18 live synthetic incidents were authored independently by another model from the problem statement alone, not by an organizer; organizer/third-party bundle evaluation remains pending.
- Offline deterministic latencies are not LLM inference latencies. Live free-pool numbers in [model-pool.md](model-pool.md) are single synthetic probes and depend on provider availability and quotas at the time.
- Refutation matching is literal and generic; semantic contradiction handling awaits a model-assisted pass.
- Dependency graphs hold declared `depends_on` edges, plus links a model read from quoted records. Cycles, incomplete reads, and an origin with no declared connections are reported as limits; declared edges pointing to an upstream component with no retrieved record are accepted and not reported separately.
- Manual assistive-technology verification (screen reader) and live external provider discovery remain outside offline CI.
- The legacy single-worker API must run with one worker; multi-worker scoped deployments require the durable quota ledger and matching per-account policy.

## Offline Dry-Run Verification (2026-12-21)

The following credential-free commands were run from this checkout on `main` (`6a7f090`) as an offline check, not a timed live rehearsal:

- `python scripts/verify_submission.py` → `ok: true`, 15 scenarios, 40/40 claims cited, 0 secret leaks, all gates true.
- `python scripts/demo_preflight.py` → `ok: true`, no missing deliverables, no replay issues, 6 default fallback scenarios validated.
- `python evaluations/run_offline.py` → 15/15 schema valid, 40/40 cited claims, accuracy 1.0, 0 secret leaks.
- `python evaluations/adversarial.py` → `10/10` passed, 0 failed.
- `python scripts/check_docs.py` → repository documentation checks passed.

The same offline commands were run again on 29 December 2026 on the submitted code (`46b6669`), with the same results. The replay exported all 6 scenarios without a network in under a second. No timed live rehearsal was recorded: Level 2 is judged from the submission, and the final uses a new problem statement and a new project.

## Final Deliverables Checklist

- [x] Working source repository with one-command Compose setup and offline replay script
- [x] Versioned JSON & readable Markdown packages for practice/evaluation incidents
- [x] Design document (<= 4 pages) (`docs/design-document.md`)
- [x] Measured evaluation report & limitations (`docs/evaluation-report.md`)
- [x] Models, versions, prompts, config, tool inventory & usage declaration (`docs/usage-declaration.md`)
- [x] Security & resilience verification report (`docs/security-verification.md`, issue #21 merged in #71)
- [x] Presentation and demonstration video links published ([level1-submission.md](level1-submission.md))
- [ ] Independent organizer/third-party bundle results recorded when supplied (issues #16/#23)
- [x] Offline fallback drill run on the submitted code (29 December 2026)
