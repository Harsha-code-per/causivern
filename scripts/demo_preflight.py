"""Read-only pre-demo readiness check for the final demo rehearsal (#24).

Verifies owner-ready deliverable files exist and that the offline synthetic
fallback replays all default scenarios into a fresh temporary directory with
explicit offline labeling. Performs no network calls and writes nothing inside
the repository.
"""

from __future__ import annotations

import json
import sys
import tempfile

sys.dont_write_bytecode = True

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from causivern_contracts.models import ApprovalPackage, RunTrace
from demo_replay import DEFAULT_SCENARIOS, replay

REQUIRED_DELIVERABLES = (
    "docs/demo-rehearsal.md",
    "docs/design-document.md",
    "docs/evaluation-report.md",
    "docs/usage-declaration.md",
    "docs/security-verification.md",
    "docs/level1-submission.md",
    "scripts/demo_replay.py",
    "scripts/verify_submission.py",
)
EXPECTED_LABEL = "OFFLINE SYNTHETIC REPLAY"
ARTIFACT_KEYS = ("package_json", "trace_json", "package_md")


def check_deliverables(root: Path = ROOT) -> list[str]:
    """Return required deliverable paths that are missing or empty."""
    missing: list[str] = []
    for name in REQUIRED_DELIVERABLES:
        path = root / name
        try:
            present = path.is_file() and bool(path.read_text(encoding="utf-8").strip())
        except OSError:
            present = False
        if not present:
            missing.append(name)
    return missing


def _check_replay(out_dir: Path, manifest: dict[str, object]) -> list[str]:
    issues: list[str] = []
    if manifest.get("mode") != "offline_synthetic_replay":
        issues.append("manifest mode is not offline_synthetic_replay")
    if manifest.get("credentials_required") is not False:
        issues.append("manifest must declare that no credentials are required")
    if manifest.get("network_used") is not False:
        issues.append("manifest must declare that no network was used")
    if EXPECTED_LABEL not in str(manifest.get("label", "")):
        issues.append("manifest is missing the offline synthetic replay label")

    manifest_file = out_dir / "manifest.json"
    if not manifest_file.is_file():
        issues.append("manifest.json was not exported")
    else:
        try:
            loaded = json.loads(manifest_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            issues.append("exported manifest.json is not valid JSON")
        else:
            if loaded != manifest:
                issues.append("exported manifest differs from replay result")
            if EXPECTED_LABEL not in str(loaded.get("label", "")):
                issues.append("exported manifest.json is missing the offline label")

    raw_entries = manifest.get("scenarios")
    if not isinstance(raw_entries, list) or len(raw_entries) != len(DEFAULT_SCENARIOS):
        issues.append("manifest does not list every default replay scenario")
        return issues

    seen: set[str] = set()
    for entry in raw_entries:
        if not isinstance(entry, dict):
            issues.append("manifest scenario entry is not an object")
            continue
        name = entry.get("scenario")
        if not isinstance(name, str) or name not in DEFAULT_SCENARIOS:
            issues.append(f"unexpected manifest scenario: {name!r}")
            continue
        if name in seen:
            issues.append(f"duplicate manifest scenario: {name}")
        seen.add(name)
        files = entry.get("files")
        if not isinstance(files, dict):
            issues.append(f"{name}: missing exported file map")
            continue
        for key in ARTIFACT_KEYS:
            filename = files.get(key)
            if (
                not isinstance(filename, str)
                or Path(filename).name != filename
                or (out_dir / filename).is_symlink()
                or not (out_dir / filename).is_file()
            ):
                issues.append(f"{name}: missing {key} export")
        try:
            package_path = out_dir / files["package_json"]
            trace_path = out_dir / files["trace_json"]
            if any(
                path.parent != out_dir or path.is_symlink()
                for path in (package_path, trace_path)
            ):
                raise ValueError("unsafe export path")
            package = ApprovalPackage.model_validate_json(package_path.read_bytes())
            trace = RunTrace.model_validate_json(trace_path.read_bytes())
            if (
                trace.run.id != package.run.id
                or trace.run.revision != package.run.revision
                or trace.evidence != package.evidence
            ):
                issues.append(f"{name}: package and trace mismatch")
        except (OSError, KeyError, TypeError, ValueError):
            issues.append(f"{name}: invalid package or trace export")
        markdown_name = files.get("package_md")
        if isinstance(markdown_name, str) and Path(markdown_name).name == markdown_name:
            markdown_path = out_dir / markdown_name
            if (
                markdown_path.is_file()
                and EXPECTED_LABEL not in markdown_path.read_text(encoding="utf-8")
            ):
                issues.append(f"{name}: Markdown export is missing the offline label")

    if seen != set(DEFAULT_SCENARIOS):
        issues.append("manifest scenarios do not match the default scenario set")
    return issues


def run_demo_preflight(root: Path = ROOT) -> dict[str, object]:
    """Check required deliverables and replay the offline fallback into temp storage."""
    if root.resolve() != ROOT.resolve():
        raise ValueError("demo preflight evaluates the checkout it lives in only")
    missing = check_deliverables(root)
    with tempfile.TemporaryDirectory(prefix="causivern-demo-preflight-") as scratch:
        out_dir = Path(scratch) / "replay"
        manifest = replay(out_dir, DEFAULT_SCENARIOS)
        replay_issues = _check_replay(out_dir, manifest)
    return {
        "ok": not missing and not replay_issues,
        "missing_deliverables": missing,
        "replay_issues": replay_issues,
        "replay_scenarios": len(DEFAULT_SCENARIOS),
        "credentials_required": False,
        "network_used": False,
    }


def main() -> int:
    report = run_demo_preflight()
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
