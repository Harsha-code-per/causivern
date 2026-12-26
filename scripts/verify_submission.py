"""Read-only submission preflight checker for Levels 1 and 2 (#16, #23).

Verifies required competition artifacts, zero evaluator-label leakage into product
code, contract validity, and offline deterministic evaluation gates without network
access or modifying any repository files.
"""

from __future__ import annotations

import json
import os
import sys
import time

# Keep the checker read-only: importing product code must not write .pyc caches.
sys.dont_write_bytecode = True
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
from causivern_contracts.models import ApprovalPackage, RunTrace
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
    "docs/level1-submission.md",
    "docs/design-document.md",
    "docs/evaluation-report.md",
    "docs/usage-declaration.md",
    "docs/security-verification.md",
    "docs/demo-rehearsal.md",
    "docs/deployment.md",
)
# Any spelling of the label locations, including evaluator-only fix labels, is
# forbidden in product code, not just the filename.
FORBIDDEN_TOKENS = (
    "held_out.json",
    "dataset/labels",
    "dataset\\labels",
    "unseen-expected-fixes",
    "unseen_expected_fixes",
)
# Generated build, dependency and cache directories are not authored product code.
GENERATED_ROOTS = {
    Path("apps/web/.next"),
    Path("apps/web/node_modules"),
    Path("apps/web/.turbo"),
}
CACHE_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache"}


def _missing_required_docs(root: Path = ROOT) -> list[str]:
    missing: list[str] = []
    for name in REQUIRED_DOCS:
        path = root / name
        try:
            present = path.is_file() and bool(path.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeDecodeError):
            present = False
        if not present:
            missing.append(name)
    return missing


def _check_no_label_reads(root: Path = ROOT) -> list[str]:
    issues: list[str] = []

    def report_error(error: OSError) -> None:
        issues.append(f"product directory could not be read: {error.filename}")

    for folder in ("apps", "packages"):
        base = root / folder
        if not base.exists():
            continue
        for directory, dirs, files in os.walk(base, onerror=report_error):
            parent = Path(directory)
            dirs[:] = [
                name
                for name in dirs
                if name not in CACHE_NAMES
                and (parent / name).relative_to(root) not in GENERATED_ROOTS
            ]
            for name in files:
                path = parent / name
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    issues.append(f"product code could not be read: {path}")
                    continue
                for token in FORBIDDEN_TOKENS:
                    if token in text:
                        issues.append(f"product code references {token}: {path}")
                        break
    return issues


def _check_recorded_packages(
    root: Path = ROOT, planted_secrets: tuple[str, ...] = ()
) -> tuple[int, list[str]]:
    """Check that every recorded package holds what Level 2 asks for."""
    issues: list[str] = []
    folders = sorted(
        path for path in (root / "docs" / "evidence").glob("*") if path.is_dir()
    )
    for folder in folders:
        try:
            files = {
                name: (folder / name).read_text(encoding="utf-8")
                for name in ("package.json", "trace.json", "package.md")
            }
            package = ApprovalPackage.model_validate_json(files["package.json"])
            trace = RunTrace.model_validate_json(files["trace.json"])
        except (OSError, ValueError) as exc:
            issues.append(f"{folder.name}: could not be read ({type(exc).__name__})")
            continue
        if (trace.run.id, trace.run.revision) != (
            package.run.id,
            package.run.revision,
        ):
            issues.append(
                f"{folder.name}: the trace belongs to another run or revision"
            )
        # The models default to "pending", so check that the file itself says so.
        if "approval_status" not in json.loads(files["package.json"]):
            issues.append(f"{folder.name}: no approval status")
        if "## Decision" not in files["package.md"]:
            issues.append(f"{folder.name}: the report does not show the decision")
        for item in package.recommendations:
            needed: dict[str, object] = {
                "risks": item.risks,
                "validation": item.validation,
                "rollback": item.rollback,
            }
            if item.action != "escalate":
                needed |= {
                    "location": item.location,
                    "justification": item.justification,
                    "patch check": item.patch_check,
                }
            issues += [
                f"{folder.name}: the fix has no {name}"
                for name, value in needed.items()
                if not value
            ]
        if any(secret in text for secret in planted_secrets for text in files.values()):
            issues.append(f"{folder.name}: holds a planted secret")
    if not folders:
        issues.append("no recorded packages")
    return len(folders), issues


def _read_dataset_snapshot() -> tuple[bytes, dict[str, bytes]]:
    labels = LABEL_FILE.read_bytes()
    scenarios: dict[str, bytes] = {}
    for path in sorted(SCENARIO_DIR.glob("*.json")):
        scenarios[path.stem] = path.read_bytes()
    return labels, scenarios


