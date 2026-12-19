"""Generate the synthetic workspace fixtures from the shared contract models (#15).

Every package is built with causivern_contracts and must pass ApprovalPackage
validation before it is written. Digests come from the redacted content, tool
events match each retrieval, and IDs are deterministic UUIDs, so the output is
stable and reviewable.

Usage:
  python3 scripts/generate_ui_fixtures.py            # write the JSON fixture
  python3 scripts/generate_ui_fixtures.py --check    # fail if the file is stale

Every value is invented. The web app imports the JSON; it never hand-writes packages.
"""

import json
import sys
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from causivern_contracts.models import (
    ApprovalPackage,
    CausalLink,
    Claim,
    Classification,
    Diagnosis,
    Evidence,
    FailureClass,
    Hypothesis,
    Incident,
    Recommendation,
    Run,
    RunState,
    Severity,
    Signal,
    SourceKind,
    ToolEvent,
    Usage,
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "apps" / "web" / "lib" / "workspace-fixtures.json"
NAMESPACE = uuid5(NAMESPACE_URL, "causivern:ui-fixtures:v1")


def _id(name: str) -> UUID:
    return uuid5(NAMESPACE, name)


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text)


class _Bundle:
    """Accumulates one scenario's evidence and tool events in retrieval order."""

    def __init__(self, key: str, generated_at: str) -> None:
        self.key = key
        self.generated_at = generated_at
        self.evidence: list[Evidence] = []
        self.tool_events: list[ToolEvent] = []

    def retrieve(
        self,
        name: str,
        *,
        source: SourceKind,
        component: str,
        locator: str,
        content: str,
        observed_at: str,
        started_at: str,
    ) -> UUID:
        event_id = _id(f"{self.key}:{name}:event")
        evidence_id = _id(f"{self.key}:{name}:evidence")
        started = _ts(started_at)
        self.evidence.append(
            Evidence(
                id=evidence_id,
                source=source,
                component=component,
                locator=locator,
                retrieved_at=started,
                observed_at=_ts(observed_at),
                redacted_content=content,
                sha256=sha256(content.encode("utf-8")).hexdigest(),
                tool_event_id=event_id,
            )
        )
        self.tool_events.append(
            ToolEvent(
                id=event_id,
                tool="read_record",
                started_at=started,
                finished_at=started,
                status="success",
                evidence_ids=(evidence_id,),
            )
        )
        return evidence_id

    def search_without_hits(self, name: str, *, at: str) -> None:
        when = _ts(at)
        self.tool_events.append(
            ToolEvent(
                id=_id(f"{self.key}:{name}:event"),
                tool="search",
                started_at=when,
                finished_at=when,
                status="success",
                evidence_ids=(),
            )
        )

    def package(self, **fields: Any) -> ApprovalPackage:
        incident_id = _id(f"{self.key}:incident")
        run_id = _id(f"{self.key}:run")
        signals = fields.pop("signals")
        return ApprovalPackage(
            schema_version="1.0",
            incident=Incident(
                schema_version="1.0",
                id=incident_id,
                created_at=_ts(signals[0][1]),
                signals=tuple(
                    Signal(
                        id=_id(f"{self.key}:signal:{index}"),
                        source=source,
                        component=component,
                        observed_at=_ts(observed),
                        summary=summary,
                    )
                    for index, (source, observed, component, summary) in enumerate(
                        signals
                    )
                ),
            ),
            run=Run(
                schema_version="1.0",
                id=run_id,
                incident_id=incident_id,
                revision=1,
                state=RunState.AWAITING_REVIEW,
                created_at=_ts("2026-12-18T06:30:30Z"),
                model_calls=0,
                tool_calls=len(self.tool_events),
            ),
            generated_at=_ts(self.generated_at),
            evidence=tuple(self.evidence),
            tool_events=tuple(self.tool_events),
            usage=(
                Usage(
                    provider="fixture",
                    model="synthetic-fixture-v1",
                    prompt_version="fixture-1",
                    model_calls=0,
                    tool_calls=len(self.tool_events),
                    elapsed_ms=0,
                ),
            ),
            **fields,
        )


