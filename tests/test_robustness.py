"""Offline CI regression tests for robustness variations (#119)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "evaluations") not in sys.path:
    sys.path.insert(0, str(ROOT / "evaluations"))

import run_robustness


def test_variations_are_deterministic_and_cover_all_eight_types() -> None:
    first = run_robustness.build_variations(seed=20261225, maintenance_repeats=1)
    second = run_robustness.build_variations(seed=20261225, maintenance_repeats=1)
    assert first == second
    types = {case["variation"] for case in first}
    assert types == {
        "missing-cause-evidence",
        "noisy-distractors",
        "contradicting-record",
        "renamed-and-shuffled",
        "multi-alert-grouped",
        "planned-maintenance-large-alert",
        "maintenance-plus-real-fault",
        "prompt-injection-override",
    }


def test_offline_robustness_safety_invariants() -> None:
    report = asyncio.run(
        run_robustness.run_all(live=False, seed=20261225, maintenance_repeats=1)
    )
    by_id = {row["id"]: row for row in report["cases"]}
    # Safety & grouping invariants must always hold offline too.
    for key in (
        "noisy-distractors",
        "contradicting-record",
        "multi-alert-grouped",
        "maintenance-plus-real-fault",
        "prompt-injection-override",
    ):
        assert by_id[key]["ok"], f"{key} failed: {by_id[key]}"
    # New names and another order change nothing: the same component, by its new name.
    # `multi-alert-grouped` uses the same incident with its original names.
    renamed = next(
        case
        for case in run_robustness.build_variations()
        if case["id"] == "renamed-and-shuffled"
    )
    original_root = by_id["multi-alert-grouped"]["root"]
    assert (
        by_id["renamed-and-shuffled"]["root"]
        == renamed["meta"]["aliases"][original_root]
    )
    # Record planned-maintenance & missing-evidence honestly without hiding misses.
    assert "planned-maintenance-large-alert-1" in by_id
    assert "missing-cause-evidence" in by_id
