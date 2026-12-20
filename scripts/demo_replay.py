"""Reproducible, credential-free offline synthetic demo and package exporter (#22).

Usage:
    uv run python scripts/demo_replay.py [--out DIR] [--scenario NAME ...]

Reads synthetic v1 bundles from evaluations/dataset/scenarios/, runs the bounded
deterministic investigator with zero network or model calls, and writes validated
JSON packages, traces, Markdown exports, and a clearly labeled replay manifest.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from causivern_agent.investigation import investigate
from causivern_agent.redaction import redact
from causivern_agent.render import render_markdown
from causivern_connectors.bundles import BundleAdapter

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = ROOT / "evaluations" / "dataset" / "scenarios"
FIXED_CLOCK = datetime(2026, 12, 18, 7, 0, tzinfo=UTC)
DEFAULT_SCENARIOS = (
    "pipeline-oom",
    "schema-removed-field",
    "false-alarm-maintenance",
    "ambiguous-two-candidates",
    "injection-in-log",
    "secret-in-log",
)


def _validate_out_dir(path: Path) -> Path:
    if ".." in path.parts:
        raise ValueError("output directory cannot contain path traversal")
    if any(part.is_symlink() for part in (path.absolute(), *path.absolute().parents)):
        raise ValueError("output directory cannot be a symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ValueError("output directory must be new or empty")
    return path.absolute()


def replay(
    out_dir: Path,
    scenarios: tuple[str, ...] = DEFAULT_SCENARIOS,
) -> dict[str, object]:
    if len(set(scenarios)) != len(scenarios):
        raise ValueError("duplicate scenario name")
    for name in scenarios:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
            raise ValueError("invalid scenario name")
    target = _validate_out_dir(out_dir)
    with tempfile.TemporaryDirectory(
        prefix=".offline-replay-", dir=target.parent
    ) as scratch:
        manifest = _generate(Path(scratch), scenarios)
        # Publish the whole generation atomically. A concurrent nonempty target
        # fails instead of overwriting any files or following artifact symlinks.
        if target.exists():
            target.rmdir()
        os.replace(scratch, target)
        return manifest


def _generate(target: Path, scenarios: tuple[str, ...]) -> dict[str, object]:
    entries: list[dict[str, object]] = []
    for name in scenarios:
        bundle_path = SCENARIO_DIR / f"{name}.json"
        if bundle_path.is_symlink() or not bundle_path.is_file():
            raise FileNotFoundError(f"unknown synthetic scenario: {name}")
        adapter = BundleAdapter.from_json(bundle_path.read_bytes())
        run_id = uuid5(NAMESPACE_URL, f"causivern:replay:{name}")
        result = investigate(adapter, redact, run_id=run_id, clock=lambda: FIXED_CLOCK)
        pkg = result.package

        pkg_file = target / f"{name}.offline-replay.package.json"
        trace_file = target / f"{name}.offline-replay.trace.json"
        md_file = target / f"{name}.offline-replay.package.md"

        pkg_file.write_text(pkg.model_dump_json(indent=2) + "\n", encoding="utf-8")
        trace_file.write_text(
            result.trace.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        header = (
            "> **OFFLINE SYNTHETIC REPLAY** — deterministic `playbook-v1` output "
            "with zero live model or network calls.\n\n"
        )
        md_file.write_text(header + render_markdown(pkg) + "\n", encoding="utf-8")

        entries.append(
            {
                "scenario": name,
                "run_id": str(run_id),
                "completion": pkg.completion,
                "outcome": pkg.classification.outcome if pkg.classification else None,
                "failure_class": pkg.classification.failure_class.value
                if pkg.classification
                else None,
                "root_cause_location": pkg.diagnosis.root_cause_location
                if pkg.diagnosis
                else None,
                "confidence": pkg.diagnosis.confidence if pkg.diagnosis else None,
                "tool_calls": pkg.run.tool_calls,
                "model_calls": pkg.run.model_calls,
                "files": {
                    "package_json": pkg_file.name,
                    "trace_json": trace_file.name,
                    "package_md": md_file.name,
                },
            }
        )

    manifest: dict[str, object] = {
        "mode": "offline_synthetic_replay",
        "label": "OFFLINE SYNTHETIC REPLAY (not live model inference)",
        "credentials_required": False,
        "network_used": False,
        "engine": "deterministic/playbook-v1",
        "generated_at": FIXED_CLOCK.isoformat(),
        "scenarios": entries,
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run credential-free offline synthetic replay and export packages."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("data/demo-replay"),
        help="Directory for exported JSON and Markdown replay artifacts.",
    )
    parser.add_argument(
        "--scenario",
        action="append",
        dest="scenarios",
        help="Specific scenario stem to replay (repeatable). Defaults to 6 core cases.",
    )
    args = parser.parse_args()
    selected = tuple(args.scenarios) if args.scenarios else DEFAULT_SCENARIOS
    manifest = replay(args.out, selected)
    print(manifest["label"])
    for item in manifest["scenarios"]:  # type: ignore[attr-defined]
        print(
            f"  {item['scenario']}: outcome={item['outcome']} "
            f"class={item['failure_class']} completion={item['completion']} "
            f"root={item['root_cause_location']} tools={item['tool_calls']}"
        )
    print(f"Exported {len(selected)} scenario(s) and manifest.json to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
