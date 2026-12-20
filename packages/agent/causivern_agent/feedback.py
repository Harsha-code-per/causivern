"""Bounded, read-only targeted evidence search from human review feedback (#19).

Reviewer feedback is treated as untrusted text: secrets are redacted first, only
short literal search terms are extracted (never instructions or regexes), and
every query runs through ReadOnlyEvidenceTools within the caller's tool budget.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from causivern_connectors.tools import ReadOnlyEvidenceTools, ToolOutcome
from causivern_contracts.models import Evidence, RunEvent, ToolEvent

from .redaction import redact

_QUOTED_RE = re.compile(r'(?<!\w)"([^"\n]{3,64})"|(?<!\w)\'([^\'\n]{3,64})\'')
_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_.:/-]{3,47}\b")
_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "again",
        "also",
        "because",
        "before",
        "check",
        "could",
        "does",
        "evidence",
        "false",
        "from",
        "have",
        "incident",
        "into",
        "investigate",
        "investigation",
        "look",
        "missing",
        "more",
        "need",
        "needed",
        "please",
        "possible",
        "review",
        "reviewer",
        "should",
        "some",
        "still",
        "that",
        "their",
        "there",
        "these",
        "this",
        "verify",
        "what",
        "when",
        "where",
        "which",
        "with",
        "would",
    }
)
_MAX_FEEDBACK_CHARS = 4000
_RESULTS_PER_QUERY = 10


@dataclass(frozen=True)
class FeedbackSearchOutcome:
    queries: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    tool_events: tuple[ToolEvent, ...]
    run_events: tuple[RunEvent, ...]
    budget_exhausted: bool
    flagged_record_ids: tuple[UUID, ...] = ()
    incomplete_queries: tuple[str, ...] = ()


def extract_feedback_queries(
    feedback: str,
    *,
    max_queries: int = 3,
) -> tuple[str, ...]:
    """Extract up to `max_queries` safe literal search needles from reviewer feedback."""
    if not feedback or max_queries <= 0:
        return ()
    cleaned = redact(feedback)[:_MAX_FEEDBACK_CHARS]
    candidates: list[str] = []
    seen_lower: set[str] = set()

    def add(raw: str) -> None:
        term = " ".join(raw.strip().split())
        if len(term) < 3 or len(term) > 64:
            return
        low = term.lower()
        if low in _STOPWORDS or low in seen_lower or "redacted" in low:
            return
        seen_lower.add(low)
        candidates.append(term)

    for match in _QUOTED_RE.finditer(cleaned):
        add(match.group(1) or match.group(2))
        if len(candidates) >= max_queries:
            return tuple(candidates)

    for match in _TOKEN_RE.finditer(cleaned):
        token = match.group(0).strip(".,;:()[]{}")
        if token.lower() not in _STOPWORDS:
            add(token)
        if len(candidates) >= max_queries:
            break
    return tuple(candidates)


def run_feedback_searches(
    tools: ReadOnlyEvidenceTools,
    feedback: str,
    *,
    run_id: UUID,
    sequence_start: int,
    remaining_budget: int,
    occurred_at: datetime,
    max_queries: int = 3,
) -> FeedbackSearchOutcome:
    """Run bounded read-only searches guided by sanitized reviewer feedback."""
    all_queries = extract_feedback_queries(feedback, max_queries=max_queries)
    if remaining_budget <= 0:
        return FeedbackSearchOutcome((), (), (), (), budget_exhausted=bool(all_queries))
    limit = min(max_queries, remaining_budget)
    queries = extract_feedback_queries(feedback, max_queries=limit)
    evidence: dict[tuple[str, str], Evidence] = {}
    flagged: set[UUID] = set()
    incomplete: list[str] = []
    tool_events: list[ToolEvent] = []
    run_events: list[RunEvent] = []
    executed: list[str] = []

    for offset, needle in enumerate(queries, start=1):
        outcome: ToolOutcome = tools.search(needle, limit=_RESULTS_PER_QUERY)
        executed.append(needle)
        ids = []
        if (
            len(outcome.evidence) >= _RESULTS_PER_QUERY
            or outcome.event.status != "success"
        ):
            incomplete.append(needle)
        for item in outcome.evidence:
            canonical = evidence.setdefault((item.source, str(item.locator)), item)
            # Cite the canonical record so repeated hits keep their provenance.
            ids.append(canonical.id)
            if item.id in outcome.flagged_record_ids:
                flagged.add(canonical.id)
        tool_events.append(
            outcome.event.model_copy(update={"evidence_ids": tuple(ids)})
        )
        run_events.append(
            RunEvent(
                run_id=run_id,
                sequence=sequence_start + offset,
                occurred_at=max(occurred_at, outcome.event.finished_at),
                kind="tool",
                summary=f"Feedback-guided read-only search returned {len(outcome.evidence)} record(s)",
                evidence_ids=tuple(dict.fromkeys(ids)),
                tool_event_id=outcome.event.id,
            )
        )

    # Exhausted only when terms were dropped because of the budget, not when the budget
    # merely equals the number of terms.
    exhausted = len(all_queries) > len(queries)
    return FeedbackSearchOutcome(
        queries=tuple(executed),
        evidence=tuple(evidence.values()),
        tool_events=tuple(tool_events),
        run_events=tuple(run_events),
        budget_exhausted=exhausted,
        flagged_record_ids=tuple(
            item.id for item in evidence.values() if item.id in flagged
        ),
        incomplete_queries=tuple(incomplete),
    )
