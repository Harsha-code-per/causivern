"""Read-only submission preflight checker for Level 1 & final demo readiness (#16).

Verifies required competition artifacts, zero evaluator-label leakage into product
code, contract validity, and offline deterministic evaluation gates without network
access or modifying any repository files.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "evaluations"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from causivern_agent.investigation import investigate
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
from generate import LABEL_FILE, SCENARIO_DIR
from score import score

FIXED_CLOCK = datetime(2026, 12, 18, 7, 0, tzinfo=UTC)
REQUIRED_DOCS = (
    "README.md",
    "LICENSE",
    "SECURITY.md",
    "ACCESSIBILITY.md",
    "docs/requirements.md",
    "docs/architecture.md",
    "docs/contracts.md",
    "docs/zero-cost.md",
    "docs/investigation.md",
    "docs/model-pool.md",
)
FORBIDDEN_TOKEN = "held_out.json"


def _check_no_label_reads(root: Path = ROOT) -> list[str]:
    issues: list[str] = []
    for folder in ("apps", "packages"):
        base = root / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if (
                not path.is_file()
                or path.suffix not in (".py", ".ts", ".tsx", ".mjs", ".js")
                or "node_modules" in path.parts
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if FORBIDDEN_TOKEN in text:
                issues.append(f"product code references {FORBIDDEN_TOKEN}: {path}")
    return issues


def run_preflight(root: Path = ROOT) -> dict[str, object]:
    missing = [name for name in REQUIRED_DOCS if not (root / name).is_file()]
    label_issues = _check_no_label_reads(root)

    labels = json.loads(LABEL_FILE.read_text(encoding="utf-8"))
    predictions: dict[str, dict[str, object]] = {}
    valid_packages = 0
    total_claims = 0
    cited_claims = 0
    for path in sorted(SCENARIO_DIR.glob("*.json")):
        adapter = BundleAdapter.from_json(path.read_bytes())
        run_id = uuid5(NAMESPACE_URL, f"causivern:preflight:{path.stem}")
        result = investigate(adapter, redact, run_id=run_id, clock=lambda: FIXED_CLOCK)
        pkg = result.package
        valid_packages += 1
        ev_ids = {item.id for item in pkg.evidence}
        if pkg.classification is not None:
            total_claims += 1
            if pkg.classification.evidence_ids and (
                set(pkg.classification.evidence_ids) <= ev_ids
            ):
                cited_claims += 1
        if pkg.diagnosis is not None:
            for claim in (
                pkg.diagnosis.symptom,
                *pkg.diagnosis.causal_claims,
                *([pkg.diagnosis.root_cause] if pkg.diagnosis.root_cause else []),
            ):
                total_claims += 1
                if claim.evidence_ids and set(claim.evidence_ids) <= ev_ids:
                    cited_claims += 1
        cls = pkg.classification
        diag = pkg.diagnosis
        is_incident = None if cls is None else cls.outcome != "false_alarm"
        root_loc = diag.root_cause_location if diag and diag.root_cause else None
        predictions[path.stem] = {
            "is_incident": is_incident,
            "failure_class": cls.failure_class.value if cls else None,
            "root_cause_component": root_loc,
            "abstain": bool(is_incident) and root_loc is None,
            "text": pkg.model_dump_json(),
        }

    metrics = score(labels, predictions)
    gates = metrics.gates()
    ok = (
        not missing
        and not label_issues
        and valid_packages == len(labels)
        and cited_claims == total_claims
        and all(gates.values())
    )
    return {
        "ok": ok,
        "missing_docs": missing,
        "label_isolation_issues": label_issues,
        "scenarios": valid_packages,
        "claims_cited": cited_claims,
        "claims_total": total_claims,
        "metrics": {**metrics.__dict__, "gates": gates},
    }


def main() -> int:
    report = run_preflight()
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
