# Zero-Cost Deployment, Offline Replay and Recovery (#22)

Causivern runs completely free on a local CPU-only machine. No billing account, paid model, paid database, or external telemetry service is required.

## 1. One-Command Local Compose Setup

All services in [compose.yaml](../compose.yaml) use `restart: "no"` and bind strictly to `127.0.0.1` so nothing exposes externally or restarts automatically on boot.

```bash
export CAUSIVERN_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up --build
```

- Web UI: `http://localhost:3000`
- API health: `http://localhost:8000/health`
- Protected OpenAPI schema: `curl -H "Authorization: Bearer $CAUSIVERN_API_TOKEN" http://localhost:8000/openapi.json`

Stop the stack cleanly when finished (named volumes `postgres-data` and `api-data` are retained for the next session):

```bash
docker compose down
```

Without `CAUSIVERN_API_URL` and `CAUSIVERN_API_TOKEN`, the workspace displays clearly labeled synthetic fixtures. When both are configured on the server, the same workspace lists live incidents and runs through authenticated server-side proxy routes; browser code never receives the API token.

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

For live reviewer access also set CAUSIVERN_WEB_ACCESS_TOKEN to a separate strong token and CAUSIVERN_WEB_ORIGIN to the exact browser origin. Authenticate using Basic auth username reviewer and that web token.
