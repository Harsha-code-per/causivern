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

To connect the web UI directly to the live API in native dev mode, set server-only environment variables (`CAUSIVERN_API_URL=http://127.0.0.1:8000` and `CAUSIVERN_API_TOKEN=<same token>`) before starting `pnpm dev`. Never prefix the token with `NEXT_PUBLIC_`.

## 2. Offline Synthetic Replay (Zero Credentials)

Generate validated JSON packages, traces, Markdown reports, and a clearly labeled `manifest.json` from the built-in synthetic scenarios without starting any external service or using any API key:

```bash
uv run python scripts/demo_replay.py --out data/demo-replay
```

Pass `--scenario <name>` (repeatable) to replay specific cases. Every exported Markdown file and `manifest.json` carries the explicit banner: `OFFLINE SYNTHETIC REPLAY`.

## 3. Free Quotas, Failover and Fallback Policy

- **Offline fallback:** When no model keys are configured (default in CI and local demos), the deterministic `playbook-v1` investigator runs cleanly with zero model calls and zero network sockets.
- **Optional free model pool:** Configure verified free/non-billable accounts in an ignored `.env.model-pool.json` copied from [config/free-model-pool.example.json](../config/free-model-pool.example.json). See [model-pool.md](model-pool.md) for discovery and failover rules.
- **No paid fallback:** On HTTP `429`, timeout, or exhausted quota, the pool rotates strictly to another approved free account or emits an honest `partial` package with missing evidence. Never enable paid overage on upstream provider accounts.

## 4. Backup, Restart and Recovery

- **SQLite state:** The API persists sanitized incidents, runs, revisions, reviews, and idempotency keys in `CAUSIVERN_DB_PATH` (default `data/causivern.sqlite3`) alongside its owner-only HMAC fingerprint key (`<db>.key`). Back up **both files together** to preserve bundle conflict/idempotency fingerprints across restores.
- **Permissions:** Both files and their parent directory must remain owner-controlled (`0o600` files, `0o700` directory, no symlinks).
- **Reset local state:** Stop the API or Compose stack, remove `data/causivern.sqlite3` and `data/causivern.sqlite3.key` (or `docker volume rm causivern_api-data` for Compose), then restart.
- **Optional free hosting:** Any hosted synthetic demo must use strictly synthetic bundles, free-tier quotas with paid upgrades disabled, HTTPS, and server-side secrets only. Do not deploy with real incident data unless explicitly approved by the data policy.
