"""The public demo shows exactly what docs/evidence holds (#101)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_demo_data_matches_the_recorded_runs() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/generate_recorded_runs.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
