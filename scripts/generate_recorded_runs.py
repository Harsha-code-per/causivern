"""Generate the public demo data from the recorded agent runs (#101).

Usage:
  python3 scripts/generate_recorded_runs.py            # write the JSON
  python3 scripts/generate_recorded_runs.py --check    # fail if the file is stale

Reads docs/evidence/*/{package,trace}.json, validates them against the contract and keeps
what the web app shows. Nothing is edited, so the demo is exactly what the agent produced.
"""

import json
import sys
from pathlib import Path

from causivern_contracts.models import ApprovalPackage, RunTrace

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence"
OUTPUT = ROOT / "apps" / "web" / "lib" / "recorded-runs.json"
# Shown first: the incident the landing page follows.
LEAD = "api-rate-limit"


def render() -> str:
    folders = sorted(
        (path.parent for path in EVIDENCE.glob("*/package.json")),
        key=lambda path: (path.name != LEAD, path.name),
    )
    runs = []
    for folder in folders:
        package = ApprovalPackage.model_validate_json(
            (folder / "package.json").read_text()
        )
        trace = RunTrace.model_validate_json((folder / "trace.json").read_text())
        if trace.run.id != package.run.id:
            raise SystemExit(f"{folder.name}: the trace belongs to another run")
        runs.append(
            {
                "name": folder.name,
                "package": package.model_dump(mode="json"),
                "events": [
                    event.model_dump(
                        mode="json",
                        include={"sequence", "occurred_at", "kind", "summary"},
                    )
                    for event in trace.events
                ],
            }
        )
    return json.dumps(runs, separators=(",", ":"), ensure_ascii=False) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv[1:]:
        if OUTPUT.read_text() != text:
            print(
                f"{OUTPUT.relative_to(ROOT)} is stale; run scripts/generate_recorded_runs.py"
            )
            return 1
        return 0
    OUTPUT.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
