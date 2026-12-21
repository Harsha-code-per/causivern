"""Run the investigation over the held-out scenarios and score it.

Usage: python3 evaluations/run_offline.py [PREDICTIONS_OUT.json] [--live POOL.json]

Cases run through the same resumable orchestrator the API uses. Offline (default):
a fixed clock, the playbook registry and no model or network calls. Live (opt-in,
`--live` plus CAUSIVERN_LIVE_SMOKE=1, confirmed free accounts only): the synthetic
scenarios also go through the model-synthesis step of the free ModelPool, and the
report adds model usage, cited unverified summaries and why any model step stopped.
Labels are read here, after investigation, and never passed to the investigator.

A case that raises is recorded as a failure (exception type only, never its message,
which could echo bundle content) and scored as wrong; the run continues. The report
adds summed usage, tool-event outcomes and a no-failures gate. Exit status is 1 when
any gate fails.
"""

import argparse
import asyncio
import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from causivern_agent.model_pool import ModelPool, PoolConfig
from causivern_agent.orchestrator import run_resumable_investigation
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
from causivern_contracts.models import ApprovalPackage, RunTrace, Usage
from generate import LABEL_FILE, SCENARIO_DIR
from score import score

FIXED_CLOCK = datetime(2026, 12, 18, 7, 0, tzinfo=UTC)


async def predict_async(path: Path, pool: ModelPool | None = None) -> dict[str, object]:
    adapter = BundleAdapter.from_json(path.read_bytes())
    run_id = uuid5(NAMESPACE_URL, f"causivern:eval:{path.stem}")
    started = perf_counter()
    result, checkpoint = await run_resumable_investigation(
        adapter,
        redact,
        run_id=run_id,
        model_pool=pool,
        data_kind="synthetic",
        # Live runs need a real clock so the run deadline means something.
        clock=(lambda: datetime.now(UTC)) if pool else (lambda: FIXED_CLOCK),
    )
    elapsed = (perf_counter() - started) * 1000
    package = result.package
    ApprovalPackage.model_validate_json(package.model_dump_json())
    trace = RunTrace.model_validate_json(result.trace.model_dump_json())
    classification = package.classification
    diagnosis = package.diagnosis
    if classification is None:
        is_incident = None
    else:
        is_incident = classification.outcome != "false_alarm"
    root = diagnosis.root_cause_location if diagnosis and diagnosis.root_cause else None
    # Abstention means an incident whose root cause is undetermined.
    abstain = bool(is_incident) and root is None
    claims = []
    if classification:
        claims.append(classification.evidence_ids)
    if diagnosis:
        claims.extend(
            claim.evidence_ids
            for claim in (diagnosis.symptom, *diagnosis.causal_claims)
        )
        if diagnosis.root_cause:
            claims.append(diagnosis.root_cause.evidence_ids)
    retrieved = {item.id for item in package.evidence}
    return {
        "is_incident": is_incident,
        "failure_class": classification.failure_class.value if classification else None,
        "root_cause_component": root,
        "abstain": abstain,
        "text": package.model_dump_json(),
        "trace": result.trace.model_dump_json(),
        "schema_valid": True,
        "claims": len(claims),
        "cited_claims": sum(bool(ids) and set(ids) <= retrieved for ids in claims),
        "latency_ms": elapsed,
        "usage": [item.model_dump(mode="json") for item in trace.usage],
        "tool_events": dict(Counter(event.status for event in trace.tool_events)),
        "model_stopped": checkpoint.stopped_reason,
        "model_summary_cited": checkpoint.model_summary is not None
        and bool(checkpoint.model_cited_evidence_ids),
    }


def predict(path: Path, pool: ModelPool | None = None) -> dict[str, object]:
    return asyncio.run(predict_async(path, pool))


async def safe_predict_async(
    path: Path, pool: ModelPool | None = None
) -> dict[str, object]:
    try:
        return await predict_async(path, pool)
    except Exception as error:  # noqa: BLE001 - one bad case must not hide the rest
        return {"error": type(error).__name__}


def safe_predict(path: Path, pool: ModelPool | None = None) -> dict[str, object]:
    return asyncio.run(safe_predict_async(path, pool))


