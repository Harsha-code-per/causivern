"""Human-readable approval package (#18). Rendered from the same validated package as JSON.

The output is one summary screen followed by detail sections. Every value comes from
retrieved or submitted data, so text is escaped before it is written into Markdown.
Nothing here adds a claim: the renderer only reads the package.
"""

from causivern_contracts.models import ApprovalPackage

# Characters that start Markdown structure or inline markup. Hyphens and dots stay
# readable; they cannot open a list or link on their own inside a sentence.
_MARKDOWN_SPECIAL = set("\\`*_[]<>|#~")


def _text(value: object) -> str:
    """One line of free text, escaped so retrieved or submitted content cannot add markup."""
    flat = " ".join(str(value).split())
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


def render_markdown(package: ApprovalPackage) -> str:
    run = package.run
    classification = package.classification
    diagnosis = package.diagnosis
    lines: list[str] = [
        f"# Approval package for run {_ident(run.id)}",
        "",
        "## Summary",
        "",
        f"- Incident: {_ident(package.incident.id)}",
        f"- Revision: {run.revision}",
        f"- Run state: {_ident(run.state)}",
        f"- Completion: {_ident(package.completion)}",
    ]
    if classification is not None:
        lines += [
            f"- Outcome: {_ident(classification.outcome)}",
            f"- Failure class: {_ident(classification.failure_class)}",
            f"- Severity: {_ident(classification.severity)}",
            f"- First affected component: {_text(classification.first_affected_component)}",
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
            f"- Symptom: {_text(diagnosis.symptom.statement)}",
            f"- Root cause: {_text(diagnosis.root_cause.statement) if diagnosis.root_cause else 'not determined'}",
            f"- Confidence rationale: {_text(diagnosis.confidence_rationale)}",
        ]
        if diagnosis.causal_chain:
            lines.append(f"- Causal links: {len(diagnosis.causal_chain)}")
    lines += ["", "## Recommendations", ""]
    if not package.recommendations:
        lines.append("No change is proposed. Nothing in this package is applied.")
    for rec in package.recommendations:
        lines += [
            f"### {_ident(rec.action)} at {_text(rec.location or 'unspecified location')}",
            "",
            _text(rec.description),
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
    lines += [
        "## Missing evidence",
        "",
        *_list(package.missing_evidence, "None recorded."),
    ]
    lines += ["", "## Evidence index", ""]
    if not package.evidence:
        lines.append("No evidence was retrieved.")
    for item in package.evidence:
        lines.append(
            f"- {_ident(item.id)} · {_ident(item.source.value)} · "
            f"{_text(item.component)} · digest {_ident(item.sha256[:12])}"
        )
    usage = package.usage[0] if package.usage else None
    lines += ["", "## Usage", ""]
    if usage is None:
        lines.append("No usage was recorded.")
    else:
        lines += [
            f"- Provider: {_ident(usage.provider)} · model {_ident(usage.model)}",
            f"- Prompt version: {_ident(usage.prompt_version)}",
            f"- Model calls: {usage.model_calls} · tool calls: {usage.tool_calls}",
            f"- Elapsed: {usage.elapsed_ms} ms",
        ]
    lines.append("")
    return "\n".join(lines)
