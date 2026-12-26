"""Human-readable approval package (#18). Rendered from the same validated package as JSON.

The output is one summary screen followed by detail sections. Every value comes from
retrieved or submitted data, so text is escaped before it is written into Markdown.
Nothing here adds a claim: the renderer only reads the package.
"""

import re
from collections.abc import Sequence
from string import punctuation
from uuid import UUID

from causivern_contracts.models import ApprovalPackage

# Characters that start Markdown structure or inline markup. Hyphens and dots stay
# readable; they cannot open a list or link on their own inside a sentence.
_MARKDOWN_SPECIAL = set(punctuation)


def _text(value: object) -> str:
    """One line of free text, escaped so retrieved or submitted content cannot add markup."""
    flat = (
        " ".join(str(value).split())
        .replace("://", ":\u200b//")
        .replace("www.", "www.\u200b")
    )
    return "".join(f"\\{char}" if char in _MARKDOWN_SPECIAL else char for char in flat)


def _ident(value: object) -> str:
    """An identifier or enumeration from the validated contract. Printed as written."""
    return " ".join(str(value).split())


def _list(
    items: tuple[object, ...] | list[object], empty: str = "None recorded."
) -> list[str]:
    if not items:
        return [empty]
    return [f"- {_text(item)}" for item in items]


def _citations(ids: Sequence[UUID]) -> str:
    return (
        ", ".join(f"[{value}](#evidence-{value})" for value in ids) or "None recorded"
    )


def _code_block(code: str) -> list[str]:
    """Untrusted text as a code block. The fence is longer than any run of backticks in it."""
    longest = max((len(run) for run in re.findall("`+", code)), default=0)
    fence = "`" * max(3, longest + 1)
    kind = "diff" if code.startswith(("--- ", "diff ", "@@ ")) else ""
    return [fence + kind, *code.splitlines(), fence]


_STATUS = {
    "pending": "Pending human approval",
    "approved": "Approved",
    "rejected": "Rejected",
    "superseded": "Sent back for more investigation. A newer revision replaces this one",
}
_DECIDED = {
    "approve": "approved",
    "reject": "rejected",
    "request_investigation": "asked for more investigation",
}
_PATCH_CHECK = {
    "supported": "Matches the retrieved records",
    "unsupported": "Does not match the retrieved records",
    "not_checked": "Not checked",
}


def _decision(package: ApprovalPackage) -> list[str]:
    lines = ["## Decision", "", f"**{_STATUS[package.approval_status]}.**"]
    lines += ["Approval records a decision. It never applies the change.", ""]
    for review in package.reviews:
        request = review.request
        note = f": {_text(request.feedback)}" if request.feedback else ""
        guard = (
            ""
            if request.guard_accepted is None
            else ", guard accepted"
            if request.guard_accepted
            else ", guard not accepted"
        )
        lines.append(
            f"- Revision {request.revision}, {review.decided_at.isoformat()}: "
            f"{_text(review.actor_id)} {_DECIDED[request.decision]}{guard}{note}"
        )
    return [*lines, ""] if package.reviews else lines


_GUARD_VERSION = {
    "before_change": "Version before the change",
    "bad_version": "Version that failed",
    "proposed_fix": "Proposed fix",
}
_GUARD_RESULT = {
    "passes": "lets it through",
    "blocked": "stops it",
    "not_shown": "not shown in the records",
}


def _guard(package: ApprovalPackage) -> list[str]:
    guard = package.guard
    if guard is None:
        return [""]
    lines = ["", "## Guard against a repeat", ""]
    rule = guard.rule
    listed = ", ".join
    facts = (
        ("Watches", rule.place),
        ("Setting or field", rule.field),
        ("Must be at least", rule.minimum),
        ("Must be at most", rule.maximum),
        ("Must be one of", listed(rule.allowed)),
        ("Must keep", listed(rule.fragments) if rule.kind == "keep" else None),
        ("Must not contain", listed(rule.fragments) if rule.kind == "forbid" else None),
        ("Must read values like", listed((*rule.good_values, *rule.bad_values))),
        ("Must keep access for", listed(rule.accounts)),
        ("With any of these roles", listed(rule.roles)),
        ("Expiry date", "Not passed" if rule.kind == "not_expired" else None),
    )
    proven = "Proven" if guard.status == "proven" else "Partly proven"
    lines += [
        f"**{_text(guard.title)}.** Proposed only. Nothing was installed.",
        "",
        *(f"- {name}: {_text(value)}" for name, value in facts if value),
        "",
        f"{proven} on this incident's own records ({_citations(guard.evidence_ids)}):",
        *(
            f"- {_GUARD_VERSION[check.version]}: {_GUARD_RESULT[check.result]}"
            for check in guard.checks
        ),
        *(f"- {_text(note)}" for note in guard.missing),
        "",
    ]
    if guard.minutes_before_alert:
        lines += [
            (
                "It would have stopped this incident "
                f"{guard.minutes_before_alert} minutes before the first alert."
            ),
            "",
        ]
    return lines


