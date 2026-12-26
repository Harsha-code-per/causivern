"""Investigate one incident from the command line.

    uv run python -m causivern_agent INCIDENT [--out DIR]

INCIDENT is a v1 bundle, any JSON export, a folder or a zip. Nothing is written except
under --out. Models are used only when CAUSIVERN_FREE_MODELS=1 and a key is present.
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from causivern_connectors.bundles import BundleAdapter, BundleError
from causivern_connectors.normalize import load_incident
from causivern_contracts.models import ApprovalPackage, RunEvent

from .model_pool import ModelPool, pool_config_from_env
from .orchestrator import run_resumable_investigation
from .redaction import redact
from .render import render_markdown


def summary(package: ApprovalPackage) -> str:
    """The one-screen answer an on-call engineer reads first."""
    found, diagnosis = package.classification, package.diagnosis
    root = diagnosis.root_cause if diagnosis else None
    lines = [
        f"Outcome      {package.completion}",
        f"Class        {found.failure_class.value if found else 'unknown'}",
        f"Severity     {found.severity.value if found else 'unknown'}",
        f"Root cause   {root.statement if root else 'Not proven'}",
    ]
    if diagnosis:
        lines += [
            f"Location     {diagnosis.root_cause_location or 'unknown'}",
            f"Confidence   {diagnosis.confidence:.2f}",
        ]
    for fix in package.recommendations[:1]:
        lines.append(f"Proposed fix {fix.description}")
        if fix.justification:
            lines.append(f"Why          {fix.justification}")
    lines += [f"Missing      {note}" for note in package.missing_evidence[:4]]
    cited = {str(i) for i in root.evidence_ids} if root else set()
    for item in package.evidence:
        if str(item.id) in cited:
            lines.append(
                f"Evidence     [{item.source.value}] {item.redacted_content[:160]}"
            )
    lines.append("Status       Pending human approval. Nothing was changed.")
    return "\n".join(" ".join(line.split("\n")) for line in lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="causivern_agent", description=__doc__)
    parser.add_argument("incident", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        payload = load_incident(args.incident)
        adapter = BundleAdapter.from_json(payload)
    except (BundleError, OSError) as exc:
        print(f"Cannot read the incident: {exc}", file=sys.stderr)
        return 2
    config = pool_config_from_env()
    shown = 0

    def show(events: tuple[RunEvent, ...]) -> None:
        nonlocal shown
        for event in events[shown:]:
            print(f"  {event.kind:<14} {event.summary[:140]}", file=sys.stderr)
        shown = len(events)

    result, _ = asyncio.run(
        run_resumable_investigation(
            adapter,
            redact,
            run_id=uuid5(NAMESPACE_URL, f"causivern:cli:{sha256(payload).hexdigest()}"),
            model_pool=ModelPool(config) if config else None,
            data_kind="redacted",
            clock=lambda: datetime.now(UTC),
            on_events=show,
        )
    )
    print(summary(result.package))
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        for name, body in (
            ("package.json", result.package.model_dump_json(indent=2)),
            ("trace.json", result.trace.model_dump_json(indent=2)),
            ("package.md", render_markdown(result.package)),
        ):
            (args.out / name).write_text(body + "\n")
        print(f"Wrote package.json, trace.json and package.md to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
