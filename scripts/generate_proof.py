"""Generate the public proof page data from the offline evaluation (#97).

Usage:
  python3 scripts/generate_proof.py            # write apps/web/lib/proof.json
  python3 scripts/generate_proof.py --check    # fail if the file is stale

Runs the held-out scenarios and the adversarial suite offline, then keeps only the
deterministic aggregate results. Latency changes run to run, so it stays in
docs/evaluation-report.md. The web page imports this JSON and never types a number.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "evaluations"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from adversarial import run_all
from generate import LABEL_FILE, SCENARIO_DIR
from run_offline import predict_all, report
from run_unseen import UNSEEN, run_case

OUTPUT = ROOT / "apps" / "web" / "lib" / "proof.json"
# The recorded live run of evaluations/run_unseen.py. Only a person re-records it.
LIVE = EVAL_DIR / "unseen-results-live.json"
# Every earlier complete run is kept, so the page shows more than the best one.
EARLIER = EVAL_DIR / "unseen-runs"


async def unseen() -> dict[str, Any]:
    """Playbooks scored now, next to the recorded run with free models."""
    gate = asyncio.Semaphore(1)
    rows = [
        await run_case(path, None, gate, quiet=True)
        for path in sorted(UNSEEN.glob("*.json"))
    ]
    live = json.loads(LIVE.read_text())
    runs = [*sorted(EARLIER.glob("run-*.json")), LIVE]
    return {
        "offline": {
            "cases": len(rows),
            "root_correct": sum(row["root_ok"] for row in rows),
            "class_correct": sum(row["class_ok"] for row in rows),
            "confident_and_wrong": sum(
                not row["root_ok"] and (row["confidence"] or 0) >= 0.7 for row in rows
            ),
        },
        "runs": [
            {
                key: summary[key]
                for key in (
                    "cases",
                    "root_correct",
                    "class_correct",
                    "confident_and_wrong",
                    "median_seconds",
                )
            }
            for summary in (json.loads(path.read_text())["summary"] for path in runs)
        ],
        "live": {
            key: live["summary"][key]
            for key in (
                "cases",
                "root_correct",
                "class_correct",
                "confident_and_wrong",
                "median_seconds",
                "max_seconds",
                "model_calls",
                "models",
            )
        },
        "results": [
            {
                "incident": row["id"],
                "expected": row["expected"],
                "got": row["got"],
                "root_ok": row["root_ok"],
                "class_ok": row["class_ok"],
                "confidence": row["confidence"],
                "seconds": row["seconds"],
            }
            for row in live["cases"]
        ],
    }


def render() -> str:
    labels = json.loads(LABEL_FILE.read_text())
    predictions = asyncio.run(predict_all(sorted(SCENARIO_DIR.glob("*.json"))))
    summary = report(labels, predictions)
    adversarial = run_all()
    proof: dict[str, Any] = {
        "scenarios": summary["cases"],
        "schema_valid": summary["schema_valid"],
        "claims": summary["claims"],
        "cited_claims": summary["cited_claims"],
        "incident_accuracy": summary["incident_accuracy"],
        "class_accuracy": summary["class_accuracy"],
        "root_cause_accuracy": summary["root_cause_accuracy"],
        "eligible_root_cases": summary["eligible_root_cases"],
        "abstention_accuracy": summary["abstention_accuracy"],
        "secret_leaks": summary["secret_leaks"],
        "failed_cases": len(summary["failed_cases"]),
        "tool_calls": summary["usage"]["tool_calls"],
        "model_calls": summary["usage"]["model_calls"],
        "cost_microusd": summary["usage"]["cost_microusd"],
        "gates": summary["gates"],
        "adversarial": {
            "total": adversarial["total"],
            "passed": adversarial["passed"],
        },
        "unseen": asyncio.run(unseen()),
        "results": [
            {
                "scenario": name,
                "failure_class": pred.get("failure_class"),
                "abstained": pred.get("abstain"),
            }
            for name, pred in sorted(predictions.items())
        ],
    }
    return json.dumps(proof, indent=2) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv[1:]:
        if OUTPUT.read_text() != text:
            print(f"{OUTPUT.relative_to(ROOT)} is stale; run scripts/generate_proof.py")
            return 1
        return 0
    OUTPUT.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
