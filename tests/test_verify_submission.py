"""Offline tests for the submission preflight script (#16)."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import verify_submission


def test_preflight_passes_offline_with_full_citation_integrity() -> None:
    report = verify_submission.run_preflight()
    assert report["ok"] is True
    assert report["missing_docs"] == []
    assert report["label_isolation_issues"] == []
    assert report["recorded_packages"] == 10
    assert report["recorded_package_issues"] == []
    assert report["scenarios"] == 15
    assert report["traces_validated"] == 15
    assert report["scenario_label_coverage"] is True
    assert report["claims_total"] > 0
    assert report["claims_cited"] == report["claims_total"]
    assert report["metrics"]["secret_leaks"] == 0  # type: ignore[index]
    assert all(report["metrics"]["gates"].values())  # type: ignore[index]


def test_recorded_packages_must_hold_the_level_two_fields(tmp_path: Path) -> None:
    source = ROOT / "docs" / "evidence" / "sql-join-fanout"
    folder = tmp_path / "docs" / "evidence" / "case"
    shutil.copytree(source, folder)
    check = verify_submission._check_recorded_packages
    assert check(tmp_path) == (1, [])

    # A trace of the same run but another revision does not belong to this package.
    original = (folder / "trace.json").read_text()
    trace = json.loads(original)
    trace["run"]["revision"] = 2
    (folder / "trace.json").write_text(json.dumps(trace))
    assert check(tmp_path)[1] == ["case: the trace belongs to another run or revision"]
    (folder / "trace.json").write_text(original)

    package = json.loads((folder / "package.json").read_text())
    del package["approval_status"]
    package["recommendations"][0]["justification"] = None
    package["recommendations"][0]["patch_check"] = None
    (folder / "package.json").write_text(json.dumps(package))
    report = (folder / "package.md").read_text().replace("## Decision", "")
    (folder / "package.md").write_text(report + "planted")
    assert check(tmp_path, ("planted",))[1] == [
        "case: no approval status",
        "case: the report does not show the decision",
        "case: the fix has no justification",
        "case: the fix has no patch check",
        "case: holds a planted secret",
    ]

    (folder / "trace.json").unlink()
    assert "could not be read" in check(tmp_path)[1][0]
    shutil.rmtree(folder)
    assert check(tmp_path) == (0, ["no recorded packages"])


def test_preflight_requires_final_deliverable_docs() -> None:
    for name in (
        "docs/design-document.md",
        "docs/evaluation-report.md",
        "docs/usage-declaration.md",
        "docs/security-verification.md",
        "docs/demo-rehearsal.md",
        "docs/deployment.md",
    ):
        assert name in verify_submission.REQUIRED_DOCS


def test_missing_docs_check_reports_missing_empty_and_unreadable(
    tmp_path: Path, monkeypatch
) -> None:
    root = tmp_path
    present = root / verify_submission.REQUIRED_DOCS[0]
    present.parent.mkdir(parents=True, exist_ok=True)
    present.write_text("# Present\n", encoding="utf-8")
    missing = verify_submission._missing_required_docs(root)
    assert verify_submission.REQUIRED_DOCS[0] not in missing
    assert "docs/design-document.md" in missing

    present.write_text("  \n", encoding="utf-8")
    assert verify_submission.REQUIRED_DOCS[
        0
    ] in verify_submission._missing_required_docs(root)

    present.write_text("# Present\n", encoding="utf-8")
    original = Path.read_text

    def deny(self: Path, *args, **kwargs):
        if self == present:
            raise PermissionError("locked")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", deny)
    assert verify_submission.REQUIRED_DOCS[
        0
    ] in verify_submission._missing_required_docs(root)

    monkeypatch.setattr(Path, "read_text", original)
    present.write_bytes(b"\xff\xfe\x00invalid utf8")
    assert verify_submission.REQUIRED_DOCS[
        0
    ] in verify_submission._missing_required_docs(root)


def test_snapshot_rejects_mixed_dataset_generations(monkeypatch) -> None:
    monkeypatch.setattr(verify_submission.time, "sleep", lambda _: None)
    real_snapshot = verify_submission._read_dataset_snapshot

    def interleaved_snapshot():
        labels, scenarios = real_snapshot()
        # Simulate a publication swap between the label and scenario reads.
        interleaved_snapshot.calls += 1
        if interleaved_snapshot.calls % 2 == 1:
            return labels + b" ", scenarios
        return labels, scenarios

    interleaved_snapshot.calls = 0
    monkeypatch.setattr(
        verify_submission, "_read_dataset_snapshot", interleaved_snapshot
    )
    _, scenarios, issues = verify_submission._consistent_dataset_snapshot(attempts=2)
    assert scenarios is None
    assert issues


def test_label_isolation_check_catches_leakage(tmp_path: Path) -> None:
    pkg = tmp_path / "packages" / "agent"
    pkg.mkdir(parents=True)
    bad = pkg / "leak.py"
    bad.write_text(
        'PATH = "evaluations/dataset/labels/held_out.json"\n', encoding="utf-8"
    )
    issues = verify_submission._check_no_label_reads(tmp_path)
    assert len(issues) == 1
    assert "held_out.json" in issues[0]


def test_label_isolation_check_catches_indirect_label_paths(tmp_path: Path) -> None:
    pkg = tmp_path / "apps" / "web"
    pkg.mkdir(parents=True)
    (pkg / "loader.ts").write_text('const p = "dataset/labels" + "/x.json";\n')
    issues = verify_submission._check_no_label_reads(tmp_path)
    assert len(issues) == 1


def test_label_isolation_check_ignores_generated_build_directories(
    tmp_path: Path,
) -> None:
    next_cache = tmp_path / "apps" / "web" / ".next" / "dev"
    next_cache.mkdir(parents=True)
    (next_cache / "generated.js").write_text(
        'sourcemap = "evaluations/dataset/labels/held_out.json"\n', encoding="utf-8"
    )
    pycache = tmp_path / "packages" / "agent" / "__pycache__"
    pycache.mkdir(parents=True)
    (pycache / "cached.py").write_text(
        'PATH = "evaluations/dataset/labels/held_out.json"\n', encoding="utf-8"
    )
    assert verify_submission._check_no_label_reads(tmp_path) == []


def test_label_isolation_check_reports_unreadable_product_files(
    tmp_path: Path, monkeypatch
) -> None:
    pkg = tmp_path / "packages" / "agent"
    pkg.mkdir(parents=True)
    unreadable = pkg / "secret.py"
    unreadable.write_text("ok = True\n", encoding="utf-8")

    original = Path.read_text

    def deny(self: Path, *args, **kwargs):
        if self == unreadable:
            raise PermissionError("locked")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", deny)
    issues = verify_submission._check_no_label_reads(tmp_path)
    assert len(issues) == 1
    assert "could not be read" in issues[0]


def test_preflight_refuses_a_foreign_checkout(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(ValueError):
        verify_submission.run_preflight(tmp_path)


def test_preflight_rejects_failed_gate(monkeypatch):
    from types import SimpleNamespace

    metrics = SimpleNamespace(gates=lambda: {"root_cause": False})
    monkeypatch.setattr(verify_submission, "score", lambda *_: metrics)
    assert verify_submission.run_preflight()["ok"] is False


def test_authored_build_directory_is_scanned(tmp_path):
    path = tmp_path / "packages" / "agent" / "build"
    path.mkdir(parents=True)
    (path / "authored.py").write_text("held_out.json")
    assert len(verify_submission._check_no_label_reads(tmp_path)) == 1


def test_label_isolation_check_catches_expected_fix_label_reads(tmp_path: Path) -> None:
    pkg = tmp_path / "packages" / "agent"
    pkg.mkdir(parents=True)
    (pkg / "fix.py").write_text(
        'PATH = "evaluations/unseen-expected-fixes.json"\n', encoding="utf-8"
    )
    issues = verify_submission._check_no_label_reads(tmp_path)
    assert len(issues) == 1
    assert "unseen-expected-fixes" in issues[0]
