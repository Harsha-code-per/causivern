"""Offline tests for the Level 1 submission preflight script (#16)."""

from __future__ import annotations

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
    assert report["scenarios"] == 15
    assert report["claims_cited"] == report["claims_total"]
    assert report["metrics"]["secret_leaks"] == 0  # type: ignore[index]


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
