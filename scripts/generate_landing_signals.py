"""Generate the landing page's alert stream from the synthetic scenario bundles (#97).

Usage:
  python3 scripts/generate_landing_signals.py            # write apps/web/lib/landing-signals.json
  python3 scripts/generate_landing_signals.py --check    # fail if the file is stale

Reads only the scenario bundles (never the evaluator labels). Every line is passed through
the product's redaction. Records from the prompt-injection and secret-leak scenarios are left
out: they exist to attack the investigator, not to decorate a page.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from causivern_agent.redaction import redact

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "evaluations" / "dataset" / "scenarios"
OUTPUT = ROOT / "apps" / "web" / "lib" / "landing-signals.json"
ADVERSARIAL = {"injection-in-log", "secret-in-log"}
MAX_TEXT = 96


def render() -> str:
    items: list[dict[str, str]] = []
    for path in sorted(SCENARIOS.glob("*.json")):
        bundle = json.loads(path.read_text())
        rows = [(s, s["summary"]) for s in bundle["signals"]]
        if path.stem not in ADVERSARIAL:
            rows += [(r, r["content"]) for r in bundle["records"]]
        for row, content in rows:
            text = (
                content
                if isinstance(content, str)
                else json.dumps(content, sort_keys=True)
            )
            clean = redact(" ".join(text.split()))
            items.append(
                {
                    "source": row["source"],
                    "component": row["component"],
                    "at": row["observed_at"][11:16],
                    "text": clean
                    if len(clean) <= MAX_TEXT
                    else clean[: MAX_TEXT - 1] + "…",
                }
            )
    items.sort(key=lambda item: (item["at"], item["component"], item["text"]))
    return json.dumps({"signals": items}, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv[1:]:
        if OUTPUT.read_text() != text:
            print(
                f"{OUTPUT.relative_to(ROOT)} is stale; run scripts/generate_landing_signals.py"
            )
            return 1
        return 0
    OUTPUT.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