def render_markdown(package: ApprovalPackage) -> str:
    run = package.run
    classification = package.classification
    diagnosis = package.diagnosis
    lines: list[str] = [
        f"# Approval package for run {_ident(run.id)}",
        "",
        *_decision(package),
        "## Summary",
        "",
        f"- Incident: {_ident(package.incident.id)}",
        f"- Revision: {run.revision}",
        f"- Completion: {_ident(package.completion)}",
    ]
    if classification is not None:
        lines += [
            f"- Outcome: {_ident(classification.outcome)}",
            f"- Failure class: {_ident(classification.failure_class)}",
            f"- Severity: {_ident(classification.severity)}",
            f"- First affected component: {_text(classification.first_affected_component)}",
            f"- Classification evidence: {_citations(classification.evidence_ids)}",
            f"- Rationale: {_text(classification.rationale)}",
            f"- Business impact: {_text(classification.business_impact or 'unknown')}",
        ]
    if diagnosis is not None and diagnosis.root_cause is not None:
        lines.append(
            f"- Root cause location: {_text(diagnosis.root_cause_location or 'unknown')}"
        )
    if diagnosis is not None:
        lines.append(f"- Confidence: {diagnosis.confidence:.2f}")
    lines += ["", "## Diagnosis", ""]
    if diagnosis is None:
        lines.append("No diagnosis was made. See missing evidence below.")
    else:
        lines += [
            f"- Symptom: {_text(diagnosis.symptom.statement)} ({_citations(diagnosis.symptom.evidence_ids)})",
            f"- Root cause: {_text(diagnosis.root_cause.statement) if diagnosis.root_cause else 'not determined'}",
            f"- Confidence rationale: {_text(diagnosis.confidence_rationale)}",
        ]
        if diagnosis.root_cause:
            lines.append(
                f"- Root cause evidence: {_citations(diagnosis.root_cause.evidence_ids)}"
            )
        for claim in diagnosis.causal_claims:
            lines.append(
                f"- Causal claim: {_text(claim.statement)} ({_citations(claim.evidence_ids)})"
            )
        for link in diagnosis.causal_chain:
            lines.append(
                f"- Causal link {link.cause_claim_id} → {link.effect_claim_id}: {_citations(link.evidence_ids)}"
            )
    if package.blast_radius:
        radius = package.blast_radius
        lines += [
            "",
            "## Dependency radius",
            f"- Origin: {_text(radius.origin)}",
            f"- Upstream: {_text(', '.join(radius.upstream) or 'None recorded')}",
            f"- Downstream: {_text(', '.join(radius.downstream) or 'None recorded')}",
            f"- Evidence: {_citations(radius.evidence_ids)}",
            *_list(radius.limits),
        ]
    lines += ["", "## Hypotheses"]
    for hypothesis in package.hypotheses:
        lines += [
            f"- {_text(hypothesis.statement)} ({_text(hypothesis.status)})",
            f"  - Supporting: {_citations(hypothesis.supporting_evidence_ids)}",
            f"  - Refuting: {_citations(hypothesis.refuting_evidence_ids)}",
        ]
    lines += ["", "## Recommendations", ""]
    if not package.recommendations:
        lines.append("No change is proposed. Nothing in this package is applied.")
    for rec in package.recommendations:
        lines += [
            f"### {_ident(rec.action)} at {_text(rec.location or 'unspecified location')}",
            "",
            _text(rec.description),
            "",
        ]
        if rec.justification:
            lines += [f"**Why this change:** {_text(rec.justification)}", ""]
        if rec.proposed_patch:
            lines += [
                "Proposed patch (not applied):",
                "",
                *_code_block(rec.proposed_patch),
            ]
        else:
            lines.append("Proposed patch: none")
        lines.append("")
        if rec.patch_check:
            lines += [
                f"Patch check: {_PATCH_CHECK[rec.patch_check.status]}",
                *(f"- {_text(note)}" for note in rec.patch_check.notes),
                "",
            ]
        lines += [
            f"- Evidence: {_citations(rec.evidence_ids)}",
            f"- Impacted components: {_text(', '.join(rec.impacted_components) or 'None recorded')}",
            "",
            "Risks:",
            *_list(rec.risks),
            "",
            "Validation:",
            *_list(rec.validation),
            "",
            "Rollback:",
            *_list(rec.rollback),
            "",
        ]
    lines += [*_guard(package), "## Timeline"]
    for event in package.timeline:
        lines.append(
            f"- {event.occurred_at.isoformat()} · {_text(event.component)} · {_text(event.description)} ({_citations(event.evidence_ids)})"
        )
    lines += ["", "## Dependencies"]
    for edge in package.dependencies:
        lines.append(
            f"- {_text(edge.downstream)} {_text(edge.relation)} {_text(edge.upstream)} ({_citations(edge.evidence_ids)})"
        )
    lines += ["", "## Tool events"]
    for tool_event in package.tool_events:
        lines.append(
            f"- {tool_event.id} · {_text(tool_event.tool)} · {_text(tool_event.status)} · {_citations(tool_event.evidence_ids)}"
        )
    lines += [
        "## Missing evidence",
        "",
        *_list(package.missing_evidence, "None recorded."),
    ]
    lines += ["", "## Evidence index", ""]
    if not package.evidence:
        lines.append("No evidence was retrieved.")
    for item in package.evidence:
        lines += [
            f"### Evidence {item.id}",
            f"- {_ident(item.source.value)} · {_text(item.component)} · digest {_ident(item.sha256)}",
            f"- Content: {_text(item.redacted_content)}",
        ]
    lines += [
        "",
        "## Usage",
        "",
        f"- Total model calls: {run.model_calls}",
        f"- Total tool calls: {run.tool_calls}",
    ]
    for usage in package.usage:
        lines += [
            f"- Provider: {_text(usage.provider)} · model {_text(usage.model)}",
            f"  - Prompt version: {_text(usage.prompt_version)}",
            f"  - Model calls: {usage.model_calls} · tool calls: {usage.tool_calls}",
            f"  - Elapsed: {usage.elapsed_ms} ms",
        ]
    lines.append("")
    return "\n".join(lines)
