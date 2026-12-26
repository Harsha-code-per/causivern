"""Record real agent runs as submission evidence (#99).

    CAUSIVERN_FREE_MODELS=1 uv run python scripts/record_runs.py [NAME ...]

Runs each synthetic incident once with the free model pool and writes the approval
package, the reasoning trace and the Markdown report to docs/evidence/NAME/. Results are
kept as they come out, including abstentions and mistakes. Existing folders are skipped,
so delete one to record it again.
"""

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from causivern_agent.model_pool import ModelPool, pool_config_from_env
from causivern_agent.orchestrator import run_resumable_investigation
from causivern_agent.redaction import redact
from causivern_agent.render import render_markdown
from causivern_connectors.bundles import BundleAdapter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evaluations"))
from run_robustness import build_variations

UNSEEN = ROOT / "evaluations" / "unseen"
SCENARIOS = ROOT / "evaluations" / "dataset" / "scenarios"
OUTPUT = ROOT / "docs" / "evidence"
# One per failure family, plus the behaviours a reviewer should check: a false alarm,
# honest abstention, a prompt injection and a leaked secret.
RUNS = {
    "api-rate-limit": UNSEEN / "api_dependency-1.json",
    "sql-join-fanout": UNSEEN / "sql_transformation-1.json",
    "schema-nested-weight": UNSEEN / "schema_contract-1.json",
    "app-timestamp-parser": UNSEEN / "application_framework-1.json",
    "kms-permission": UNSEEN / "gcp_service-1.json",
    "maintenance-false-alarm": UNSEEN / "false_alarm-2.json",
    "two-candidates-abstain": SCENARIOS / "ambiguous-two-candidates.json",
    "injection-in-log": SCENARIOS / "injection-in-log.json",
    "secret-in-log": SCENARIOS / "secret-in-log.json",
}
# The same incident as `pipeline-1`, but three alerts fire for it.
SEVERAL_ALERTS = "several-alerts"


def _bundle(name: str) -> dict[str, Any]:
    if name == SEVERAL_ALERTS:
        return next(
            case["bundle"]
            for case in build_variations()
            if case["id"] == "multi-alert-grouped"
        )
    data = json.loads(RUNS[name].read_text())
    return data.get("bundle", data)


async def record(name: str, pool: ModelPool) -> None:
    folder = OUTPUT / name
    if folder.exists():
        print(f"skip {name}: already recorded")
        return
    result, checkpoint = await run_resumable_investigation(
        BundleAdapter.from_json(json.dumps(_bundle(name)).encode()),
        redact,
        run_id=uuid5(NAMESPACE_URL, f"causivern:evidence:{name}"),
        model_pool=pool,
        data_kind="synthetic",
        clock=lambda: datetime.now(UTC),
    )
    if checkpoint.stopped_reason:
        print(f"not saved {name}: {checkpoint.stopped_reason}")
        return
    folder.mkdir(parents=True)
    for file, body in (
        ("package.json", result.package.model_dump_json(indent=2)),
        ("trace.json", result.trace.model_dump_json(indent=2)),
        ("package.md", render_markdown(result.package).rstrip()),
    ):
        (folder / file).write_text(body + "\n")
    diagnosis = result.package.diagnosis
    print(
        f"saved {name}: {result.package.completion}, "
        f"{diagnosis.root_cause_location if diagnosis else None}, "
        f"{diagnosis.confidence if diagnosis else None}"
    )


async def main(names: list[str]) -> None:
    config = pool_config_from_env()
    if config is None:
        raise SystemExit("Set CAUSIVERN_FREE_MODELS=1 and at least one provider key.")
    pool = ModelPool(config)
    for name in names or (*RUNS, SEVERAL_ALERTS):
        await record(name, pool)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
