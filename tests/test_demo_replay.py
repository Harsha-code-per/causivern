"""Offline tests for the reproducible demo replay script (#22)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from causivern_contracts.models import ApprovalPackage, RunTrace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import demo_replay


def test_replay_exports_labeled_valid_packages_and_markdown(tmp_path: Path) -> None:
    out_dir = tmp_path / "replay"
    manifest = demo_replay.replay(
        out_dir,
        ("pipeline-oom", "false-alarm-maintenance", "secret-in-log"),
    )
    assert manifest["mode"] == "offline_synthetic_replay"
    assert manifest["credentials_required"] is False
    assert manifest["network_used"] is False

    manifest_file = out_dir / "manifest.json"
    assert manifest_file.is_file()
    loaded = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert len(loaded["scenarios"]) == 3

    for item in loaded["scenarios"]:
        name = item["scenario"]
        pkg = ApprovalPackage.model_validate_json(
            (out_dir / f"{name}.package.json").read_text(encoding="utf-8")
        )
        trace = RunTrace.model_validate_json(
            (out_dir / f"{name}.trace.json").read_text(encoding="utf-8")
        )
        assert pkg.run.id == trace.run.id
        md = (out_dir / f"{name}.package.md").read_text(encoding="utf-8")
        assert "OFFLINE SYNTHETIC REPLAY" in md
        assert f"# Approval package for run {pkg.run.id}" in md


def test_replay_rejects_traversal_and_symlink_outputs(tmp_path: Path) -> None:
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real_dir)

    with pytest.raises(ValueError, match="traversal"):
        demo_replay.replay(tmp_path / ".." / "escape", ("pipeline-oom",))

    with pytest.raises(ValueError, match="symlink"):
        demo_replay.replay(link, ("pipeline-oom",))

    with pytest.raises(ValueError, match="invalid scenario"):
        demo_replay.replay(real_dir, ("../pipeline-oom",))