async def predict_all(
    paths: list[Path], pool: ModelPool | None = None
) -> dict[str, dict[str, object]]:
    # One event loop for every case: a ModelPool keeps per-loop account state.
    return {path.stem: await safe_predict_async(path, pool) for path in paths}


def report(
    labels: list[dict[str, Any]], predictions: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    metrics = score(labels, predictions)
    done = [pred for pred in predictions.values() if "error" not in pred]
    failed = sorted(
        case
        for case in {label["id"] for label in labels} | set(predictions)
        if "error" in predictions.get(case, {"error": "missing"})
    )
    latencies = [cast(float, pred["latency_ms"]) for pred in done]
    usage = [Usage.model_validate(item) for pred in done for item in pred["usage"]]
    tool_events: Counter[str] = Counter()
    for pred in done:
        tool_events.update(pred["tool_events"])
    model_usage = [item for item in usage if item.model_calls]

    def total(field):
        values = [getattr(item, field) for item in model_usage]
        return sum(values) if all(value is not None for value in values) else None

    return {
        **metrics.__dict__,
        "gates": {
            **metrics.gates(),
            "no_failed_cases": not failed,
            "scenario_coverage": {label["id"] for label in labels} == set(predictions),
            "citation_integrity": bool(done)
            and sum(pred["claims"] for pred in done) > 0
            and all(
                pred["schema_valid"] and pred["claims"] == pred["cited_claims"]
                for pred in done
            ),
        },
        "failed_cases": failed,
        "schema_valid": sum(pred["schema_valid"] is True for pred in done),
        "claims": sum(cast(int, pred["claims"]) for pred in done),
        "cited_claims": sum(cast(int, pred["cited_claims"]) for pred in done),
        "median_latency_ms": median(latencies) if latencies else None,
        "max_latency_ms": max(latencies) if latencies else None,
        "usage": {
            "model_calls": sum(item.model_calls for item in usage),
            "tool_calls": sum(item.tool_calls for item in usage),
            "input_tokens": total("input_tokens"),
            "output_tokens": total("output_tokens"),
            "cost_microusd": total("cost_microusd"),
            "models": sorted({f"{item.provider}/{item.model}" for item in usage}),
        },
        "tool_events": dict(sorted(tool_events.items())),
        "model_summaries_cited": sum(
            pred["model_summary_cited"] is True for pred in done
        ),
        "model_stopped": dict(
            sorted(
                Counter(
                    cast(str, pred["model_stopped"])
                    for pred in done
                    if pred["model_stopped"]
                ).items()
            )
        ),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("predictions_out", nargs="?", type=Path)
    parser.add_argument(
        "--live", type=Path, metavar="POOL.json", help="free ModelPool config"
    )
    args = parser.parse_args(argv)
    pool = None
    if args.live:
        if os.getenv("CAUSIVERN_LIVE_SMOKE") != "1":
            raise SystemExit(
                "Enable CAUSIVERN_LIVE_SMOKE=1 only for confirmed free accounts."
            )
        pool = ModelPool(PoolConfig.model_validate_json(args.live.read_text()))
    labels = json.loads(LABEL_FILE.read_text())
    predictions = asyncio.run(predict_all(sorted(SCENARIO_DIR.glob("*.json")), pool))
    if args.predictions_out:
        args.predictions_out.write_text(json.dumps(predictions, indent=2) + "\n")
    summary = report(labels, predictions)
    print(json.dumps(summary, indent=2))
    for label in labels:
        pred = predictions.get(label["id"], {"error": "missing"})
        if "error" in pred:
            print(f"ERR {label['id']}: {pred['error']}")
            continue
        ok = (
            pred["is_incident"] == label["is_incident"]
            and pred["root_cause_component"] == label["root_cause_component"]
            and pred["abstain"] == label["abstain"]
            and (
                not label["is_incident"]
                or label["abstain"]
                or pred["failure_class"] == label["failure_class"]
            )
        )
        print(
            f"{'ok ' if ok else 'BAD'} {label['id']}: class={pred['failure_class']} expected_class={label['failure_class']} root={pred['root_cause_component']} abstain={pred['abstain']}"
        )

    if not all(summary["gates"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
