"""Command line for the synthetic breakable parcel platform."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .pipeline import (
    DEFAULT_ROOT,
    FAULTS,
    PlatformError,
    break_platform,
    reset,
    run_pipeline,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="demo.platform",
        description="Run, break and investigate a small synthetic parcel data platform.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_ROOT,
        help="Runtime directory (default: data/demo-platform).",
    )
    subcommands.add_parser(
        "reset",
        parents=[common],
        help="Clear runtime state and create the healthy synthetic platform.",
    )
    subcommands.add_parser(
        "run",
        parents=[common],
        help="Run receive, load, SQL transform, publish and the table check.",
    )
    break_parser = subcommands.add_parser(
        "break",
        parents=[common],
        help="Reset, apply one documented change, then run the pipeline.",
    )
    break_parser.add_argument("choice", choices=FAULTS)
    subcommands.add_parser(
        "investigate",
        parents=[common],
        help="Zip the exported evidence and invoke python -m causivern_agent.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "reset":
            root = reset(args.root)
            print(f"Reset the synthetic parcel platform at {root}")
            return 0
        if args.command == "run":
            result = run_pipeline(args.root)
            outcome = "passed" if result.check_passed else "failed"
            print(f"Pipeline run {result.status}; table check {outcome}")
            if result.failed_stage:
                print(f"Failed stage: {result.failed_stage}")
            metrics = result.metrics
            print(
                "Published rows: "
                f"{metrics['published_rows']} (expected {metrics['expected_shipments']}), "
                f"freshness minutes: {metrics['freshness_minutes']}"
            )
            return 0 if result.check_passed else 1
        if args.command == "break":
            root = break_platform(args.choice, args.root)
            result = run_pipeline(args.root)
            print(
                f"Prepared the synthetic platform at {root} for change: {args.choice}"
            )
            outcome = "passed" if result.check_passed else "failed"
            print(f"Pipeline run {result.status}; table check {outcome}")
            if result.failed_stage:
                print(f"Failed stage: {result.failed_stage}")
            return 0 if result.check_passed else 1
        from .investigate import investigate

        investigation = investigate(args.root)
        print(f"Packed exported evidence into {investigation.archive}")
        print(f"Investigation report written to {investigation.report_dir}")
        return investigation.exit_code
    except (OSError, PlatformError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
