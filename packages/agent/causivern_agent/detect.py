"""Signal grouping and severity (#7). Classification itself lives in investigation.py."""

import re
from datetime import timedelta

from causivern_contracts.models import Incident, Severity, Signal

CORRELATION_WINDOW = timedelta(minutes=15)
SEVERE_WORDS = re.compile(r"fail|stale|down|outage|error|5\d\d", re.IGNORECASE)


def group_signals(incident: Incident) -> tuple[tuple[Signal, ...], Signal]:
    """Signals inside the correlation window of the earliest signal, and that earliest one."""
    first = min(
        incident.signals, key=lambda signal: (signal.observed_at, str(signal.id))
    )
    related = tuple(
        signal
        for signal in incident.signals
        if abs(signal.observed_at - first.observed_at) <= CORRELATION_WINDOW
    )
    return related, first


def severity_for(outcome: str, signals: tuple[Signal, ...]) -> Severity:
    if outcome == "false_alarm":
        return Severity.LOW
    if any(SEVERE_WORDS.search(signal.summary) for signal in signals):
        return Severity.HIGH
    return Severity.MEDIUM
