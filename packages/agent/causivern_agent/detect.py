"""Signal grouping and severity (#7, #43). Classification itself lives in investigation.py."""

from dataclasses import dataclass
from datetime import timedelta

from causivern_contracts.models import Incident, Severity, Signal

CORRELATION_WINDOW = timedelta(minutes=15)
IMPACT_SEVERITY = {
    "low": Severity.LOW,
    "medium": Severity.MEDIUM,
    "high": Severity.HIGH,
    "critical": Severity.CRITICAL,
}
_SEVERITY_LADDER = (
    Severity.LOW,
    Severity.MEDIUM,
    Severity.HIGH,
    Severity.CRITICAL,
)
UNKNOWN_IMPACT = "Unknown: no usable business impact declaration was retrieved"
MISSING_IMPACT = "Business impact was not available; severity is unknown"
ESTIMATED_SEVERITY = (
    "Business impact was not declared; severity is an estimate from the cited records"
)


@dataclass(frozen=True)
class SeverityInputs:
    impact_level: str | None = None
    impact_summary: str | None = None
    sla_name: str | None = None
    sla_target_minutes: int | None = None
    sla_elapsed_minutes: int | None = None
    downstream_components: tuple[str, ...] = ()


@dataclass(frozen=True)
class SeverityAssessment:
    severity: Severity
    business_impact: str | None
    sla_impact: str | None
    rationale: str
    missing: tuple[str, ...] = ()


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


def _sla_impact(inputs: SeverityInputs) -> tuple[str | None, bool]:
    if (
        inputs.sla_name is None
        or inputs.sla_target_minutes is None
        or inputs.sla_elapsed_minutes is None
    ):
        return None, False
    breached = inputs.sla_elapsed_minutes > inputs.sla_target_minutes
    status = "breached" if breached else "met"
    text = (
        f"SLA {inputs.sla_name} {status}: {inputs.sla_elapsed_minutes} of "
        f"{inputs.sla_target_minutes} minutes elapsed"
    )
    return text, breached


def assess_severity(outcome: str, inputs: SeverityInputs) -> SeverityAssessment:
    """Derive severity from declared impact, SLA and downstream spread.

    Signal wording is never used to guess severity. Without a usable business
    impact declaration the result is explicitly unknown.
    """
    if outcome == "false_alarm":
        return SeverityAssessment(
            severity=Severity.LOW,
            business_impact=inputs.impact_summary,
            sla_impact=_sla_impact(inputs)[0],
            rationale="False alarms are low severity and do not require impact data.",
        )

    sla_impact, sla_breached = _sla_impact(inputs)
    spread = len(inputs.downstream_components)
    spread_reason = (
        f"{spread} downstream component(s) depend on the first affected component"
        if spread
        else None
    )
    base = IMPACT_SEVERITY.get(inputs.impact_level or "")
    if base is None or inputs.impact_summary is None:
        reasons = ["severity is unknown because no usable business impact was declared"]
        if spread_reason:
            reasons.append(spread_reason)
        if sla_impact:
            reasons.append(sla_impact)
        return SeverityAssessment(
            severity=Severity.UNKNOWN,
            business_impact=UNKNOWN_IMPACT,
            sla_impact=sla_impact,
            rationale="; ".join(reasons),
            missing=(MISSING_IMPACT,),
        )

    steps = int(sla_breached) + int(bool(spread))
    severity = _SEVERITY_LADDER[
        min(len(_SEVERITY_LADDER) - 1, _SEVERITY_LADDER.index(base) + steps)
    ]
    reasons = [f"declared {inputs.impact_level} business impact"]
    if spread_reason:
        reasons.append(spread_reason)
    if sla_impact:
        reasons.append(sla_impact)
    return SeverityAssessment(
        severity=severity,
        business_impact=(
            f"{inputs.impact_summary} (declared impact: {inputs.impact_level})"
        ),
        sla_impact=sla_impact,
        rationale=f"Severity is {severity.value} from " + "; ".join(reasons),
    )
