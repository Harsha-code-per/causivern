"""Bounded, deterministic investigation (#9) with verification (#11), diagnosis (#12)
and proposed-only recommendations (#17).

Every claim cites evidence that a read-only tool actually retrieved. Competing or
missing evidence yields an abstention with confidence at most 0.5, never a guess.
The "model" here is the playbook registry: no LLM is called, so no model usage.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from causivern_connectors.bundles import MAX_RECORDS, BundleAdapter, RecordQuery
from causivern_connectors.tools import ReadOnlyEvidenceTools
from causivern_contracts.models import (
    ApprovalPackage,
    BlastRadius,
    CausalLink,
    Claim,
    Classification,
    Diagnosis,
    Evidence,
    FailureClass,
    Hypothesis,
    Recommendation,
    Run,
    RunEvent,
    RunTrace,
    Signal,
    SourceKind,
    ToolEvent,
    Usage,
)
from pydantic import ValidationError

from .detect import (
    CORRELATION_WINDOW,
    SeverityAssessment,
    SeverityInputs,
    assess_severity,
    group_signals,
)
from .playbooks import (
    PLAYBOOKS,
    Playbook,
    dependency_names,
    is_recovery,
    location_of,
    matches,
)
from .timeline import (
    build_blast_radius,
    build_dependencies,
    build_timeline,
    clock_conflicts,
)

PAGE_SIZE = 500
PROVIDER = "deterministic"
MODEL = "playbook-v1"
PROMPT_VERSION = "playbook-1"
MAX_CONFIDENCE = 0.9
UNDETERMINED_CONFIDENCE = 0.3
FALLBACK_CONFIDENCE = 0.35
MISSING_FALLBACK = "No known failure signature matched; manual review is needed"
UNSUPPORTED_SYMPTOM = (
    "No retrieved record supports the earliest signal; the symptom is unsupported"
)
UNREAD_RECOVERY = (
    "Not every record was read, so the recovery signal cannot close the incident"
)
FLAGGED_LISTING_LIMIT = 50
# Records of observed state (metrics, logs, executions, source data) can support a symptom.
_OBSERVED_EFFECT = frozenset(
    {SourceKind.METRIC, SourceKind.LOG, SourceKind.EXECUTION, SourceKind.SOURCE_DATA}
)


class InvestigationError(RuntimeError):
    """Raised when an internal reference fails verification."""


@dataclass(frozen=True)
class InvestigationBudget:
    max_tool_calls: int = 20


@dataclass(frozen=True)
class InvestigationResult:
    package: ApprovalPackage
    trace: RunTrace


@dataclass(frozen=True)
class _Decision:
    classification: Classification | None
    diagnosis: Diagnosis | None
    hypotheses: tuple[Hypothesis, ...]
    recommendations: tuple[Recommendation, ...]
    completion: str
    extra_missing: tuple[str, ...]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _id(run_id: UUID, label: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"causivern:run:{run_id}:{label}")


def _ids(items: Sequence[Evidence]) -> tuple[UUID, ...]:
    return tuple(dict.fromkeys(item.id for item in items))


def investigate(
    adapter: BundleAdapter,
    sanitize: Callable[[str], str],
    *,
    run_id: UUID,
    revision: int = 1,
    budget: InvestigationBudget = InvestigationBudget(),
    clock: Callable[[], datetime] = _utc_now,
    allowed_sources: Iterable[SourceKind] = tuple(SourceKind),
    sequence_start: int = 0,
) -> InvestigationResult:
    """Run one bounded investigation.

    `sequence_start` continues the event numbering of an earlier revision of the same
    run, so an event cursor from that revision still selects only newer events.
    """
    started = clock()
    incident = adapter.project_incident(sanitize)
    tools = ReadOnlyEvidenceTools(
        adapter, sanitize, allowed_sources=allowed_sources, clock=clock
    )
    events: list[RunEvent] = []
    tool_events: list[ToolEvent] = []
    evidence: dict[UUID, Evidence] = {}
    # One canonical evidence ID per record locator. Retrievals of the same record
    # reuse it, so references never point at duplicate evidence.
    canonical: dict[UUID, UUID] = {}
    by_locator: dict[str, UUID] = {}
    flagged: set[UUID] = set()
    missing: list[str] = []

    def note(
        kind: str, summary: str, ids: Sequence[UUID] = (), tool: UUID | None = None
    ):
        events.append(
            RunEvent(
                run_id=run_id,
                sequence=sequence_start + len(events) + 1,
                occurred_at=clock(),
                kind=kind,  # type: ignore[arg-type]
                summary=summary,
                evidence_ids=tuple(ids),
                tool_event_id=tool,
            )
        )

    note("state", "investigating")
    offset = 0
    complete_read = False
    while True:
        if len(tool_events) >= budget.max_tool_calls:
            note("budget", "tool call budget reached before all records were read")
            missing.append(
                "The tool budget ended the read before every record was checked"
            )
            break
        outcome = tools.list_records(RecordQuery(offset=offset, limit=PAGE_SIZE))
        for item in outcome.evidence:
            if item.locator not in by_locator:
                by_locator[item.locator] = item.id
                evidence[item.id] = item
            canonical[item.id] = by_locator[item.locator]
        tool_events.append(
            outcome.event.model_copy(
                update={
                    "evidence_ids": tuple(
                        dict.fromkeys(
                            canonical.get(item_id, item_id)
                            for item_id in outcome.event.evidence_ids
                        )
                    )
                }
            )
        )
        note(
            "tool",
            f"read {len(outcome.evidence)} records at offset {offset}",
            [item.id for item in outcome.evidence],
            outcome.event.id,
        )
        if outcome.event.status != "success":
            missing.append("A source read failed")
            break
        flagged.update(
            canonical.get(item_id, item_id) for item_id in outcome.flagged_record_ids
        )
        # A page shorter than PAGE_SIZE is the last one. A full page that reaches the
        # maximum record count is also the last, since a bundle cannot hold more.
        if outcome.scanned < PAGE_SIZE or offset + outcome.scanned >= MAX_RECORDS:
            complete_read = True
            break
        offset += PAGE_SIZE

    if flagged:
        flagged_ids = sorted(flagged, key=str)
        note(
            "loop",
            f"{len(flagged)} records held instruction-like text; not used as cause evidence",
            flagged_ids[:FLAGGED_LISTING_LIMIT],
        )
        # The record IDs stay visible in the package so reviewers can see which
        # retrieved content was treated as untrusted.
        for flagged_id in flagged_ids[:FLAGGED_LISTING_LIMIT]:
            missing.append(
                f"Record {flagged_id} held instruction-like text and was not used as cause evidence"
            )
        if len(flagged_ids) > FLAGGED_LISTING_LIMIT:
            missing.append(
                f"{len(flagged_ids) - FLAGGED_LISTING_LIMIT} more flagged records were not used as cause evidence"
            )
    all_items = tuple(evidence.values())
    impact = adapter.impact
    impact_id = by_locator.get(impact.locator) if impact is not None else None
    if impact_id in flagged:
        impact_id = None
    sla = adapter.sla
    sla_id = by_locator.get(sla.locator) if sla is not None else None
    if sla_id in flagged:
        sla_id = None
    context_ids = tuple(
        dict.fromkeys(item for item in (impact_id, sla_id) if item is not None)
    )
    usable = tuple(
        item
        for item in all_items
        if item.id not in flagged and item.id not in context_ids
    )
    related, first_signal = group_signals(incident)
    dependencies, cycles = build_dependencies(usable)
    for cycle in cycles:
        note("loop", cycle)
    blast = build_blast_radius(first_signal.component, dependencies, cycles)
    severity_inputs = SeverityInputs(
        impact_level=impact.level if impact is not None and impact_id else None,
        impact_summary=(
            sanitize(impact.summary)
            if impact is not None and impact_id and impact.summary
            else None
        ),
        sla_name=(
            sanitize(sla.name) if sla is not None and sla_id and sla.name else None
        ),
        sla_target_minutes=(sla.target_minutes if sla is not None and sla_id else None),
        sla_elapsed_minutes=(
            sla.elapsed_minutes if sla is not None and sla_id else None
        ),
        downstream_components=blast.downstream,
    )

    decision = _decide(
        run_id=run_id,
        first_signal=first_signal,
        related=related,
        usable=usable,
        missing=missing,
        complete_read=complete_read,
        blast_radius=blast,
        severity_inputs=severity_inputs,
        context_evidence_ids=context_ids,
    )

    timeline = build_timeline(usable)
    conflicts = clock_conflicts(usable)
    if conflicts:
        missing.append(
            f"{len(conflicts)} records have observed times after retrieval; "
            "they are excluded from the timeline"
        )
    note("diagnosis", decision.completion)
    for recommendation in decision.recommendations:
        note("recommendation", recommendation.description)
    note("state", "awaiting_review")

    generated = clock()
    run_state = "awaiting_review"
    tool_tuple = tuple(tool_events)
    usage = (
        Usage(
            provider=PROVIDER,
            model=MODEL,
            prompt_version=PROMPT_VERSION,
            model_calls=0,
            tool_calls=len(tool_tuple),
            elapsed_ms=max(0, int((generated - started).total_seconds() * 1000)),
        ),
    )
    run = Run(
        schema_version="1.0",
        id=run_id,
        incident_id=incident.id,
        revision=revision,
        state=run_state,  # type: ignore[arg-type]
        created_at=started,
        model_calls=0,
        tool_calls=len(tool_tuple),
    )
    missing_all = tuple(dict.fromkeys([*missing, *decision.extra_missing]))
    evidence_tuple = tuple(evidence.values())
    try:
        package = ApprovalPackage(
            schema_version="1.0",
            incident=incident,
            run=run,
            generated_at=generated,
            classification=decision.classification,
            evidence=evidence_tuple,
            hypotheses=decision.hypotheses,
            timeline=timeline,
            dependencies=dependencies,
            blast_radius=blast,
            diagnosis=decision.diagnosis,
            recommendations=decision.recommendations,
            tool_events=tool_tuple,
            usage=usage,
            missing_evidence=missing_all,
            completion=decision.completion,  # type: ignore[arg-type]
        )
    except ValidationError:
        # Never report claims that fail contract validation. Only the failure is kept.
        run = run.model_copy(update={"state": "failed"})
        package = ApprovalPackage(
            schema_version="1.0",
            incident=incident,
            run=run,
            generated_at=generated,
            evidence=evidence_tuple,
            tool_events=tool_tuple,
            usage=usage,
            missing_evidence=(
                "Assembled result failed validation; no claims are reported",
            ),
            completion="partial",
        )
    trace = RunTrace(
        run=package.run,
        events=tuple(events),
        tool_events=tool_tuple,
        evidence=evidence_tuple,
        usage=usage,
    )
    return InvestigationResult(package=package, trace=trace)


def _decide(
    *,
    run_id: UUID,
    first_signal: Signal,
    related: tuple[Signal, ...],
    usable: tuple[Evidence, ...],
    missing: list[str],
    complete_read: bool,
    blast_radius: BlastRadius,
    severity_inputs: SeverityInputs,
    context_evidence_ids: tuple[UUID, ...],
) -> _Decision:
    if not usable:
        return _Decision(
            None,
            None,
            (),
            (),
            "partial",
            ("No records were retrieved from the bundle",),
        )

    if not complete_read:
        missing.append("Not every record was read, so absent evidence is unconfirmed")
    related_ids = tuple(signal.id for signal in related)
    spread_ids = blast_radius.evidence_ids if blast_radius.downstream else ()
    evidence_extra = tuple(dict.fromkeys((*context_evidence_ids, *spread_ids)))
    assessment = assess_severity("incident", severity_inputs)

    hits = {pb: matches(pb, usable) for pb in PLAYBOOKS}
    hits = {pb: items for pb, items in hits.items() if items}
    ranked = sorted(hits.items(), key=lambda pair: -len(pair[1]))
    recovered = any(is_recovery(item) for item in usable)

    if not hits and recovered:
        if not complete_read:
            # Unread records could contradict the recovery, so no false alarm is claimed.
            return _Decision(None, None, (), (), "partial", (UNREAD_RECOVERY,))
        recovery_items = tuple(item for item in usable if is_recovery(item))
        false_alarm = assess_severity("false_alarm", severity_inputs)
        classification = Classification(
            outcome="false_alarm",
            failure_class=FailureClass.UNKNOWN,
            severity=false_alarm.severity,
            rationale="Recovery is recorded and no failure signature matched the retrieved records.",
            first_affected_component=first_signal.component,
            related_signal_ids=related_ids,
            evidence_ids=_ids(recovery_items),
        )
        return _Decision(classification, None, (), (), "false_alarm", ())

    symptom_items = _symptom_items(usable, first_signal)
    if not symptom_items:
        return _Decision(None, None, (), (), "partial", (UNSUPPORTED_SYMPTOM,))
    symptom = Claim(
        id=_id(run_id, "symptom"),
        statement=first_signal.summary,
        evidence_ids=_ids(symptom_items),
    )
    # Unread records can contradict a match, so only a complete read may be approved.
    completion = "complete" if complete_read else "partial"

    tie = len(ranked) > 1 and len(ranked[0][1]) == len(ranked[1][1])

    if hits and not tie:
        winner, winner_items = ranked[0]
        location = location_of(winner_items)
        if location is None:  # only alerts matched; alerts are never cause evidence
            raise InvestigationError("cause match without a cause-capable component")
        others = len(ranked) - 1
        confidence = min(MAX_CONFIDENCE, 0.5 + 0.1 * len(winner_items))
        if others:
            confidence -= 0.1
        if recovered:
            confidence -= 0.1
        rationale = (
            f"{len(winner_items)} retrieved records match the {winner.failure_class.value} "
            f"signatures; {others} competing class(es) matched fewer records."
        )
        root_ids = _ids(winner_items)
        root = Claim(
            id=_id(run_id, "root"),
            statement=f"{winner.summary} in {location}",
            evidence_ids=root_ids,
        )
        classification = Classification(
            outcome="incident",
            failure_class=winner.failure_class,
            severity=assessment.severity,
            rationale=(
                f"{winner.summary}; retrieved evidence supports this class. "
                f"{assessment.rationale}."
            ),
            business_impact=assessment.business_impact,
            sla_impact=assessment.sla_impact,
            first_affected_component=first_signal.component,
            related_signal_ids=related_ids,
            evidence_ids=tuple(dict.fromkeys((*root_ids, *evidence_extra))),
        )
        diagnosis = Diagnosis(
            symptom=symptom,
            root_cause=root,
            root_cause_location=location,
            causal_chain=(_link(root, symptom),),
            confidence=round(confidence, 2),
            confidence_rationale=rationale,
        )
        hypotheses = tuple(
            _hypothesis(run_id, pb, items, supported=pb is winner)
            for pb, items in ranked
        )
        recommendation = Recommendation(
            action=winner.action,  # type: ignore[arg-type]
            description=winner.change.format(component=location),
            location=location,
            risks=winner.risks,
            impacted_components=(location,),
            validation=winner.validation,
            rollback=winner.rollback,
            evidence_ids=root_ids,
        )
        return _Decision(
            classification,
            diagnosis,
            hypotheses,
            (recommendation,),
            completion,
            assessment.missing,
        )

    if hits and tie:
        tied_items = tuple(item for _, items in ranked for item in items)
        return _abstain(
            symptom,
            hypotheses=tuple(
                _hypothesis(run_id, pb, items, supported=False) for pb, items in ranked
            ),
            evidence_ids=_ids(tied_items),
            reason="Two failure classes have equal evidence; the retrieved records cannot separate them",
            failure_class=FailureClass.UNKNOWN,
            first_component=first_signal.component,
            related_ids=related_ids,
            assessment=assessment,
            evidence_extra=evidence_extra,
        )

    names = dependency_names(usable)
    location = location_of(usable)
    if len(names) >= 2 or location is None:
        return _abstain(
            symptom,
            hypotheses=(),
            evidence_ids=_ids(usable),
            reason=(
                "Retrieved records name more than one dependency: "
                + ", ".join(sorted(names))
                if len(names) >= 2
                else "No cause-capable record was retrieved"
            ),
            failure_class=FailureClass.UNKNOWN,
            first_component=first_signal.component,
            related_ids=related_ids,
            assessment=assessment,
            evidence_extra=evidence_extra,
        )

    location_items = tuple(item for item in usable if item.component == location)
    root = Claim(
        id=_id(run_id, "root"),
        statement=f"Probable location in {location}; no known failure signature matched",
        evidence_ids=_ids(location_items),
    )
    classification = Classification(
        outcome="incident",
        failure_class=FailureClass.UNKNOWN,
        severity=assessment.severity,
        rationale=(
            "No failure signature matched; the classification is unknown. "
            f"{assessment.rationale}."
        ),
        business_impact=assessment.business_impact,
        sla_impact=assessment.sla_impact,
        first_affected_component=first_signal.component,
        related_signal_ids=related_ids,
        evidence_ids=tuple(dict.fromkeys((*_ids(usable), *evidence_extra))),
    )
    diagnosis = Diagnosis(
        symptom=symptom,
        root_cause=root,
        root_cause_location=location,
        causal_chain=(_link(root, symptom),),
        confidence=FALLBACK_CONFIDENCE,
        confidence_rationale="Location is inferred from record priority only, not from a matched cause.",
        missing_evidence=(MISSING_FALLBACK,),
    )
    recommendation = Recommendation(
        action="escalate",
        description=f"Ask the owner of {location} to confirm the cause before any change",
        location=location,
        risks=("The cause is unconfirmed, so a change may not fix it",),
        impacted_components=(location,),
        validation=("Confirm the failing path and its recent changes",),
        rollback=("No change is proposed",),
        evidence_ids=_ids(location_items),
    )
    return _Decision(
        classification,
        diagnosis,
        (),
        (recommendation,),
        "partial",
        (MISSING_FALLBACK, *assessment.missing),
    )


def _symptom_items(usable: Sequence[Evidence], signal: Signal) -> tuple[Evidence, ...]:
    """Records that support the symptom: same component first, else observed effects nearby."""
    same = tuple(item for item in usable if item.component == signal.component)
    if same:
        return same
    return tuple(
        item
        for item in usable
        if item.source in _OBSERVED_EFFECT
        and item.observed_at is not None
        and abs(item.observed_at - signal.observed_at) <= CORRELATION_WINDOW
    )


def _link(root: Claim, symptom: Claim) -> CausalLink:
    return CausalLink(
        cause_claim_id=root.id,
        effect_claim_id=symptom.id,
        evidence_ids=tuple(dict.fromkeys((*root.evidence_ids, *symptom.evidence_ids))),
    )


def _hypothesis(
    run_id: UUID, pb: Playbook, items: Sequence[Evidence], *, supported: bool
) -> Hypothesis:
    ids = _ids(items)
    return Hypothesis(
        id=_id(run_id, f"hypothesis:{pb.failure_class.value}"),
        statement=pb.summary,
        status="supported" if supported else "open",
        supporting_evidence_ids=ids,
        missing_evidence=() if supported else ("Competing evidence is not resolved",),
    )


def _abstain(
    symptom: Claim,
    *,
    hypotheses: tuple[Hypothesis, ...],
    evidence_ids: tuple[UUID, ...],
    reason: str,
    failure_class: FailureClass,
    first_component: str,
    related_ids: tuple[UUID, ...],
    assessment: SeverityAssessment,
    evidence_extra: tuple[UUID, ...],
) -> _Decision:
    classification = Classification(
        outcome="incident",
        failure_class=failure_class,
        severity=assessment.severity,
        rationale=(
            "The root cause is not determined; see missing evidence. "
            f"{assessment.rationale}."
        ),
        business_impact=assessment.business_impact,
        sla_impact=assessment.sla_impact,
        first_affected_component=first_component,
        related_signal_ids=related_ids,
        evidence_ids=tuple(dict.fromkeys((*evidence_ids, *evidence_extra))),
    )
    diagnosis = Diagnosis(
        symptom=symptom,
        confidence=UNDETERMINED_CONFIDENCE,
        confidence_rationale=reason,
        missing_evidence=(reason,),
    )
    recommendation = Recommendation(
        action="escalate",
        description="Ask the on-call owner to confirm the cause; the evidence points at more than one candidate",
        impacted_components=(),
        risks=("Acting on one candidate may hide the real cause",),
        validation=("Collect the missing evidence listed in this package",),
        rollback=("No change is proposed",),
        evidence_ids=symptom.evidence_ids,
    )
    return _Decision(
        classification,
        diagnosis,
        hypotheses,
        (recommendation,),
        "partial",
        assessment.missing,
    )
