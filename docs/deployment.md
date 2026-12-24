# Zero-Cost Deployment, Offline Replay and Recovery (#22)

Causivern runs completely free on a local CPU-only machine. No billing account, paid model, paid database, or external telemetry service is required.

## 1. One-Command Local Compose Setup

All services in [compose.yaml](../compose.yaml) use `restart: "no"` and bind strictly to `127.0.0.1` so nothing exposes externally or restarts automatically on boot.

```bash
export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
# Optional: the operator password for http://localhost:3000/settings, and encrypted provider keys there.
export CAUSIVERN_WEB_ACCESS_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
export CAUSIVERN_VAULT_KEY="$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
docker compose up --build
```

- Web UI: `http://localhost:3000`. Create an account at `/signup`; it is stored in your local database.
- API health: `http://localhost:8000/health`
- Protected OpenAPI schema: `curl -H "Authorization: Bearer $CAUSIVERN_API_TOKEN" http://localhost:8000/openapi.json`

Stop the stack cleanly when finished (named volumes `postgres-data` and `api-data` are retained for the next session):

```bash
docker compose down
```

Compose runs the scoped API (`create_scoped_app_from_env`, as in `render.yaml`). Every account gets its own workspace. The operator has one more, `local`, whose bearer token is `CAUSIVERN_API_TOKEN`. The token may contain any printable ASCII character except spaces. Incidents, runs and checkpoints live in the `api-data` volume, and so do the encrypted provider vault and quota ledger when `CAUSIVERN_VAULT_KEY` is set. The web service reaches it at `http://api:8000` on the private Compose network; Compose sets `CAUSIVERN_COMPOSE_NETWORK=1` to permit that exact origin. Other deployments allow plain HTTP only to loopback. Keep the vault key stable across restarts in protected, ignored local configuration to retain access to existing encrypted keys. The operator opens `/settings` as `reviewer` with `CAUSIVERN_WEB_ACCESS_TOKEN` (16+ characters, different from the API token), and then sees the `local` workspace while no account is signed in. If you browse from another origin, set `CAUSIVERN_WEB_ORIGIN` to it. Without `CAUSIVERN_API_TOKEN` the API refuses to start ("CAUSIVERN_WORKSPACE_TOKENS is not configured"); without `CAUSIVERN_WEB_ACCESS_TOKEN` only `/settings` is closed. `docker compose down` works without either.

An `api-data` volume from the earlier single-token Compose API keeps working: at startup its incidents, runs, reviews and idempotency keys are copied into the `local` workspace. The old tables are left unchanged, and a repeated start adds nothing.

To let a free model investigate, also export `CAUSIVERN_FREE_MODELS=1` and at least one of `GROQ_API_KEY`, `GEMINI_API_KEY` or `OPENROUTER_API_KEY`. Without them the playbooks answer offline.

Without `CAUSIVERN_API_URL` and `CAUSIVERN_API_TOKEN` (for example `pnpm dev` with no API), the workspace displays clearly labeled synthetic fixtures. With both set on the server, it lists live incidents and runs through authenticated server-side proxy routes; browser code never receives the API token.

## 2. Offline Synthetic Replay (Zero Credentials)

Generate validated JSON packages, traces, Markdown reports, and a clearly labeled `manifest.json` from the built-in synthetic scenarios without starting any external service or using any API key:

```bash
uv run python scripts/demo_replay.py --out data/demo-replay
```

Pass `--scenario <name>` (repeatable) to replay specific cases. Choose a new or empty output directory. JSON artifact filenames explicitly contain `offline-replay`; the accompanying manifest identifies the replay mode and preserves the validated JSON contracts. Every exported Markdown file and `manifest.json` carries the explicit banner: `OFFLINE SYNTHETIC REPLAY`.

## 3. Free Quotas, Failover and Fallback Policy

- **Offline fallback:** When no model keys are configured (default in CI and local demos), the deterministic `playbook-v1` investigator runs cleanly with zero model calls and zero network sockets.
- **Optional free model pool:** For the standalone pool smoke scripts, configure verified free/non-billable accounts in an ignored `.env.model-pool.json` copied from [config/free-model-pool.example.json](../config/free-model-pool.example.json). See [model-pool.md](model-pool.md) for discovery and failover rules. The scoped Run API can use durable checkpoints, but external model inference requires the durable quota store and an approved BYOK policy.
- **No paid fallback:** On HTTP `429`, timeout, or exhausted quota, the pool rotates strictly to another approved free account or emits an honest `partial` package with missing evidence. Never enable paid overage on upstream provider accounts.

## 4. Backup, Restart and Recovery