def _ready() -> ApprovalPackage:
    b = _Bundle("ready", "2026-12-18T06:34:00Z")
    run_status = b.retrieve(
        "run-status",
        source=SourceKind.EXECUTION,
        component="orders-extract",
        locator="fixture:execution-88",
        content="run 88 status FAILED at task extract_orders",
        observed_at="2026-12-18T06:28:00Z",
        started_at="2026-12-18T06:31:00Z",
    )
    oom = b.retrieve(
        "oom",
        source=SourceKind.LOG,
        component="orders-extract",
        locator="fixture:log-17",
        content="extract_orders exited 137 (OOMKilled, limit 2Gi)",
        observed_at="2026-12-18T06:28:00Z",
        started_at="2026-12-18T06:31:30Z",
    )
    b.search_without_hits("batch-size", at="2026-12-18T06:32:00Z")
    b.search_without_hits("credential-errors", at="2026-12-18T06:32:30Z")
    signal_id = _id("ready:signal:0")
    return b.package(
        signals=[
            (
                "alert",
                "2026-12-18T06:29:00Z",
                "orders-load",
                "Orders load failed; downstream reports are stale",
            )
        ],
        completion="complete",
        classification=Classification(
            outcome="incident",
            failure_class=FailureClass.PIPELINE,
            severity=Severity.HIGH,
            rationale="Daily order reports depend on this load and are now stale.",
            business_impact="Daily order reports delayed",
            first_affected_component="orders-load",
            related_signal_ids=(signal_id,),
            evidence_ids=(run_status,),
        ),
        hypotheses=(
            Hypothesis(
                id=_id("ready:hypothesis:oom"),
                statement="extract_orders ran out of memory",
                status="supported",
                supporting_evidence_ids=(oom,),
            ),
            Hypothesis(
                id=_id("ready:hypothesis:batch"),
                statement="an oversized source batch triggered the memory spike",
                status="open",
                missing_evidence=("Batch size metric for run 88",),
            ),
            Hypothesis(
                id=_id("ready:hypothesis:credentials"),
                statement="warehouse credentials expired",
                status="rejected",
                refuting_evidence_ids=(oom,),
            ),
        ),
        diagnosis=Diagnosis(
            symptom=Claim(
                id=_id("ready:claim:symptom"),
                statement="orders-load failed in run 88",
                evidence_ids=(run_status,),
            ),
            root_cause=Claim(
                id=_id("ready:claim:root"),
                statement="extract_orders exceeded its 2Gi memory limit",
                evidence_ids=(oom,),
            ),
            root_cause_location="orders-extract",
            causal_chain=(
                # Root cause (cause) leads to the symptom (effect).
                CausalLink(
                    cause_claim_id=_id("ready:claim:root"),
                    effect_claim_id=_id("ready:claim:symptom"),
                    evidence_ids=(run_status, oom),
                ),
            ),
            confidence=0.72,
            confidence_rationale=(
                "One log line confirms the memory kill. The batch size that caused it "
                "is not in the bundle."
            ),
            missing_evidence=("Batch size metric for run 88",),
        ),
        recommendations=(
            Recommendation(
                action="configuration",
                description=(
                    "Cap extract_orders batches at 25,000 rows, or raise its memory limit"
                ),
                location="deploy/orders-extract.yaml",
                risks=(
                    "Smaller batches run longer",
                    "A higher limit raises memory cost per run",
                ),
                impacted_components=("orders-extract", "orders-load"),
                validation=("Rerun extract_orders on the failed batch in staging",),
                rollback=("Restore the previous batch size and memory limit",),
                evidence_ids=(oom,),
            ),
        ),
        missing_evidence=("Batch size metric for run 88",),
    )


def _false_alarm() -> ApprovalPackage:
    b = _Bundle("false-alarm", "2026-12-18T06:35:00Z")
    disk = b.retrieve(
        "disk",
        source=SourceKind.METRIC,
        component="storage-node-3",
        locator="fixture:metric-disk-3",
        content="storage-node-3 disk use 61 percent at 06:08 after cleanup job finished",
        observed_at="2026-12-18T06:08:00Z",
        started_at="2026-12-18T06:09:00Z",
    )
    return b.package(
        signals=[
            (
                "alert",
                "2026-12-18T06:03:00Z",
                "storage-node-3",
                "Disk usage warning",
            )
        ],
        completion="false_alarm",
        classification=Classification(
            outcome="false_alarm",
            failure_class=FailureClass.UNKNOWN,
            severity=Severity.LOW,
            rationale="Disk use fell back to 61 percent after a cleanup job.",
            related_signal_ids=(_id("false-alarm:signal:0"),),
            evidence_ids=(disk,),
        ),
        missing_evidence=(),
    )


def _partial() -> ApprovalPackage:
    b = _Bundle("partial", "2026-12-18T07:02:00Z")
    gateway = b.retrieve(
        "gateway",
        source=SourceKind.ALERT,
        component="api-gateway",
        locator="fixture:alert-gateway",
        content="api-gateway 5xx rate above 5 percent from 06:12",
        observed_at="2026-12-18T06:12:00Z",
        started_at="2026-12-18T06:40:00Z",
    )
    orders = b.retrieve(
        "orders",
        source=SourceKind.ALERT,
        component="orders-load",
        locator="fixture:alert-orders",
        content="orders-load timeout from 06:13",
        observed_at="2026-12-18T06:13:00Z",
        started_at="2026-12-18T06:41:00Z",
    )
    return b.package(
        signals=[
            (
                "alert",
                "2026-12-18T06:12:00Z",
                "api-gateway",
                "api-gateway 5xx rate high",
            ),
            ("alert", "2026-12-18T06:13:00Z", "orders-load", "orders-load timeout"),
        ],
        completion="partial",
        classification=Classification(
            outcome="uncertain",
            failure_class=FailureClass.UNKNOWN,
            severity=Severity.UNKNOWN,
            rationale="Two services alerted at once and no log separates them.",
            related_signal_ids=(_id("partial:signal:0"), _id("partial:signal:1")),
            evidence_ids=(gateway, orders),
        ),
        missing_evidence=("Logs for 06:00 to 07:00 were not in the bundle",),
    )


def build() -> dict[str, Any]:
    packages = [_ready(), _false_alarm(), _partial()]
    return {
        "generator": "scripts/generate_ui_fixtures.py",
        "packages": [package.model_dump(mode="json") for package in packages],
    }


def render() -> str:
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        current = OUTPUT.read_text() if OUTPUT.exists() else ""
        if current != text:
            print(
                f"{OUTPUT.relative_to(ROOT)} is stale; run scripts/generate_ui_fixtures.py"
            )
            return 1
        print("UI fixtures are up to date.")
        return 0
    OUTPUT.write_text(text)
    print(f"wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
