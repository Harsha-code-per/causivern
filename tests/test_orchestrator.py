"""Offline tests for the resumable step-graph orchestrator and ModelPool routing (#46)."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from causivern_agent.model_config import Provider
from causivern_agent.model_pool import ModelPool, PoolAccount, PoolConfig, PoolModel
from causivern_agent.orchestrator import (
    FileCheckpointStore,
    MemoryCheckpointStore,
    OrchestrationBudget,
    OrchestrationError,
    run_resumable_investigation,
)
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter

_BUNDLE_PATH = (
    Path(__file__).resolve().parents[1]
    / "evaluations"
    / "dataset"
    / "scenarios"
    / "pipeline-oom.json"
)


def _adapter() -> BundleAdapter:
    return BundleAdapter.from_json(_BUNDLE_PATH.read_bytes())


class _FakeClock:
    def __init__(self, start: datetime, step_seconds: float = 1.0) -> None:
        self._now = start
        self._step = timedelta(seconds=step_seconds)

    def __call__(self) -> datetime:
        current = self._now
        self._now = self._now + self._step
        return current


def _pool(
    handler: httpx.MockTransport,
    *,
    provider: Provider = Provider.GROQ,
    model_id: str = "openai/gpt-oss-20b",
    free_confirmed: bool = True,
) -> ModelPool:
    return ModelPool(
        PoolConfig(
            accounts=(
                PoolAccount(
                    provider=provider,
                    free_access_confirmed=free_confirmed,
                    calls_per_minute=10,
                    daily_calls=20,
                    daily_tokens=100_000,
                    models=(
                        PoolModel(
                            model=model_id,
                            tier="fast",
                            context_tokens=8192,
                            max_output_tokens=256,
                        ),
                    ),
                ),
            ),
            max_attempts=2,
        ),
        transport_factory=lambda _profile: handler,
        credential_resolver=lambda _profile: "synthetic-orchestrator-key-0001",
    )


def test_offline_default_completes_without_credentials() -> None:
    run_id = uuid4()
    clock = _FakeClock(datetime(2026, 12, 19, 12, 0, tzinfo=UTC))
    result, ckpt = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=run_id,
            clock=clock,
        )
    )
    assert ckpt.completed_steps == (
        "observe",
        "investigate",
        "model_synthesis",
        "finalize",
    )
    assert result.package.completion == "complete"
    assert result.package.run.tool_calls > 0
    assert result.package.run.model_calls == 0
    assert result.package.run.tool_calls == len(result.trace.tool_events)
    seqs = [event.sequence for event in result.trace.events]
    assert seqs == sorted(set(seqs))


def test_resume_skips_committed_investigate_and_never_repeats_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import causivern_agent.orchestrator as orch

    calls = 0
    real_investigate = orch.investigate

    def counting_investigate(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_investigate(*args, **kwargs)

    monkeypatch.setattr(orch, "investigate", counting_investigate)

    store = MemoryCheckpointStore()
    run_id = uuid4()
    clock = _FakeClock(datetime(2026, 12, 19, 12, 0, tzinfo=UTC))

    # First execution stops right after committing `investigate`.
    _, partial_ckpt = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=run_id,
            checkpoints=store,
            clock=clock,
            stop_after_step="investigate",
        )
    )
    assert partial_ckpt.completed_steps == ("observe", "investigate")
    assert calls == 1

    # Second execution resumes from checkpoint and must NOT re-run investigate().
    final_result, final_ckpt = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=run_id,
            checkpoints=store,
            clock=clock,
        )
    )
    assert calls == 1
    assert final_ckpt.completed_steps == (
        "observe",
        "investigate",
        "model_synthesis",
        "finalize",
    )
    assert any(
        event.kind == "loop" and "Resumed" in event.summary
        for event in final_result.trace.events
    )
    seqs = [event.sequence for event in final_result.trace.events]
    assert seqs == sorted(set(seqs))


def test_deadline_stops_run_with_budget_event_and_partial_package() -> None:
    run_id = uuid4()
    # Jump 60s per clock tick with a 10s deadline so step `investigate` expires cleanly.
    clock = _FakeClock(datetime(2026, 12, 19, 12, 0, tzinfo=UTC), step_seconds=60.0)
    result, ckpt = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=run_id,
            budget=OrchestrationBudget(max_seconds=10.0),
            clock=clock,
        )
    )
    assert ckpt.stopped_reason == "deadline_exceeded"
    assert result.package.completion == "partial"
    assert result.package.missing_evidence
    assert any(event.kind == "budget" for event in result.trace.events)


def test_model_pool_synthesis_drops_forged_evidence_ids_and_tracks_usage() -> None:
    forged_id = uuid4()
    seen_evidence_id: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        # Extract one real retrieved evidence UUID from the user prompt.
        for line in body["messages"][-1]["content"].splitlines():
            if line.startswith("- id="):
                seen_evidence_id.append(line.split()[1].removeprefix("id="))
                break
        return httpx.Response(
            200,
            json={
                "model": "openai/gpt-oss-20b",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary": "OOM confirmed by exit 137.",
                                    "cited_evidence_ids": [
                                        seen_evidence_id[0],
                                        str(forged_id),
                                    ],
                                }
                            )
                        },
                    }
                ],
                "usage": {"prompt_tokens": 40, "completion_tokens": 12},
            },
        )

    pool = _pool(httpx.MockTransport(handler))
    result, ckpt = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=uuid4(),
            model_pool=pool,
            task="fast",
            data_kind="synthetic",
        )
    )
    assert ckpt.stopped_reason is None
    assert any(
        event.kind == "diagnosis" and "OOM confirmed by exit 137." in event.summary
        for event in result.trace.events
    )
    assert str(forged_id) not in {str(i) for i in ckpt.model_cited_evidence_ids}
    assert seen_evidence_id[0] in {str(i) for i in ckpt.model_cited_evidence_ids}
    assert result.package.run.model_calls == 1
    providers = [item.provider for item in result.trace.usage]
    assert providers == ["deterministic", "groq"]
    assert result.trace.usage[-1].input_tokens == 40
    assert result.trace.usage[-1].output_tokens == 12


def test_pool_unavailable_returns_partial_package_and_preserves_attempt_usage() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"Retry-After": "60"},
            json={"error": "rate_limited"},
        )

    pool = _pool(httpx.MockTransport(handler))
    result, ckpt = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=uuid4(),
            model_pool=pool,
            task="fast",
            data_kind="synthetic",
        )
    )
    assert ckpt.stopped_reason == "pool_unavailable"
    assert result.package.completion == "partial"
    assert any("paid fallback" in item for item in result.package.missing_evidence)
    assert any(event.kind == "budget" for event in result.trace.events)
    # The failed 429 attempt must still be preserved in usage and call count.
    assert result.package.run.model_calls == 1
    providers = [item.provider for item in result.trace.usage]
    assert providers == ["deterministic", "groq"]
    assert result.trace.usage[-1].model_calls == 1


def test_exhausted_model_budget_returns_partial_package_with_citations() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"Retry-After": "60"},
            json={"error": "rate_limited"},
        )

    pool = _pool(httpx.MockTransport(handler))
    result, ckpt = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=uuid4(),
            budget=OrchestrationBudget(max_model_calls=1),
            model_pool=pool,
            task="fast",
            data_kind="synthetic",
        )
    )
    assert ckpt.stopped_reason == "budget_exhausted"
    assert result.package.completion == "partial"
    assert any(
        "budget exhausted" in item and "paid fallback" in item
        for item in result.package.missing_evidence
    )
    assert any(
        event.kind == "budget" and "budget exhausted" in event.summary
        for event in result.trace.events
    )
    # The failed attempt still counts against the run and is preserved.
    assert result.package.run.model_calls == 1
    assert [item.provider for item in result.trace.usage] == ["deterministic", "groq"]
    retrieved = {item.id for item in result.package.evidence}
    assert result.package.diagnosis is not None
    assert result.package.diagnosis.root_cause is not None
    assert result.package.diagnosis.symptom.evidence_ids
    assert set(result.package.diagnosis.symptom.evidence_ids) <= retrieved
    assert set(result.package.diagnosis.root_cause.evidence_ids) <= retrieved


def test_deadline_is_recorded_once_and_never_claims_finalized() -> None:
    start = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)

    def run_case(advance_after: str, step_name: str) -> None:
        now = [start]

        def clock() -> datetime:
            return now[0]

        def advance(step: str, _ckpt: object) -> None:
            if step == advance_after:
                now[0] = start + timedelta(seconds=60)

        result, ckpt = asyncio.run(
            run_resumable_investigation(
                _adapter(),
                redact,
                run_id=uuid4(),
                budget=OrchestrationBudget(max_seconds=10.0),
                clock=clock,
                on_step_committed=advance,
            )
        )
        assert ckpt.stopped_reason == "deadline_exceeded"
        assert result.package.completion == "partial"
        budget_events = [
            event for event in result.trace.events if event.kind == "budget"
        ]
        assert len(budget_events) == 1
        assert f"'{step_name}'" in budget_events[0].summary
        deadline_notes = [
            item
            for item in result.package.missing_evidence
            if "deadline exceeded" in item
        ]
        assert len(deadline_notes) == 1
        assert f"'{step_name}'" in deadline_notes[0]
        assert not any(
            "Finalized validated package" in event.summary
            for event in result.trace.events
        )

    for advance_after, step_name in (
        ("investigate", "model_synthesis"),
        ("model_synthesis", "finalize"),
    ):
        run_case(advance_after, step_name)


def test_file_checkpoint_store_permissions_restart_and_symlink_safety(
    tmp_path: Path,
) -> None:
    ckpt_dir = tmp_path / "ckpts"
    store = FileCheckpointStore(ckpt_dir)
    run_id = uuid4()
    clock = _FakeClock(datetime(2026, 12, 19, 12, 0, tzinfo=UTC))

    asyncio.run(
        run_resumable_investigation(
            _adapter(),
            redact,
            run_id=run_id,
            checkpoints=store,
            clock=clock,
            stop_after_step="investigate",
        )
    )
    files = list(ckpt_dir.glob("*.json"))
    assert len(files) == 1
    assert stat.S_IMODE(ckpt_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600

    reloaded = FileCheckpointStore(ckpt_dir).load(run_id, 1)
    assert reloaded is not None
    assert reloaded.completed_steps == ("observe", "investigate")

    # Reject overly permissive file mode.
    os.chmod(files[0], 0o644)
    with pytest.raises(OrchestrationError, match="owner-only"):
        FileCheckpointStore(ckpt_dir).load(run_id, 1)

    # Reject symlinked checkpoint directory.
    link_dir = tmp_path / "symlink-ckpts"
    link_dir.symlink_to(ckpt_dir)
    with pytest.raises(OrchestrationError, match="symlink-free"):
        FileCheckpointStore(link_dir).load(run_id, 1)

    # Reject misplaced checkpoint whose embedded run_id doesn't match filename.
    os.chmod(files[0], 0o600)
    wrong_id = uuid4()
    wrong_path = ckpt_dir / f"{wrong_id}.rev-1.json"
    wrong_path.write_text(files[0].read_text(encoding="utf-8"), encoding="utf-8")
    os.chmod(wrong_path, 0o600)
    with pytest.raises(OrchestrationError, match="identity mismatch"):
        FileCheckpointStore(ckpt_dir).load(wrong_id, 1)


def test_unclassified_input_cannot_reach_unapproved_provider():
    def handler(_request):
        pytest.fail("unapproved provider must never be called")

    result, checkpoint = asyncio.run(
        run_resumable_investigation(
            _adapter(),
            run_id=uuid4(),
            model_pool=_pool(httpx.MockTransport(handler)),
        )
    )
    assert result.package.run.model_calls == 0
    assert checkpoint.stopped_reason == "pool_unavailable"


def test_checkpoint_rejects_concurrent_execution_and_scope_change(tmp_path):
    run_id = uuid4()
    store = FileCheckpointStore(tmp_path / "checkpoints")
    with (
        store.claim(run_id, 1),
        pytest.raises(OrchestrationError, match="already running"),
        FileCheckpointStore(tmp_path / "checkpoints").claim(run_id, 1),
    ):
        pass
    asyncio.run(
        run_resumable_investigation(
            _adapter(), run_id=run_id, checkpoints=store, stop_after_step="observe"
        )
    )
    with pytest.raises(OrchestrationError, match="scope mismatch"):
        asyncio.run(
            run_resumable_investigation(
                _adapter(), run_id=run_id, checkpoints=store, data_kind="synthetic"
            )
        )


def test_interrupted_operation_is_not_repeated(monkeypatch):
    import causivern_agent.orchestrator as orch

    store = MemoryCheckpointStore()
    run_id = uuid4()

    def interrupted(*args, **kwargs):
        raise RuntimeError("simulated crash after pending marker")

    monkeypatch.setattr(orch, "investigate", interrupted)
    with pytest.raises(RuntimeError):
        asyncio.run(
            run_resumable_investigation(_adapter(), run_id=run_id, checkpoints=store)
        )
    assert store.load(run_id, 1).pending_step == "investigate"
    result, checkpoint = asyncio.run(
        run_resumable_investigation(_adapter(), run_id=run_id, checkpoints=store)
    )
    assert checkpoint.stopped_reason == "interrupted_operation"
    assert result.package.completion == "partial"


@pytest.mark.parametrize("seconds", [float("nan"), float("inf")])
def test_nonfinite_budget_rejected(seconds):
    with pytest.raises(ValueError):
        OrchestrationBudget(max_seconds=seconds)
