"""Bounded, deterministic investigation (#9) with verification (#11), diagnosis (#12)
and proposed-only recommendations (#17).

Every claim cites evidence that a read-only tool actually retrieved. Competing or
missing evidence yields an abstention with confidence at most 0.5, never a guess.
The "model" here is the playbook registry: no LLM is called, so no model usage.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from causivern_connectors.bundles import MAX_RECORDS, BundleAdapter, RecordQuery
from causivern_connectors.tools import (
    MAX_SEARCH_RESULTS,
    ReadOnlyEvidenceTools,
    ToolOutcome,
)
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
    Severity,
    Signal,
    SourceKind,
    ToolEvent,
    Usage,
)
from pydantic import ValidationError

from .detect import (
    CORRELATION_WINDOW,
    ESTIMATED_SEVERITY,
    SeverityInputs,
    assess_severity,
    group_signals,
)
from .feedback import run_feedback_searches
from .playbooks import (
    PLAYBOOKS,
    Playbook,
    Refutation,
    dependency_names,
    is_recovery,
    location_of,
    matches,
    refutations_for,
)
from .timeline import (
    build_blast_radius,
    build_dependencies,
    build_timeline,
    clock_conflicts,
)

PAGE_SIZE = 500
UPSTREAM_WINDOW = timedelta(hours=24)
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
INDIRECT_SYMPTOM = (
    "No record was retrieved for the alerting component {component}; "
    "the symptom rests on records from other components"
)
UNREAD_RECOVERY = (
    "Not every record was read, so the recovery signal cannot close the incident"
)
FLAGGED_LISTING_LIMIT = 50
REFUTATION_SKIPPED = "Refutation search was skipped because the read was incomplete; nothing was rejected"
REFUTATION_BUDGET = (
    "The tool budget ended the refutation search; unsearched hypotheses stay open"
)
UNRESOLVED = "Competing evidence is not resolved"
NO_REFUTATION = "No refuting evidence was retrieved by the refutation search"
NOT_RULED_OUT = (
    "Refutation search did not complete, so contradicting evidence is not ruled out"
)
REJECTED_NOTE = "Rejected on retrieved contradicting evidence; the supporting records remain as conflicts"
CONTESTED_NOTE = (
    "Retrieved records both support and contradict this hypothesis; it is not confirmed"
)
CONTESTED_REASON = (
    "Retrieved records both support and contradict the leading failure class; "
    "they cannot confirm it"
)
LEADING_UNSEARCHED = (
    "The refutation search for the leading failure class did not complete; "
    "the root cause is not confirmed"
)
SEARCH_LIMIT = (
    "A refutation search reached the {limit}-record result limit before all matches "
    "could be checked"
)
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


_Ranked = tuple[tuple[Playbook, tuple[Evidence, ...]], ...]


@dataclass(frozen=True)
class _Challenge:
    """Outcome of the refutation search for one failure class.

    `refuting_ids` are canonical evidence IDs returned by read-only tool calls.
    `complete` is False when budget, permitted sources, a failed call or the search
    result limit stopped the search before any contradiction was confirmed.
    """

    refuting_ids: tuple[UUID, ...] = ()
    complete: bool = False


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
    feedback: str | None = None,
) -> InvestigationResult:
    """Run one bounded investigation.

    `sequence_start` continues the event numbering of an earlier revision of the same
    run, so an event cursor from that revision still selects only newer events.
    """
    started = clock()
    incident = adapter.project_incident(sanitize)
    allowed = frozenset(allowed_sources)
    tools = ReadOnlyEvidenceTools(
        adapter, sanitize, allowed_sources=allowed, clock=clock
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
    read_ids: set[UUID] = set()
    withheld = False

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

    def absorb(outcome: ToolOutcome) -> tuple[UUID, ...]:
        """Merge one tool outcome; return canonical IDs of the records it returned."""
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
        found = tuple(dict.fromkeys(canonical[item.id] for item in outcome.evidence))
        read_ids.update(found)
        return found

    def absorb_search(outcome: ToolOutcome) -> tuple[UUID, ...]:
        """Keep search evidence distinct so each tool event owns the records it cites."""
        for item in outcome.evidence:
            evidence[item.id] = item
        tool_events.append(outcome.event)
        return tuple(item.id for item in outcome.evidence)

    def run_search(
        pb: Playbook, ref: Refutation, supporting: Sequence[Evidence]
    ) -> tuple[tuple[UUID, ...], bool]:
        """Run one refutation search; return (confirmed IDs, search was complete)."""
        outcome = tools.search(
            ref.phrase
        )  # source=None: the tool enforces allowed_sources
        retrieved = absorb_search(outcome)
        note(
            "tool",
            f"searched for evidence contradicting the {pb.failure_class.value} hypothesis",
            retrieved,
            outcome.event.id,
        )
        if outcome.event.status != "success":
            missing.append(
                f"A refutation search for the {pb.failure_class.value} hypothesis failed"
            )
            return (), False
        flagged.update(outcome.flagged_record_ids)
        refuting: list[UUID] = []
        for item in outcome.evidence:
            stored = evidence[item.id]
            if stored.id in flagged or stored.source not in allowed:
                continue
            if ref.refutes(stored, supporting) and _concurrent(stored, supporting):
                refuting.append(stored.id)
        if refuting:
            return tuple(dict.fromkeys(refuting)), True
        if len(outcome.evidence) >= MAX_SEARCH_RESULTS:
            missing.append(SEARCH_LIMIT.format(limit=MAX_SEARCH_RESULTS))
            return (), False
        return (), True

    def search_refutations(complete_read: bool) -> dict[FailureClass, _Challenge]:
        results: dict[FailureClass, _Challenge] = {}
        ranked = _rank(
            tuple(
                item
                for item in evidence.values()
                if item.id in read_ids and item.id not in flagged
            )
        )
        if not ranked:
            return results
        if not complete_read:
            note("loop", REFUTATION_SKIPPED)
            missing.append(REFUTATION_SKIPPED)
            return results
        # Competitors first; the leading hypothesis is challenged last with leftover budget.
        order = ranked if _is_tie(ranked) else (*ranked[1:], ranked[0])
        exhausted = False
        for pb, supporting in order:
            refutations = tuple(
                ref for ref in refutations_for(pb) if ref.kinds & allowed
            )
            complete = bool(refutations)
            found: list[UUID] = []
            for ref in refutations:
                if len(tool_events) >= budget.max_tool_calls:
                    exhausted = True
                    complete = False
                    break
                hits, searched = run_search(pb, ref, supporting)
                if not searched:
                    complete = False
                found.extend(hits)
                if found:
                    break
            results[pb.failure_class] = _Challenge(
                tuple(dict.fromkeys(found)), complete
            )
        if exhausted:
            note("budget", "tool call budget reached during refutation search")
            missing.append(REFUTATION_BUDGET)
        return results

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
        absorb(outcome)
        withheld |= outcome.scanned > len(outcome.evidence)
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

    if withheld:
        missing.append("Some records were withheld by the source access policy")
        complete_read = False
    refuted = search_refutations(complete_read)
    if feedback and feedback.strip():
        fb = run_feedback_searches(
            tools,
            feedback,
            run_id=run_id,
            sequence_start=sequence_start + len(events),
            remaining_budget=max(0, budget.max_tool_calls - len(tool_events)),
            occurred_at=clock(),
        )
        for item in fb.evidence:
            evidence[item.id] = item
        # Feedback hits are read evidence too; without this they are filtered out as unread.
        read_ids.update(item.id for item in fb.evidence)
        tool_events.extend(fb.tool_events)
        events.extend(fb.run_events)
        flagged.update(fb.flagged_record_ids)
        if fb.incomplete_queries:
            missing.append(
                f"{len(fb.incomplete_queries)} feedback-guided search(es) did not complete"
            )
        if fb.budget_exhausted:
            missing.append(
                "Tool budget ended feedback-guided searches before all terms were checked"
            )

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
    context_locators = {
        context.locator
        for context in (adapter.impact, adapter.sla)
        if context is not None
    }
    context_items = tuple(
        item
        for item in all_items
        if item.locator in context_locators
        and item.id in read_ids
        and item.id not in flagged
    )
    usable = tuple(
        item
        for item in all_items
        if item.id in read_ids
        and item.id not in flagged
        and item.locator not in context_locators
    )
    # Preserve all per-search provenance while preventing repeated hits from weighting the diagnosis.
    usable = tuple(
        {(item.source, item.locator): item for item in reversed(usable)}.values()
    )[::-1]
    known_ids = frozenset(item.id for item in all_items if item.id not in flagged)
    related, first_signal = group_signals(incident)

    decision = _decide(
        run_id=run_id,
        first_signal=first_signal,
        related=related,
        usable=usable,
        missing=missing,
        complete_read=complete_read,
        refuted=refuted,
        known_ids=known_ids,
    )

    timeline = build_timeline(usable)
    conflicts = clock_conflicts(usable)
    if conflicts:
        missing.append(
            f"{len(conflicts)} records have observed times after retrieval; "
            "they are excluded from the timeline"
        )
    dependencies, cycles = build_dependencies(usable)
    for cycle in cycles:
        note("loop", cycle)
    blast = build_blast_radius(
        first_signal.component, dependencies, cycles, complete_read=complete_read
    )
    if decision.classification is not None:
        classification, severity_notes = _with_severity(
            decision.classification, context_items, blast
        )
        missing.extend(severity_notes)
        decision = replace(decision, classification=classification)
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


def _with_severity(
    classification: Classification,
    context_items: Sequence[Evidence],
    blast: BlastRadius,
) -> tuple[Classification, tuple[str, ...]]:
    """Add severity from declared impact, SLA and downstream spread.

    A severity already set by the caller is an estimate from cited evidence. It is used
    only when no business impact was declared.
    """
    notes: list[str] = []
    declarations = {}
    for item in context_items:
        try:
            raw = json.loads(item.redacted_content)
        except ValueError:
            notes.append(
                "Impact or SLA declaration could not be decoded after redaction"
            )
            continue
        if isinstance(raw, dict) and isinstance(raw.get("kind"), str):
            declarations[raw["kind"]] = raw
    impact = declarations.get("business_impact", {})
    sla = declarations.get("sla", {})
    assessment = assess_severity(
        classification.outcome,
        SeverityInputs(
            impact_level=impact.get("level")
            if isinstance(impact.get("level"), str)
            else None,
            impact_summary=impact.get("summary")
            if isinstance(impact.get("summary"), str)
            else None,
            sla_name=sla.get("name") if isinstance(sla.get("name"), str) else None,
            sla_target_minutes=sla.get("target_minutes")
            if type(sla.get("target_minutes")) is int
            else None,
            sla_elapsed_minutes=sla.get("elapsed_minutes")
            if type(sla.get("elapsed_minutes")) is int
            else None,
            downstream_components=blast.downstream,
        ),
    )
    severity, reason = assessment.severity, assessment.rationale
    missing = assessment.missing
    if (
        severity == Severity.UNKNOWN
        and classification.severity != Severity.UNKNOWN
        and classification.outcome == "incident"
    ):
        severity = classification.severity
        reason = (
            f"Severity {severity.value} is estimated from the cited records because "
            "no business impact was declared"
        )
        missing = (ESTIMATED_SEVERITY,)
    updated = Classification.model_validate(
        classification.model_dump()
        | {
            "severity": severity,
            "business_impact": assessment.business_impact,
            "sla_impact": assessment.sla_impact,
            "rationale": classification.rationale.rstrip(".") + ". " + reason,
            "evidence_ids": tuple(
                dict.fromkeys(
                    (
                        *classification.evidence_ids,
                        *_ids(context_items),
                        *(blast.evidence_ids if blast.downstream else ()),
                    )
                )
            ),
        }
    )
    return updated, (*notes, *missing)


def assess_from_evidence(
    classification: Classification, adapter: BundleAdapter, package: ApprovalPackage
) -> tuple[Classification, tuple[str, ...]]:
    """Severity for a later decision over the same retrieved evidence."""
    locators = {c.locator for c in (adapter.impact, adapter.sla) if c is not None}
    context = {i.locator: i for i in package.evidence if i.locator in locators}
    blast = package.blast_radius or BlastRadius(
        origin=classification.first_affected_component or "unknown"
    )
    return _with_severity(classification, tuple(context.values()), blast)


def _decide(
    *,
    run_id: UUID,
    first_signal: Signal,
    related: tuple[Signal, ...],
    usable: tuple[Evidence, ...],
    missing: list[str],
    complete_read: bool,
    refuted: Mapping[FailureClass, _Challenge] | None = None,
    known_ids: frozenset[UUID] | None = None,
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
    challenges = refuted or {}
    known = (
        known_ids if known_ids is not None else frozenset(item.id for item in usable)
    )
    ranked = _rank(usable)
    recovery_items = tuple(
        item
        for item in usable
        if is_recovery(item)
        and item.observed_at is not None
        and item.observed_at <= item.retrieved_at
        and any(
            item.component == signal.component
            and abs(item.observed_at - signal.observed_at) <= CORRELATION_WINDOW
            for signal in related
        )
    )
    recovered = bool(recovery_items)

    if not ranked and recovered:
        if not complete_read:
            # Unread records could contradict the recovery, so no false alarm is claimed.
            return _Decision(None, None, (), (), "partial", (UNREAD_RECOVERY,))
        classification = Classification(
            outcome="false_alarm",
            failure_class=FailureClass.UNKNOWN,
            severity=Severity.LOW,
            rationale="Recovery is recorded and no failure signature matched the retrieved records.",
            first_affected_component=first_signal.component,
            related_signal_ids=related_ids,
            evidence_ids=_ids(recovery_items),
        )
        return _Decision(classification, None, (), (), "false_alarm", ())

    symptom_items = _symptom_items(usable, first_signal)
    if not symptom_items:
        return _Decision(None, None, (), (), "partial", (UNSUPPORTED_SYMPTOM,))
    if all(item.component != first_signal.component for item in symptom_items):
        missing.append(INDIRECT_SYMPTOM.format(component=first_signal.component))
    symptom = Claim(
        id=_id(run_id, "symptom"),
        statement=first_signal.summary,
        evidence_ids=_ids(symptom_items),
    )
    # Unread records can contradict a match, so only a complete read may be approved.
    completion = "complete" if complete_read else "partial"

    tie = _is_tie(ranked)

    if ranked and not tie:
        winner, winner_items = ranked[0]
        location = location_of(winner_items)
        if location is None:  # only alerts matched; alerts are never cause evidence
            raise InvestigationError("cause match without a cause-capable component")
        challenge = challenges.get(winner.failure_class)
        contest = _verified(
            challenge.refuting_ids if challenge is not None else (),
            known,
        )
        if contest:
            # Credible refutation of the leading class: abstain and escalate; never confirm.
            return _abstain(
                related,
                symptom,
                hypotheses=_hypotheses(
                    run_id,
                    ranked,
                    winner=winner,
                    challenges=challenges,
                    known=known,
                ),
                evidence_ids=tuple(dict.fromkeys((*_ids(winner_items), *contest))),
                reason=CONTESTED_REASON,
                failure_class=FailureClass.UNKNOWN,
                first_component=first_signal.component,
                related_ids=related_ids,
            )
        if challenge is None or not challenge.complete:
            # An unsearched leading class is not confirmed: missing evidence could refute it.
            return _abstain(
                related,
                symptom,
                hypotheses=_hypotheses(
                    run_id,
                    ranked,
                    winner=None,
                    challenges=challenges,
                    known=known,
                ),
                evidence_ids=_ids(winner_items),
                reason=LEADING_UNSEARCHED,
                failure_class=FailureClass.UNKNOWN,
                first_component=first_signal.component,
                related_ids=related_ids,
            )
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
            severity=Severity.UNKNOWN,
            rationale=f"{winner.summary}; retrieved evidence supports this class.",
            first_affected_component=first_signal.component,
            related_signal_ids=related_ids,
            evidence_ids=root_ids,
        )
        diagnosis = Diagnosis(
            symptom=symptom,
            root_cause=root,
            root_cause_location=location,
            causal_chain=(_link(root, symptom),),
            confidence=round(confidence, 2),
            confidence_rationale=rationale,
        )
        hypotheses = _hypotheses(
            run_id, ranked, winner=winner, challenges=challenges, known=known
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
            classification, diagnosis, hypotheses, (recommendation,), completion, ()
        )

    if tie:
        tied_items = tuple(item for _, items in ranked for item in items)
        return _abstain(
            related,
            symptom,
            hypotheses=_hypotheses(
                run_id, ranked, winner=None, challenges=challenges, known=known
            ),
            evidence_ids=_ids(tied_items),
            reason="Two failure classes have equal evidence; the retrieved records cannot separate them",
            failure_class=FailureClass.UNKNOWN,
            first_component=first_signal.component,
            related_ids=related_ids,
        )

    names = dependency_names(usable)
    location = location_of(usable)
    if len(names) >= 2 or location is None:
        return _abstain(
            related,
            symptom,
            hypotheses=(),
            evidence_ids=_ids(usable),
            reason=(
                "Retrieved records name more than one dependency: "
                + ", ".join(sorted(names)[:20])
                + (f" (+{len(names) - 20} more)" if len(names) > 20 else "")
                if len(names) >= 2
                else "No cause-capable record was retrieved"
            ),
            failure_class=FailureClass.UNKNOWN,
            first_component=first_signal.component,
            related_ids=related_ids,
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
        severity=Severity.UNKNOWN,
        rationale="No failure signature matched; the classification is unknown.",
        first_affected_component=first_signal.component,
        related_signal_ids=related_ids,
        evidence_ids=_ids(usable),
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
        classification, diagnosis, (), (recommendation,), "partial", (MISSING_FALLBACK,)
    )


def _symptom_items(usable: Sequence[Evidence], signal: Signal) -> tuple[Evidence, ...]:
    """Records that support the symptom: same component first, else observed effects nearby."""
    same = tuple(item for item in usable if item.component == signal.component)
    if same:
        return same
    effects = tuple(
        (item, signal.observed_at - item.observed_at)
        for item in usable
        if item.source in _OBSERVED_EFFECT and item.observed_at is not None
    )
    near = tuple(item for item, lag in effects if abs(lag) <= CORRELATION_WINDOW)
    # An alert often fires hours after its upstream cause and on a component without
    # records of its own, so earlier effects can still support it.
    return near or tuple(
        item for item, lag in effects if timedelta(0) <= lag <= UPSTREAM_WINDOW
    )


def _link(root: Claim, symptom: Claim) -> CausalLink:
    return CausalLink(
        cause_claim_id=root.id,
        effect_claim_id=symptom.id,
        evidence_ids=tuple(dict.fromkeys((*root.evidence_ids, *symptom.evidence_ids))),
    )


def _rank(usable: Sequence[Evidence]) -> _Ranked:
    # Weak signatures, such as a bare task failure, usually describe the symptom of
    # another class. They count only when no specific signature matched.
    for weak in (False, True):
        hits = ((pb, matches(pb, usable, weak=weak)) for pb in PLAYBOOKS)
        ranked = sorted(
            ((pb, items) for pb, items in hits if items),
            key=lambda pair: -len(pair[1]),
        )
        if ranked:
            return tuple(ranked)
    return ()


def _is_tie(ranked: _Ranked) -> bool:
    return len(ranked) > 1 and len(ranked[0][1]) == len(ranked[1][1])


def _concurrent(item: Evidence, supporting: Sequence[Evidence]) -> bool:
    """A contradiction must share one record's component and time window.

    It must be observed no later than that supporting record (a later success is
    recovery, not a refutation), and neither record may have a conflicting clock.
    """
    seen = item.observed_at
    if seen is None or seen > item.retrieved_at:
        return False
    return any(
        s.component == item.component
        and s.observed_at is not None
        and s.observed_at <= s.retrieved_at
        and s.observed_at - CORRELATION_WINDOW <= seen <= s.observed_at
        for s in supporting
    )


def _verified(ids: Iterable[UUID], known: frozenset[UUID]) -> tuple[UUID, ...]:
    """Keep only IDs of retrieved, usable evidence; unknown or forged IDs are dropped."""
    return tuple(dict.fromkeys(item_id for item_id in ids if item_id in known))


def _hypotheses(
    run_id: UUID,
    ranked: _Ranked,
    *,
    winner: Playbook | None,
    challenges: Mapping[FailureClass, _Challenge],
    known: frozenset[UUID],
) -> tuple[Hypothesis, ...]:
    return tuple(
        _hypothesis(
            run_id,
            pb,
            items,
            supported=pb is winner,
            challenge=challenges.get(pb.failure_class),
            known=known,
        )
        for pb, items in ranked
    )


def _hypothesis(
    run_id: UUID,
    pb: Playbook,
    items: Sequence[Evidence],
    *,
    supported: bool,
    challenge: _Challenge | None = None,
    known: frozenset[UUID] = frozenset(),
) -> Hypothesis:
    refuting = _verified(challenge.refuting_ids, known) if challenge is not None else ()
    unresolved = challenge is None or not challenge.complete
    status: Literal["open", "supported", "rejected"]
    notes: tuple[str, ...]
    if refuting and supported:
        status, notes = "open", (CONTESTED_NOTE,)
    elif refuting:
        status, notes = "rejected", (REJECTED_NOTE,)
    elif unresolved:
        status, notes = "open", (UNRESOLVED, NOT_RULED_OUT)
    elif supported:
        status, notes = "supported", ()
    else:
        status, notes = "open", (UNRESOLVED, NO_REFUTATION)
    return Hypothesis(
        id=_id(run_id, f"hypothesis:{pb.failure_class.value}"),
        statement=pb.summary,
        status=status,
        supporting_evidence_ids=_ids(items),
        refuting_evidence_ids=refuting,
        missing_evidence=notes,
    )


def _abstain(
    related: tuple[Signal, ...],
    symptom: Claim,
    *,
    hypotheses: tuple[Hypothesis, ...],
    evidence_ids: tuple[UUID, ...],
    reason: str,
    failure_class: FailureClass,
    first_component: str,
    related_ids: tuple[UUID, ...],
) -> _Decision:
    classification = Classification(
        outcome="incident",
        failure_class=failure_class,
        severity=Severity.UNKNOWN,
        rationale="The root cause is not determined; see missing evidence.",
        first_affected_component=first_component,
        related_signal_ids=related_ids,
        evidence_ids=evidence_ids,
    )
    diagnosis = Diagnosis(
        symptom=symptom,
        confidence=UNDETERMINED_CONFIDENCE,
        confidence_rationale=reason,
        missing_evidence=(reason,),
    )
    recommendation = Recommendation(
        action="escalate",
        description=(
            "Ask the on-call owner to confirm the cause; "
            "the retrieved evidence does not confirm a single cause"
        ),
        impacted_components=(),
        risks=("Acting on one candidate may hide the real cause",),
        validation=("Collect the missing evidence listed in this package",),
        rollback=("No change is proposed",),
        evidence_ids=symptom.evidence_ids,
    )
    return _Decision(
        classification, diagnosis, hypotheses, (recommendation,), "partial", ()
    )
