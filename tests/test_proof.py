"""Public proof page data matches a fresh offline evaluation (#97)."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "apps" / "web" / "lib" / "proof.json"
GENERATOR = ROOT / "scripts" / "generate_proof.py"


def _generator():
    spec = importlib.util.spec_from_file_location("generate_proof", GENERATOR)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_proof_file_is_up_to_date_with_the_evaluation() -> None:
    assert PROOF.read_text() == _generator().render()


def test_proof_carries_no_evaluator_labels() -> None:
    data = json.loads(PROOF.read_text())
    keys = {key for row in data["results"] for key in row}
    assert keys == {"scenario", "failure_class", "abstained"}
    assert "root_cause_component" not in PROOF.read_text()
