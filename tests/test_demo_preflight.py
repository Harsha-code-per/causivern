"""Offline tests for the final demo rehearsal preflight script (#24)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import demo_preflight

EXPECTED_REPLAY_SCENARIOS = 6


def test_demo_preflight_passes_offline_with_labeled_fallback() -> None:
    report = demo_preflight.run_demo_preflight()
    assert report["ok"] is True
    assert report["missing_deliverables"] == []
    assert report["replay_issues"] == []
    assert report["replay_scenarios"] == EXPECTED_REPLAY_SCENARIOS
    assert report["credentials_required"] is False
    assert report["network_used"] is False


def test_demo_preflight_refuses_a_foreign_checkout(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        demo_preflight.run_demo_preflight(tmp_path)


def test_demo_preflight_reports_missing_or_empty_deliverables(tmp_path: Path) -> None:
    missing = demo_preflight.check_deliverables(tmp_path)
    assert missing == list(demo_preflight.REQUIRED_DELIVERABLES)
    sample = tmp_path / demo_preflight.REQUIRED_DELIVERABLES[0]
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text("  \n", encoding="utf-8")
    assert demo_preflight.REQUIRED_DELIVERABLES[0] in demo_preflight.check_deliverables(
        tmp_path
    )
    sample.write_text("# Present\n", encoding="utf-8")
    assert demo_preflight.REQUIRED_DELIVERABLES[
        0
    ] not in demo_preflight.check_deliverables(tmp_path)


def test_demo_preflight_treats_unreadable_deliverable_as_missing(
    tmp_path: Path, monkeypatch
) -> None:
    sample = tmp_path / demo_preflight.REQUIRED_DELIVERABLES[0]
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text("# Present\n", encoding="utf-8")
    original = Path.read_text

    def deny(self: Path, *args, **kwargs):
        if self == sample:
            raise PermissionError("locked")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", deny)
    assert demo_preflight.REQUIRED_DELIVERABLES[0] in demo_preflight.check_deliverables(
        tmp_path
    )


def test_preflight_rejects_corrupt_export(tmp_path):
    out = tmp_path / "replay"
    manifest = demo_preflight.replay(out, demo_preflight.DEFAULT_SCENARIOS)
    first = manifest["scenarios"][0]
    (out / first["files"]["package_json"]).write_text("{}")
    assert any(
        "invalid package or trace" in issue
        for issue in demo_preflight._check_replay(out, manifest)
    )
