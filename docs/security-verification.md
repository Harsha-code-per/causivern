# Security and resilience release verification (#21)

Verification date: 2026-12-21. The owner independently reviewed the security release baseline submitted in #71, the adversarial regression changes in #73 and individual reviewer identity changes in #72. All checks below use synthetic incident bundles, ephemeral credentials and either offline mock transports or loopback servers.

## Threat model and controls

| Threat | Verified control and coverage |
| --- | --- |
| Mutation of investigated infrastructure | Connectors expose bounded read/search/list operations only; approval records a human decision. Review and investigation tests exercise the terminal and bounded revision states. |
| Untrusted logs, prompt injection and fabricated evidence | The adversarial suite requires the malicious record to be retrieved, flagged and excluded from diagnostic citations. Contracts reject unknown evidence IDs. |
| Secret exfiltration and stored credentials | Redaction covers nested/padded JSON keys, explicit secrets, duplicate keys and precision-preserving numeric serialization. Vault tests cover encryption, file permissions, write-only responses, rotation and cross-workspace isolation. |
| Guards written by a model (#134) | A guard is data, never code: a model fills in fields, and the engine only reads text. It cannot run commands, SQL or a pattern from the model. Tests cover hostile nested input (bounded at 500 readers), values that no record holds, and a guard that would stop a working version, which the contract refuses. |
| Names in records | People's email addresses are fully masked. A cloud service account keeps its short name (`loader@[REDACTED]`), because the cause is often which account lost a role; its project and domain are masked. Tests pin both. |
| SSRF and unauthorized external inference | Gateway tests cover allowlisted HTTPS destinations, private DNS/IP rejection, bounded response parsing and free-only policy. Mock model transports exercise rate limits, retry budgets, cost stops and absence of eligible accounts. |
| Concurrent or replayed decisions and starts | Tests cover workspace isolation, individual actor identity, same-actor idempotency, conflicting requests, concurrent SQLite/WAL updates and checkpoint resume. |
| Public accounts (#104, checked 2026-12-24) | Tests on SQLite and PostgreSQL cover separate workspaces for every run route, refused operator and provider-key routes, expiry, sign-out, guessing limits, the daily limit, and that no email, password or session token is stored. Web tests pin that a signed-in account never uses the operator token, and that forms and redirects cannot be driven from another site. |
| Free-tier exhaustion and restart | Durable quota regression tests cover shared reservations, midnight rollover, stale worker policy, credential rotation generation and non-clearable billing stops. Scoped API mock transport verifies a second request returns partial after the configured daily limit. |

## Reproduction and measured results

From a clean Linux checkout, install locked dependencies with `uv sync --locked` and `pnpm install --frozen-lockfile`. Run:

```bash
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked mypy
uv run --locked python evaluations/adversarial.py
uv run --locked python scripts/verify_submission.py
pnpm --filter @causivern/web test
pnpm typecheck
pnpm build
CAUSIVERN_E2E_LIVE=1 uv run --locked python scripts/verify_fullstack.py
```

The owner ran the integrated Python suite on the #72 review head: 384 tests passed, with two existing test-environment warnings. Ruff and mypy passed. The adversarial suite passed 10/10 cases. Submission preflight reported 15 synthetic scenarios, 40/40 cited claims, zero synthetic secret leaks and all configured gates passing. The real local two-worker API and production Next.js server verification in #74 passed authenticated ingestion, checkpoint persistence, export, feedback revision, stale 409, cross-origin denial and synthetic secret-leak checks. Frontend typecheck, 17 unit tests and production build passed on the #70 review branch. Its opt-in browser regression passed on a local authenticated synthetic workspace.

These results cover the tested controls and fixtures. They do not establish security against every possible input or independent generalization accuracy. Actual provider availability, external hosting and manual assistive-technology testing remain outside this local run. The author reported Windows limitations due to Unix file locking; the owner verified on Linux. Upstream free-only settings must be explicitly confirmed before provider access. No actual model provider requests or paid infrastructure were used during this review.
