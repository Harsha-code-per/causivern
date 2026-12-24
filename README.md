# Causivern

Evidence-driven incident intelligence for the Shaastra 2027 FedEx Hackathon.

When a data pipeline breaks, the alert usually fires far from the cause. Causivern traces an incident back to the change that started it, shows the record behind every step, and proposes a fix for a person to approve. It only ever reads. It runs on free models at no cost.

**Live site:** https://causivern.vercel.app

| Tested on 18 incidents another model wrote | Right component | Right failure class |
|---|---:|---:|
| Playbooks only, no model | 5 of 18 | 5 of 18 |
| Causivern, first live run | 15 of 17 | 8 of 17 |
| Causivern, current code | 18 of 18 | 12 of 18 |

The last row came after fixing bugs that the earlier runs exposed. [How this was measured](docs/evaluation-report.md).

## Try it

```bash
uv sync --frozen
uv run python -m causivern_agent PATH_TO_INCIDENT --out result
```

`PATH_TO_INCIDENT` can be a folder of logs, configs and exports, a zip, or a JSON file. It writes `package.json`, `package.md` and `trace.json`. Set any of `GROQ_API_KEY`, `GEMINI_API_KEY` or `OPENROUTER_API_KEY` (all have free tiers) and `CAUSIVERN_FREE_MODELS=1` to investigate with models. That setting is your statement that the accounts are free-only, with no paid overage, and may receive masked incident records. Without it, no model is called and the offline playbooks are used.

Recorded runs, with approval packages and reasoning traces: [docs/evidence](docs/evidence/README.md).

## How it works

1. **Read.** Read-only tools collect the records. Secrets are masked, and text that looks like an instruction is set aside.
2. **Ask.** A model lists competing explanations and the searches that could prove or refute each one.
3. **Test.** Causivern runs those searches and the model diagnoses, quoting a record for every claim.
4. **Check.** Code confirms each quote is really in the record. If the cause is not proven, Causivern withholds it and says what is missing.
5. **Decide.** A person approves, rejects or asks for more. Nothing is ever applied.

[Add a failure class or a new format](docs/investigation.md).

## Start here

- [Competition requirements](docs/requirements.md)
- [Architecture and contracts](docs/architecture.md)
- [Versioned wire contracts](docs/contracts.md)
- [Incident bundle format](docs/bundles.md)
- [Delivery plan and claimable work](docs/backlog.md)
- [Zero-cost operation](docs/zero-cost.md)
- [Deployment, offline replay & recovery](docs/deployment.md)
- [Free model discovery and routing](docs/model-pool.md)
- [Design document (≤4 pages)](docs/design-document.md)
- [Evaluation report](docs/evaluation-report.md)
- [Usage & model declaration](docs/usage-declaration.md)
- [UI direction](docs/design.md)
- [Contributing](CONTRIBUTING.md)
- [Agent instructions](AGENTS.md)

Claim an open [issue](https://github.com/Harsha-code-per/causivern/issues), work on a feature branch and submit a pull request. Only the repository owner account merges to main, directly or through an explicitly authorized agent.

Licensed under [Apache 2.0](LICENSE).

## Web app

- Public pages: `/` (one recorded incident, told from its alert back to its cause), `/demo` (recorded agent runs, read-only) and `/proof` (results). `/workspace`, `/settings` and every `/api` route need the reviewer password.
- The server sends every page complete, so reduced motion, older browsers and no JavaScript still show everything. Motion is native CSS plus one scroll-driven clock; there is no animation library.
- Results and demo runs are generated, not typed: `uv run python scripts/generate_proof.py` and `uv run python scripts/generate_recorded_runs.py`. Both have a `--check` mode that the tests run.
- An investigation runs in the background and its page shows each step as the API records it. Polling stops when the page is hidden or the run ends, so an idle tab never keeps the free API awake.
- Background photo: highway interchange at night by Ishan (@seefromthesky) on [Unsplash](https://unsplash.com/photos/N2HtDFA-AgM), Unsplash License.

## Run the web app and API

Requires Docker with Compose. Launch the scoped API (the same one the hosted deployment runs) and the live reviewer workspace, with persistent SQLite storage:

```bash
export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export CAUSIVERN_WEB_ACCESS_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
# Optional: enables encrypted model-provider keys on the Providers page.
# Generate once and retain the same key securely across restarts.
export CAUSIVERN_VAULT_KEY="$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
docker compose up --build
```

Web: http://localhost:3000 · API health: http://localhost:8000/health · API schema (bearer token required): http://localhost:8000/openapi.json · interactive docs are disabled

Open http://localhost:3000 and sign in as `reviewer` with `$CAUSIVERN_WEB_ACCESS_TOKEN` to upload a v1 bundle, run an investigation and review it. Without `CAUSIVERN_API_TOKEN` the API refuses to start ("CAUSIVERN_WORKSPACE_TOKENS is not configured"); without `CAUSIVERN_WEB_ACCESS_TOKEN` the workspace answers 503. For the protected schema, run `curl -H "Authorization: Bearer $CAUSIVERN_API_TOKEN" http://localhost:8000/openapi.json`. When finished, run `docker compose down`. The local database volume is retained and the containers will not start automatically on boot.

For native development install Python 3.12–3.14, uv, Node 22+ and pnpm 11.13.1:

```bash
uv sync --frozen
pnpm install --frozen-lockfile
export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run uvicorn causivern_api.main:app --app-dir apps/api --reload
```

In another terminal run `pnpm dev`. To connect the web UI to a running authenticated API instead of offline synthetic fixtures, set `CAUSIVERN_API_URL` (e.g. `http://127.0.0.1:8000`) and `CAUSIVERN_API_TOKEN` in the web server environment; both stay strictly server-side and are never sent to the browser. In live mode, reviewers can upload an incident as any JSON export (max 4 MiB through the web proxy, under Vercel Hobby’s 4.5 MB request limit) and start a read-only investigation directly from the workspace UI via CSRF-checked server-side proxies (`POST /api/incidents` and `POST /api/incidents/[incidentId]/runs`). Every `/api` proxy route checks reviewer auth itself, and every write also checks the origin, so loosening `apps/web/proxy.ts` never exposes them; `apps/web/lib/route-guards.test.ts` fails if a route lacks the auth check. Set a separate CAUSIVERN_WEB_ACCESS_TOKEN (at least 16 characters), sign in as reviewer using that token, and set CAUSIVERN_WEB_ORIGIN to the exact web origin. Use HTTPS outside loopback. The legacy API must run with a single worker. The API keeps state in `CAUSIVERN_DB_PATH` (default `data/causivern.sqlite3`); delete that file to reset local data. Check with `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `pnpm contracts:check`, `pnpm --filter @causivern/web test`, `pnpm typecheck`, `pnpm build` and `python3 scripts/check_docs.py`. Default pytest coverage uses synthetic fixtures and blocks Python network sockets; the opt-in live model smoke command and explicit local integration checks are documented separately.
