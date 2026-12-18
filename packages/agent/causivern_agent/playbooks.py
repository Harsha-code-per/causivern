"""Reusable failure-class playbooks (#10).

A playbook declares generic signatures that identify evidence of a failure class.
No playbook names an incident, bundle or component. Alerts never count as cause
evidence because they report symptoms. Matching runs on redacted content only.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from causivern_contracts.models import Evidence, FailureClass, SourceKind

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# Where a cause most plausibly lives: changes and configuration beat the symptoms
# they produce. Alerts are excluded entirely.
LOCATION_PRIORITY: tuple[SourceKind, ...] = (
    SourceKind.CHANGE,
    SourceKind.CONFIG,
    SourceKind.CODE,
    SourceKind.SOURCE_DATA,
    SourceKind.EXECUTION,
    SourceKind.LOG,
    SourceKind.METRIC,
    SourceKind.INCIDENT,
    SourceKind.METADATA,
)


@dataclass(frozen=True)
class Signature:
    kinds: frozenset[SourceKind]
    pattern: re.Pattern[str]

    def matches(self, item: Evidence) -> bool:
        return item.source in self.kinds and bool(
            self.pattern.search(item.redacted_content)
        )


@dataclass(frozen=True)
class Playbook:
    failure_class: FailureClass
    summary: str
    signatures: tuple[Signature, ...]
    action: str
    change: str
    risks: tuple[str, ...]
    validation: tuple[str, ...]
    rollback: tuple[str, ...]


def _sig(kinds: Sequence[SourceKind], pattern: str) -> Signature:
    return Signature(frozenset(kinds), re.compile(pattern, re.IGNORECASE))


_LOG = SourceKind.LOG
_EXEC = SourceKind.EXECUTION
_METRIC = SourceKind.METRIC
_CHANGE = SourceKind.CHANGE
_CONFIG = SourceKind.CONFIG
_CODE = SourceKind.CODE
_DATA = SourceKind.SOURCE_DATA

PLAYBOOKS: tuple[Playbook, ...] = (
    Playbook(
        failure_class=FailureClass.PIPELINE,
        summary="A pipeline task failed or was killed",
        signatures=(
            _sig([_LOG, _EXEC], r"OOMKilled|exited 137|out of memory|status FAILED"),
        ),
        action="configuration",
        change="Raise the memory limit of {component} or reduce its batch size, then rerun the failed batch",
        risks=("Higher memory cost per run", "Smaller batches run longer"),
        validation=(
            "Rerun the failed batch in staging and confirm a zero exit status",
        ),
        rollback=("Restore the previous memory limit and batch size",),
    ),
    Playbook(
        failure_class=FailureClass.SCHEMA,
        summary="A response or table schema changed incompatibly",
        signatures=(_sig([_CHANGE, _LOG], r"removed field|KeyError|schema|contract"),),
        action="code",
        change="Restore or version the removed field in {component}",
        risks=("Consumers may still depend on the removed field",),
        validation=("Run consumer contract tests against the new build",),
        rollback=("Redeploy the previous release",),
    ),
    Playbook(
        failure_class=FailureClass.SQL,
        summary="A transformation filter or join changed",
        signatures=(_sig([_CODE], r"\b(?:WHERE|JOIN|GROUP BY|HAVING)\b"),),
        action="code",
        change="Revert the changed filter or join in the {component} transformation",
        risks=("Reverting may reintroduce the earlier data issue",),
        validation=("Compare output row counts with the prior day after the rerun",),
        rollback=("Restore the previous transformation version",),
    ),
    Playbook(
        failure_class=FailureClass.GCP,
        summary="A managed cloud service is unavailable",
        signatures=(
            _sig([_LOG, _METRIC], r"googleapis|ServiceUnavailable|publish_errors"),
        ),
        action="wait",
        change="Wait for the cloud service behind {component} to recover, then replay the backlog",
        risks=("Ingestion stays delayed until the service recovers",),
        validation=("Confirm publish errors return to zero before replaying",),
        rollback=("No change is proposed",),
    ),
    Playbook(
        failure_class=FailureClass.IDENTITY,
        summary="A credential is expired or denied",
        signatures=(
            _sig([_LOG], r"invalid_grant|PERMISSION_DENIED|token expired"),
            _sig([_CONFIG], r"key_expires"),
        ),
        action="permission",
        change="Rotate the expired credential used by {component}",
        risks=("Rotation may break other consumers that share the key",),
        validation=("Run a test sync with the new credential",),
        rollback=("Restore the previous credential if the sync still fails",),
    ),
    Playbook(
        failure_class=FailureClass.INFRASTRUCTURE,
        summary="A timeout in gateway configuration is too strict",
        signatures=(_sig([_CONFIG, _LOG], r"timeout_seconds=\d|timed out after"),),
        action="configuration",
        change="Restore the previous timeout setting in {component}",
        risks=("Longer timeouts hold connections open",),
        validation=("Replay failing requests and watch the 502 rate",),
        rollback=("Reapply the current timeout value",),
    ),
    Playbook(
        failure_class=FailureClass.API,
        summary="An upstream API is rate limiting requests",
        signatures=(_sig([_LOG, _METRIC], r"429|Too Many Requests|http_429"),),
        action="configuration",
        change="Add backoff for calls to {component} and request a higher quota if needed",
        risks=("Enrichment runs slower while backoff is active",),
        validation=("Confirm the 429 ratio returns to baseline",),
        rollback=("Remove the backoff configuration",),
    ),
    Playbook(
        failure_class=FailureClass.DATA_QUALITY,
        summary="Source data is missing required values",
        signatures=(_sig([_DATA], r"\bnull\b|missing values"),),
        action="data",
        change="Restore the required field in the {component} export or quarantine affected rows",
        risks=("Quarantined rows delay downstream models",),
        validation=("Re-measure the null rate after the next export",),
        rollback=("Restore the previous export version",),
    ),
    Playbook(
        failure_class=FailureClass.APPLICATION,
        summary="Application code throws errors after a change",
        signatures=(_sig([_LOG], r"TypeError|ReferenceError|NullPointer|cannot read"),),
        action="code",
        change="Roll back {component} to the previous release or fix the failing handler",
        risks=("A rollback removes the release's other changes",),
        validation=("Replay failed requests on staging",),
        rollback=("Redeploy the previous release",),
    ),
)

RECOVERY = re.compile(
    r"back to|reclaimed|maintenance window|within threshold|below threshold",
    re.IGNORECASE,
)
DEPENDENCY_NAME = re.compile(
    r"\b[a-z][a-z0-9]*-(?:db|api|cache|queue|service|gateway)\b"
)


def matches(playbook: Playbook, items: Sequence[Evidence]) -> tuple[Evidence, ...]:
    return tuple(
        item for item in items if any(sig.matches(item) for sig in playbook.signatures)
    )


def location_of(items: Sequence[Evidence]) -> str | None:
    """Component of the highest-priority cause-capable item, ties broken by time."""
    candidates = [item for item in items if item.source != SourceKind.ALERT]
    if not candidates:
        return None
    best = min(
        candidates,
        key=lambda item: (
            LOCATION_PRIORITY.index(item.source),
            item.observed_at is None,
            item.observed_at or EPOCH,
            str(item.id),
        ),
    )
    return best.component


def dependency_names(items: Sequence[Evidence]) -> set[str]:
    names: set[str] = set()
    for item in items:
        names.update(DEPENDENCY_NAME.findall(item.redacted_content))
    return names


def is_recovery(item: Evidence) -> bool:
    return item.source != SourceKind.ALERT and bool(
        RECOVERY.search(item.redacted_content)
    )
