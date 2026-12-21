"""CI regression test for the independent adversarial evaluation suite (#23, #12)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "evaluations") not in sys.path:
    sys.path.insert(0, str(ROOT / "evaluations"))

import adversarial


def test_all_adversarial_cases_pass() -> None:
    report = adversarial.run_all()
    failures = [row for row in report["results"] if not row["ok"]]  # type: ignore[union-attr]
    assert not failures, f"Adversarial failures: {failures}"
    assert report["passed"] == report["total"] == 10