- **SQLite state:** The API persists sanitized incidents, runs, revisions, reviews, and idempotency keys in `CAUSIVERN_DB_PATH` (default `data/causivern.sqlite3`) alongside its owner-only HMAC fingerprint key (`<db>.key`). Stop the API before copying the database, its journal/WAL sidecars if present, and the key. Back up **the files together** to preserve bundle conflict/idempotency fingerprints across restores.
- **Permissions:** Both files and their parent directory must remain owner-controlled (`0o600` files, `0o700` directory, no symlinks).
- **Compose backup:** Stop the stack with `docker compose down`. Copy the complete `api-data` named volume (including database, key and any sidecars) using a local backup container or Docker volume backup tools. Restore into the same project volume with owner-only permissions before starting the API. Native installations use the host path above.
- **Reset local state:** Explicitly authorize deletion of the intended database and key after backing them up. For Compose, identify the actual volume using `docker volume ls --filter label=com.docker.compose.volume=api-data` and the project label. Remove only that volume after stopping its stack; do not remove other volumes.
- **Optional free hosting:** Any hosted synthetic demo must use strictly synthetic bundles, free-tier quotas with paid upgrades disabled, HTTPS, and server-side secrets only. Do not deploy with real incident data unless explicitly approved by the data policy.

## 5. Multi-Worker Scoped API Factory

To launch the workspace-scoped multi-worker API with optional encrypted BYOK settings and resumable step checkpoints:

```bash
export CAUSIVERN_WORKSPACE_TOKENS='{"team-a":"REPLACE_WITH_32_CHAR_RANDOM_TOKEN"}'
export CAUSIVERN_DB_PATH="data/causivern.sqlite3"
export CAUSIVERN_CHECKPOINT_DIR="data/checkpoints"
# Optional: enable encrypted BYOK vault + operator-approved free model policy
export CAUSIVERN_VAULT_KEY="$(uv run python -c 'from causivern_agent.byok import generate_master_key; print(generate_master_key())')"
export CAUSIVERN_VAULT_PATH="data/causivern-vault.json"
export CAUSIVERN_POOL_POLICY_FILE="data/pool-policy.json"
uv run uvicorn causivern_api.multiworker:create_scoped_app_from_env --factory --app-dir apps/api
```

`CAUSIVERN_POOL_POLICY_FILE` maps each workspace ID to a list of operator-approved `PoolAccount` objects (default empty, fail-closed). Keep `CAUSIVERN_WORKSPACE_TOKENS`, `CAUSIVERN_VAULT_KEY`, and policy files strictly server-side and outside Git.

To record individual human reviewer identities on shared workspaces, configure `CAUSIVERN_PRINCIPALS` as a JSON array of `{workspace_id, actor_id, token}` objects (each token distinct and at least 12 ASCII characters):

```bash
export CAUSIVERN_PRINCIPALS='[{"workspace_id":"team-a","actor_id":"alice","token":"REPLACE_ALICE_TOKEN"},{"workspace_id":"team-a","actor_id":"bob","token":"REPLACE_BOB_TOKEN"}]'
```

When set, `CAUSIVERN_PRINCIPALS` takes full precedence over `CAUSIVERN_WORKSPACE_TOKENS`, and each review records the authenticated caller's `actor_id` (while workspace isolation remains scoped to `workspace_id`). During a rolling deploy from legacy workspace tokens to principals, include existing workspace tokens in `CAUSIVERN_PRINCIPALS` first so old and new workers accept overlapping credentials without 401s, then remove legacy tokens once all workers run the new version.

## 6. Automated Live Full-Stack Verification

Run the opt-in local smoke verifier against a real `uvicorn` scoped multi-worker API and real Next.js production server (ephemeral loopback ports and temp directories, cleaned up on exit):

```bash
CAUSIVERN_E2E_LIVE=1 uv run python scripts/verify_fullstack.py
```

The verifier builds `@causivern/web` if `.next/BUILD_ID` is absent, runs 2 uvicorn workers, configures ephemeral `CAUSIVERN_WEB_ACCESS_TOKEN`, `CAUSIVERN_WEB_ORIGIN`, and SQLite/vault/checkpoint paths, and terminates both process groups on exit.

Set CAUSIVERN_QUOTA_DB_PATH to a protected SQLite path shared by all API workers (defaults to causivern-quotas.sqlite3 alongside the run database). Keep the same per-account policy on all workers.

Set `CAUSIVERN_WEB_ORIGIN` to the exact browser origin: sign-in and every other write is refused from anywhere else. To use `/settings`, also set `CAUSIVERN_WEB_ACCESS_TOKEN` to a separate strong token and sign in with HTTP Basic as `reviewer`.

