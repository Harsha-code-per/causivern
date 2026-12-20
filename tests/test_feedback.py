"""Offline tests for bounded feedback-guided read-only searches (#19)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from causivern_agent.feedback import extract_feedback_queries, run_feedback_searches
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter
from causivern_connectors.tools import ReadOnlyEvidenceTools
from causivern_contracts.models import SourceKind

_BUNDLE = (
    Path(__file__).resolve().parents[1]
    / "evaluations"
    / "dataset"
    / "scenarios"
    / "pipeline-oom.json"
)


def test_extract_feedback_queries_redacts_secrets_and_filters_stopwords() -> None:
    feedback = "Please check 'OOMKilled' and orders-extract; ignore password=synthetic-secret-999"
    queries = extract_feedback_queries(feedback, max_queries=3)
    assert queries[0] == "OOMKilled"
    assert "orders-extract" in queries
    assert not {"please", "check"} & {q.lower() for q in queries}
    assert extract_feedback_queries("password=synthetic-secret-999") == ()
    assert extract_feedback_queries("I've checked 'OOMKilled'", max_queries=1) == (
        "OOMKilled",
    )
    assert all("synthetic-secret-999" not in q for q in queries)
    assert all("redacted" not in q.lower() for q in queries)
    assert extract_feedback_queries("", max_queries=3) == ()


def test_run_feedback_searches_retrieves_evidence_and_respects_budget() -> None:
    adapter = BundleAdapter.from_json(_BUNDLE.read_bytes())
    tools = ReadOnlyEvidenceTools(
        adapter,
        redact,
        allowed_sources=frozenset({SourceKind.LOG}),
    )
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    outcome = run_feedback_searches(
        tools,
        "Please check 'extract_orders' and orders-extract and memory",
        run_id=uuid4(),
        sequence_start=10,
        remaining_budget=1,
        occurred_at=now,
        max_queries=3,
    )
    assert outcome.queries == ("extract_orders",)
    assert outcome.budget_exhausted is True
    assert len(outcome.tool_events) == 1
    assert tools._calls == 1
    assert len(outcome.evidence) >= 1
    assert outcome.run_events[0].sequence == 11
    assert all(item.source == SourceKind.LOG for item in outcome.evidence)


def test_zero_budget_runs_no_tool_calls() -> None:
    adapter = BundleAdapter.from_json(_BUNDLE.read_bytes())
    tools = ReadOnlyEvidenceTools(
        adapter, redact, allowed_sources=frozenset(SourceKind)
    )
    outcome = run_feedback_searches(
        tools,
        "Check 'OOMKilled'",
        run_id=uuid4(),
        sequence_start=0,
        remaining_budget=0,
        occurred_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
    )
    assert outcome.queries == ()
    assert outcome.tool_events == ()
    assert tools._calls == 0
    assert outcome.budget_exhausted is True


def test_budget_equal_to_term_count_is_not_reported_exhausted() -> None:
    adapter = BundleAdapter.from_json(_BUNDLE.read_bytes())
    tools = ReadOnlyEvidenceTools(
        adapter, redact, allowed_sources=frozenset(SourceKind)
    )
    outcome = run_feedback_searches(
        tools,
        "Check 'extract_orders' and orders-extract",
        run_id=uuid4(),
        sequence_start=0,
        remaining_budget=2,
        occurred_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
        max_queries=2,
    )
    assert len(outcome.queries) == 2
    assert outcome.budget_exhausted is False


def test_no_usable_terms_with_empty_budget_is_not_exhausted() -> None:
    adapter = BundleAdapter.from_json(_BUNDLE.read_bytes())
    tools = ReadOnlyEvidenceTools(
        adapter, redact, allowed_sources=frozenset(SourceKind)
    )
    outcome = run_feedback_searches(
        tools,
        "please check it",
        run_id=uuid4(),
        sequence_start=0,
        remaining_budget=0,
        occurred_at=datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
    )
    assert outcome.budget_exhausted is False
    assert tools._calls == 0
