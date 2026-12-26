"""Score the agent on incidents written by an independent model (#99).

    uv run python evaluations/run_unseen.py            # playbooks only, no network
    CAUSIVERN_FREE_MODELS=1 uv run python evaluations/run_unseen.py --live [--out FILE]

`--cases DIR` runs another set of incidents, without fix scoring unless that folder is the
first set. `--rescore FILE` scores a saved run again, for example after a person has rated its
fixes. It investigates nothing and writes back to the same file unless --out is given.

Labels are read only after each investigation. A component is correct when it is the
labeled one or one the author listed as acceptable. Results, including misses, are
written as they are. Each case's proposed recommendations and deterministic fix
score are saved too; expected fixes are evaluator-only and never passed to product
code.
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from causivern_agent.model_pool import ModelPool, pool_config_from_env
from causivern_agent.orchestrator import run_resumable_investigation
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
from fix_scoring import (
    evaluate_fix_predictions,
    load_expected_fixes,
    load_ratings,
    serialize_recommendations,
)

UNSEEN = Path(__file__).parent / "unseen"
EXPECTED_FIXES = Path(__file__).parent / "unseen-expected-fixes.json"
FIX_RATINGS = Path(__file__).parent / "unseen-fix-ratings.json"
CLOCK = datetime(2026, 12, 20, 12, tzinfo=UTC)


async def run_case(
    path: Path,
    pool: ModelPool | None,
    gate: asyncio.Semaphore,
    *,
    quiet: bool = False,
) -> dict[str, Any]:
    case = json.loads(path.read_text())
    async with gate:
        started = perf_counter()
        result, checkpoint = await run_resumable_investigation(
            BundleAdapter.from_json(json.dumps(case["bundle"]).encode()),
            redact,
            run_id=uuid5(NAMESPACE_URL, f"causivern:unseen:{path.stem}"),
            model_pool=pool,
            data_kind="synthetic",
            clock=(lambda: datetime.now(UTC)) if pool else (lambda: CLOCK),
        )
        seconds = perf_counter() - started
    package, label = result.package, case["label"]
    diagnosis, classification = package.diagnosis, package.classification
    root = diagnosis.root_cause_location if diagnosis else None
    failure_class = classification.failure_class.value if classification else None
    outcome = classification.outcome if classification else None
    if label["is_incident"]:
        class_ok = failure_class == label["failure_class"]
        root_ok = root is not None and root in {
            label["root_cause_component"],
            *label.get("acceptable_components", ()),
        }
    else:
        class_ok = root_ok = outcome == "false_alarm"
    row = {
        "id": path.stem,
        "class_ok": class_ok,
        "root_ok": root_ok,
        "abstained": outcome != "false_alarm" and root is None,
        "expected": [label["failure_class"], label["root_cause_component"]],
        "got": [failure_class if outcome != "false_alarm" else "false_alarm", root],
        "confidence": diagnosis.confidence if diagnosis else None,
        "completion": package.completion,
        "stopped": checkpoint.stopped_reason,
        "seconds": round(seconds, 2),
        "model_calls": package.run.model_calls,
        "tool_calls": package.run.tool_calls,
        "tokens": sum(
            (u.input_tokens or 0) + (u.output_tokens or 0) for u in package.usage
        ),
        "models": sorted(
            {f"{u.provider}/{u.model}" for u in package.usage if u.model_calls}
        ),
        "recommendations": serialize_recommendations(package.recommendations),
        "guard": package.guard.model_dump(mode="json") if package.guard else None,
    }
    if not quiet:
        print(
            f"{'ok ' if class_ok and root_ok else 'BAD'} {path.stem:32}"
            f" want {row['expected']} got {row['got']} conf={row['confidence']}"
            f" {row['seconds']}s {row['stopped'] or ''}",
            flush=True,
        )
    return row


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--cases", type=Path, default=UNSEEN)
    parser.add_argument("--rescore", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--expected-fixes", type=Path, default=EXPECTED_FIXES)
    parser.add_argument("--ratings", type=Path, default=FIX_RATINGS)
    args = parser.parse_args()
    # Check the scoring files first, so a mistake in them never wastes a live run.
    scored = args.cases.resolve() == UNSEEN.resolve()
    expected_fixes = load_expected_fixes(args.expected_fixes) if scored else {}
    paths = sorted(args.cases.glob("*.json"))
    if scored and set(expected_fixes) != {path.stem for path in paths}:
        raise SystemExit("expected fixes must match the unseen cases")
    out = args.out or args.rescore
    # A person rates a saved run. A new run has new fixes, so it starts without ratings.
    ratings = (
        load_ratings(
            args.ratings, expected_fixes, args.rescore.name if args.rescore else None
        )
        if scored
        else None
    )
    saved = json.loads(args.rescore.read_text()) if args.rescore else None
    pool = None
    if args.live and saved is None:
        config = pool_config_from_env()
        if config is None:
            raise SystemExit(
                "Set CAUSIVERN_FREE_MODELS=1 and at least one provider key."
            )
        pool = ModelPool(config)
    gate = asyncio.Semaphore(args.workers)
    rows = (
        saved["cases"]
        if saved
        else await asyncio.gather(*(run_case(path, pool, gate) for path in paths))
    )
    fix_report: dict[str, Any] = {}
    if scored:
        fix_report = evaluate_fix_predictions(
            expected_fixes,
            {
                row["id"]: {"recommendations": row.get("recommendations")}
                for row in rows
            },
            ratings,
        )
        fix_cases = {case["id"]: case for case in fix_report["cases"]}
        for row in rows:
            row["fix"] = fix_cases[row["id"]]
    total = len(rows)
    summary = {
        "mode": saved["summary"]["mode"] if saved else "live" if pool else "offline",
        "cases": total,
        "class_correct": sum(row["class_ok"] for row in rows),
        "root_correct": sum(row["root_ok"] for row in rows),
        "abstained": sum(row["abstained"] for row in rows),
        "confident_and_wrong": sum(
            not row["root_ok"] and (row["confidence"] or 0) >= 0.7 for row in rows
        ),
        "median_seconds": median(row["seconds"] for row in rows),
        "max_seconds": max(row["seconds"] for row in rows),
        "model_calls": sum(row["model_calls"] for row in rows),
        "tool_calls": sum(row["tool_calls"] for row in rows),
        "tokens": sum(row["tokens"] for row in rows),
        "models": sorted({model for row in rows for model in row["models"]}),
        # Only runs since #134 record guards.
        "guards": {
            status: sum(
                (row.get("guard") or {}).get("status") == status for row in rows
            )
            for status in ("proven", "partly_proven")
        },
        "fix_scoring": {
            key: value for key, value in fix_report.items() if key != "cases"
        },
    }
    print(json.dumps(summary, indent=2))
    if out:
        out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