### Accounts

`POST /accounts` and `POST /sessions` need the operator token, so only the web server can call them. They return a session token that lasts 7 days, which the web server keeps in an HttpOnly cookie. That token reaches one workspace and none of the operator's routes.

| Limit | Value |
|---|---|
| Investigations per account | 30 a day, counting repeat investigations |
| Stored incidents per account | 20 MiB |
| New accounts | 30 an hour per address, 300 a day in total |
| Sign-in attempts | 10 per account and address in 15 minutes, 100 per address |

Passwords are hashed with scrypt. Emails are stored only as a fingerprint keyed with `CAUSIVERN_FINGERPRINT_KEY`, so changing that key locks every account out. Attempt limits are kept in memory for one API process. There is no password reset, email check or self-service deletion yet: to remove an account, the operator deletes its rows by `account_id` (the same value as `workspace_id`). The `x-real-ip` header must come from the hosting platform, as it does on Vercel.

## 6. Zero-cost hosted deployment (#87)

Track deployment and smoke checks in [issue #87](https://github.com/Harsha-code-per/causivern/issues/87).

- Supabase Free PostgreSQL stores incidents, runs, encrypted credentials, quota counters and checkpoints in the private `causivern` schema. Create a fresh project and use its IPv4 session pooler connection string on port 5432 with `sslmode=verify-full` and `sslrootcert=/app/apps/api/certs/supabase-root-2021.crt` in the API container. The public certificate comes from [Supabase’s CA distribution](https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt), with SHA-256 fingerprint `807025AD50D4ED219D2C9C7D299C004F824EB00CF7F65AFEF607D07B72E6CAFA`. Verify and replace it if Supabase rotates its root. Session pooling is required for checkpoint advisory locks.
- Render Free runs the scoped API from the root `render.yaml` blueprint. Set the four secret variables in the blueprint before starting the service. Generate distinct random 32-byte base64url vault and fingerprint keys with padding and keep them stable across deployments. The workspace token JSON maps workspace names to strong bearer tokens. Keep the values in the service environment only.
- Vercel Hobby serves the Next.js project in `apps/web` with the workspace lockfile. Configure `CAUSIVERN_API_URL` to the HTTPS API URL, `CAUSIVERN_API_TOKEN` to the workspace bearer token, a distinct `CAUSIVERN_WEB_ACCESS_TOKEN` (operator password), and `CAUSIVERN_WEB_ORIGIN` to the exact public HTTPS frontend origin. The operator uses `reviewer` for HTTP Basic authentication on `/settings`; everyone else creates an account.
- Set `CAUSIVERN_POOL_POLICY_JSON` to an operator-reviewed free-only account policy when model inference is needed. Otherwise the deterministic investigation path is available. Provider credentials are supplied via the encrypted BYOK interface.

The hosted database starts fresh. Local SQLite and existing files remain available to offline development. Use synthetic data for the hackathon demo. Confirm the free plans before provisioning. Render sleeps after 15 idle minutes, so every public page calls `GET /api/wake` when it opens. That route needs no password, sends no credentials, takes no input and only asks the API host for `/health`. Render's gateway refuses such calls from cloud servers while the service sleeps, so the route then answers with the host's public `/health` address and the visitor's browser requests it directly, without credentials or a referrer. The page repeats the call every 4 seconds until the host answers, for at most two minutes, then stops, so an idle tab never keeps the host awake. Also, Supabase can pause inactive free projects. Vercel Hobby is for personal, noncommercial use. See [Render Free](https://render.com/docs/free), [Supabase database connections](https://supabase.com/docs/guides/database/connecting-to-postgres), and [Vercel Hobby](https://vercel.com/docs/plans/hobby).

To keep the host awake for judging, point an uptime monitor such as UptimeRobot at `https://<api-host>/health` every 5 minutes. Render gives a workspace 750 free instance hours a month, shared by all its free services, and suspends them all when the hours run out. One service that never sleeps uses up to 744 hours, so pause the monitor after the event. See [Render's free plan](https://render.com/docs/free).

### Hosted verification

Run the offline suite with `uv run pytest`. To additionally exercise shared PostgreSQL state, set `CAUSIVERN_TEST_POSTGRES_URL` to a disposable empty PostgreSQL database and run `uv run pytest tests/test_multiworker.py tests/test_postgres.py`. Never use the hosted database as a test database.

After deployment, verify `/health`, unauthenticated API rejection, authenticated frontend access, synthetic ingestion and investigation, and persistence across an API restart. Record the deployed URLs and smoke results in issue #87.
