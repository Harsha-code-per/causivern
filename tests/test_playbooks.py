"""Reusable supporting-evidence queries across every failure-class playbook (#10)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from uuid import uuid4

from causivern_agent.playbooks import (
    PLAYBOOKS,
    Playbook,
    Signature,
    SupportQuery,
    matches,
    refutations_for,
)
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter, RecordQuery
from causivern_connectors.tools import MAX_NEEDLE_CHARS, ReadOnlyEvidenceTools
from causivern_contracts.models import FailureClass, SourceKind

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = ROOT / "evaluations" / "dataset" / "scenarios"

_SCENARIOS: dict[FailureClass, str] = {
    FailureClass.PIPELINE: "pipeline-oom",
    FailureClass.SCHEMA: "schema-removed-field",
    FailureClass.SQL: "sql-filter-change",
    FailureClass.GCP: "gcp-pubsub-unavailable",
    FailureClass.IDENTITY: "identity-expired-credential",
    FailureClass.INFRASTRUCTURE: "infra-ingress-timeout",
    FailureClass.API: "api-upstream-rate-limit",
    FailureClass.DATA_QUALITY: "data-quality-null-emails",
    FailureClass.APPLICATION: "app-release-typeerror",
}


def _playbooks() -> dict[FailureClass, Playbook]:
    return {playbook.failure_class: playbook for playbook in PLAYBOOKS}


def test_every_playbook_declares_reusable_generic_queries() -> None:
    playbooks = _playbooks()
    assert set(playbooks) == set(_SCENARIOS)
    for failure_class, playbook in playbooks.items():
        assert playbook.evidence_queries, failure_class
        refutation_phrases = {ref.phrase for ref in refutations_for(playbook)}
        for query in playbook.evidence_queries:
            assert query.source != SourceKind.ALERT
            assert query.phrase
            assert len(query.phrase) <= MAX_NEEDLE_CHARS
            assert query.phrase.lower() not in refutation_phrases


def test_every_class_has_a_query_that_retrieves_matching_synthetic_evidence() -> None:
    for playbook in PLAYBOOKS:
        scenario = _SCENARIOS[playbook.failure_class]
        path = SCENARIO_DIR / f"{scenario}.json"
        adapter = BundleAdapter.from_json(path.read_bytes())
        incident = adapter.project_incident(redact)
        components = {signal.component for signal in incident.signals} | {
            meta.component for meta in adapter.list_records(RecordQuery(limit=500))
        }
        tools = ReadOnlyEvidenceTools(
            adapter,
            redact,
            allowed_sources=frozenset(SourceKind),
        )
        retrieved = []
        for query in playbook.evidence_queries:
            lowered = query.phrase.lower()
            assert all(component.lower() not in lowered for component in components)
            outcome = tools.search(query.phrase, source=query.source)
            assert outcome.event.status == "success"
            retrieved.extend(
                item
                for item in outcome.evidence
                if item.source == query.source
                and item.id not in outcome.flagged_record_ids
            )
        assert matches(playbook, tuple(retrieved)), (
            playbook.failure_class,
            scenario,
        )


def test_playbook_remains_backward_compatible_without_evidence_queries() -> None:
    playbook = Playbook(
        failure_class=FailureClass.UNKNOWN,
        summary="Custom",
        signatures=(Signature(frozenset({SourceKind.LOG}), re.compile("x")),),
        action="escalate",
        change="none",
        risks=(),
        validation=(),
        rollback=(),
    )
    assert playbook.evidence_queries == ()


def test_query_source_kind_is_applied_before_search_limit() -> None:
    records = [
        {
            "source_id": f"l{i}",
            "source": "log",
            "component": "noisy",
            "observed_at": "2026-12-18T06:00:00Z",
            "content": f"publish_errors in log {i}",
        }
        for i in range(60)
    ]
    records.append(
        {
            "source_id": "m1",
            "source": "metric",
            "component": "gcp-pubsub",
            "observed_at": "2026-12-18T06:00:00Z",
            "content": {"publish_errors_per_min": 310},
        }
    )
    payload = {
        "schema_version": "1.0",
        "bundle_id": "scope-" + uuid4().hex,
        "created_at": "2026-12-18T06:01:00Z",
        "signals": [
            {
                "source_id": "a1",
                "source": "alert",
                "component": "ingest",
                "observed_at": "2026-12-18T06:00:00Z",
                "summary": "lag",
            }
        ],
        "records": records,
    }
    adapter = BundleAdapter.from_json(json.dumps(payload).encode())
    tools = ReadOnlyEvidenceTools(
        adapter, redact, allowed_sources=frozenset(SourceKind)
    )
    query = SupportQuery(SourceKind.METRIC, "publish_errors")
    outcome = tools.search(query.phrase, source=query.source)
    assert outcome.event.status == "success"
    assert len(outcome.evidence) == 1
    assert outcome.evidence[0].source == SourceKind.METRIC