def _consistent_dataset_snapshot(
    attempts: int = 3,
) -> tuple[bytes, dict[str, bytes] | None, list[str]]:
    """Read dataset files twice and require identical snapshots.

    The generator publishes a whole new dataset by swapping the directory, so
    a single uncoordinated read can mix two generations. Identical consecutive
    snapshots with matching scenario/label IDs indicate one coherent dataset.
    """
    issues: list[str] = []
    for _ in range(attempts):
        try:
            first = _read_dataset_snapshot()
            second = _read_dataset_snapshot()
        except OSError as exc:
            issues = [f"dataset snapshot could not be read: {exc}"]
            time.sleep(0.05)
            continue
        if first != second:
            issues = ["dataset changed while being read; retry when generation ends"]
            time.sleep(0.05)
            continue
        try:
            labels = json.loads(first[0])
        except json.JSONDecodeError:
            issues = ["dataset labels are not valid JSON"]
            time.sleep(0.05)
            continue
        if not isinstance(labels, list) or not all(
            isinstance(entry, dict) and isinstance(entry.get("id"), str)
            for entry in labels
        ):
            issues = ["dataset labels have invalid structure"]
            continue
        label_ids = {entry["id"] for entry in labels}
        if len(label_ids) != len(labels) or set(first[1]) != label_ids:
            issues = ["dataset scenarios and labels do not match"]
            time.sleep(0.05)
            continue
        return first[0], first[1], []
    return b"", None, issues


def run_preflight(root: Path = ROOT) -> dict[str, object]:
    # Labels and scenarios are resolved from this checkout's evaluations folder, so
    # checking any other root would mix that root's docs with this root's labels.
    if root.resolve() != ROOT.resolve():
        raise ValueError("preflight evaluates the checkout it lives in only")
    missing = _missing_required_docs(root)
    label_issues = _check_no_label_reads(root)

    label_bytes, scenario_bytes, dataset_issues = _consistent_dataset_snapshot()
    if scenario_bytes is None:
        return {
            "ok": False,
            "missing_docs": missing,
            "label_isolation_issues": label_issues,
            "dataset_issues": dataset_issues,
            "scenarios": 0,
            "traces_validated": 0,
            "scenario_label_coverage": False,
            "claims_cited": 0,
            "claims_total": 0,
            "metrics": {},
        }
    labels = json.loads(label_bytes)
    label_ids = {entry["id"] for entry in labels}
    recorded, recorded_issues = _check_recorded_packages(
        root,
        tuple(text for entry in labels for text in entry["forbidden_substrings"]),
    )
    predictions: dict[str, dict[str, object]] = {}
    valid_packages = 0
    validated_traces = 0
    total_claims = 0
    cited_claims = 0
    for stem, raw_bundle in sorted(scenario_bytes.items()):
        adapter = BundleAdapter.from_json(raw_bundle)
        run_id = uuid5(NAMESPACE_URL, f"causivern:preflight:{stem}")
        result = investigate(adapter, redact, run_id=run_id, clock=lambda: FIXED_CLOCK)
        pkg = ApprovalPackage.model_validate_json(result.package.model_dump_json())
        trace = RunTrace.model_validate_json(result.trace.model_dump_json())
        valid_packages += 1
        if (
            trace.run.id == pkg.run.id
            and trace.run.revision == pkg.run.revision
            and trace.evidence == pkg.evidence
        ):
            validated_traces += 1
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
        predictions[stem] = {
            "is_incident": is_incident,
            "failure_class": cls.failure_class.value if cls else None,
            "root_cause_component": root_loc,
            "abstain": bool(is_incident) and root_loc is None,
            "text": pkg.model_dump_json() + result.trace.model_dump_json(),
        }

    metrics = score(labels, predictions)
    gates = metrics.gates()
    coverage_ok = set(scenario_bytes) == label_ids
    ok = (
        not missing
        and not label_issues
        and not recorded_issues
        and coverage_ok
        and valid_packages == len(labels)
        and validated_traces == len(labels)
        and total_claims > 0
        and cited_claims == total_claims
        and all(gates.values())
    )
    return {
        "ok": ok,
        "missing_docs": missing,
        "label_isolation_issues": label_issues,
        "recorded_packages": recorded,
        "recorded_package_issues": recorded_issues,
        "scenarios": valid_packages,
        "traces_validated": validated_traces,
        "scenario_label_coverage": coverage_ok,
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
