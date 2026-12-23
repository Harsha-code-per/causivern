# Causivern

Evidence-driven incident intelligence for the Shaastra 2027 FedEx Hackathon.

Causivern investigates abnormal data-platform signals, reconstructs causal chains and proposes remediation for human review. Investigated systems are read-only.

**Status:** Local application foundation. Incident intelligence functionality is under development.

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
- [Offline evaluation report](docs/evaluation-report.md)
- [Usage & model declaration](docs/usage-declaration.md)
- [UI direction](docs/design.md)
- [Contributing](CONTRIBUTING.md)
- [Agent instructions](AGENTS.md)

Claim an open [issue](https://github.com/Harsha-code-per/causivern/issues), work on a feature branch and submit a pull request. Only the repository owner account merges to main, directly or through an explicitly authorized agent.

Licensed under [Apache 2.0](LICENSE).

## Web app

- Public pages: `/` (scroll story of one sample incident), `/demo` (synthetic sample workspace, read-only) and `/proof` (evaluation numbers). Everything else, `/workspace`, `/settings` and every `/api` route, needs the reviewer password.
- The landing page motion uses GSAP with ScrollTrigger (GSAP standard no-charge license) and Lenis (MIT). The server renders every section in its final state, so reduced motion and no-JS show the complete page.
- The proof numbers and the landing alert feed are generated, not typed: `python3 scripts/generate_proof.py` and `python3 scripts/generate_landing_signals.py` (each has a `--check` mode and a drift test).
- In live mode the console polls `/api/health` (reviewer-only) for the API heartbeat. The run telemetry lane replays the recorded tool events of a run; it never shows invented progress.
- Background photo: highway interchange at night by Ishan (@seefromthesky) on [Unsplash](https://unsplash.com/photos/N2HtDFA-AgM), Unsplash License.

## Local development (foundation)

Requires Docker with Compose. Launch the local API, web shell with persistent SQLite storage:

```bash
export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up --build
```

Web: http://localhost:3000 · API health: http://localhost:8000/health · API schema (bearer token required): http://localhost:8000/openapi.json · interactive docs are disabled

For the protected schema, run `curl -H "Authorization: Bearer $CAUSIVERN_API_TOKEN" http://localhost:8000/openapi.json`. When finished, run `docker compose down`. The local database volume is retained and the containers will not start automatically on boot.

For native development install Python 3.12–3.14, uv, Node 22+ and pnpm 11.13.1:

```bash
uv sync --frozen
pnpm install --frozen-lockfile
export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run uvicorn causivern_api.main:app --app-dir apps/api --reload
```

In another terminal run `pnpm dev`. To connect the web UI to a running authenticated API instead of offline synthetic fixtures, set `CAUSIVERN_API_URL` (e.g. `http://127.0.0.1:8000`) and `CAUSIVERN_API_TOKEN` in the web server environment; both stay strictly server-side and are never sent to the browser. In live mode, reviewers can upload a v1 JSON incident bundle (max 4 MiB through the web proxy, under Vercel Hobby’s 4.5 MB request limit) and start a read-only investigation directly from the workspace UI via CSRF-checked server-side proxies (`POST /api/incidents` and `POST /api/incidents/[incidentId]/runs`). Every `/api` proxy route checks reviewer auth itself, and every write also checks the origin, so loosening `apps/web/proxy.ts` never exposes them; `apps/web/lib/route-guards.test.ts` fails if a route lacks the auth check. Set a separate CAUSIVERN_WEB_ACCESS_TOKEN (at least 16 characters), sign in as reviewer using that token, and set CAUSIVERN_WEB_ORIGIN to the exact web origin. Use HTTPS outside loopback. The legacy API must run with a single worker. The API keeps state in `CAUSIVERN_DB_PATH` (default `data/causivern.sqlite3`); delete that file to reset local data. Check with `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `pnpm contracts:check`, `pnpm --filter @causivern/web test`, `pnpm typecheck`, `pnpm build` and `python3 scripts/check_docs.py`. Default pytest coverage uses synthetic fixtures and blocks Python network sockets; the opt-in live model smoke command and explicit local integration checks are documented separately. No credentials are needed for the foundation.
