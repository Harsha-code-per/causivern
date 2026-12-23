"""The landing alert stream matches the scenario bundles and is redacted (#97)."""

import importlib.util
import json
from pathlib import Path

from causivern_agent.redaction import redact

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "apps" / "web" / "lib" / "landing-signals.json"
GENERATOR = ROOT / "scripts" / "generate_landing_signals.py"


def _generator():
    spec = importlib.util.spec_from_file_location("generate_landing_signals", GENERATOR)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_landing_signals_are_up_to_date() -> None:
    assert DATA.read_text() == _generator().render()


def test_every_line_is_already_redacted_and_adversarial_records_are_left_out() -> None:
    signals = json.loads(DATA.read_text())["signals"]
    assert len(signals) >= 20
    for item in signals:
        assert redact(item["text"]) == item["text"]
    text = DATA.read_text().lower()
    assert "ignore previous instructions" not in text
