# Breakable synthetic parcel platform

A small synthetic parcel data pipeline in plain Python and SQLite, with no cloud services or extra dependencies. It is separate from the investigator: Causivern reads only a zip packed from `export/`.

Run these commands from the repository root. Runtime files go to `data/demo-platform/` (ignored by git); add `--root DIR` after the subcommand to use another directory.

## Reset

```bash
uv run python -m demo.platform reset
```

## Run

```bash
uv run python -m demo.platform run
```

Receives shipment events, loads them, runs the SQL transform, publishes the daily table, and checks freshness and completeness. A healthy run passes; a failed check writes `export/alerts/parcel-daily-alert.json` and exits 1.

## Break

```bash
uv run python -m demo.platform break renamed-field
uv run python -m demo.platform break wrong-join
uv run python -m demo.platform break expired-credential
uv run python -m demo.platform break memory-limit
uv run python -m demo.platform break planned-maintenance
```

Each command resets the platform, applies one choice, and runs the pipeline. The four faults fail the check for real; `planned-maintenance` also raises a check alert and is a false alarm for the investigator to recognise. The choice and its label stay in runtime control state outside `export/`; exported logs, history, metrics, configuration, SQL, changes and alerts never name it.

## Investigate

```bash
uv run python -m demo.platform investigate
```

Packs the current `export/` folder into `data/demo-platform/incident.zip` and starts the existing `python -m causivern_agent` CLI on that archive. It writes `package.json`, `trace.json` and `package.md` to `data/demo-platform/report/`. Without free model keys the CLI uses its offline deterministic playbooks; set `CAUSIVERN_FREE_MODELS=1` with free provider keys to use models. The existing investigator CLI targets Linux; on Windows use WSL or Linux for `investigate`.

## Install the guard and break it again

```bash
uv run python -m demo.platform install-guard
uv run python -m demo.platform break wrong-join
```

`install-guard` copies the [guard](../../docs/guards.md) from the last report into `data/demo-platform/guards/`. Every later run checks the SQL and settings against it before anything is loaded, without a model. A stopped run exits 3. `break` keeps installed guards and `reset` removes them. A report has a guard only when free models are on and code could prove one. Do not expect one for `renamed-field`, which changes the arriving data and not a file, or for `expired-credential`, because the credentials are masked.

## Test

```bash
uv run pytest tests/test_demo_platform.py
```
