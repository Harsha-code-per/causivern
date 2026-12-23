"""Resumable step-graph orchestrator with deadlines and optional ModelPool routing (#46).

Executes an explicit four-step graph:
    observe -> investigate -> model_synthesis -> finalize

Each committed step is persisted to a CheckpointStore so an interrupted run resumes
without repeating tool reads. Offline credential-free mode (`model_pool=None`) stays
the default. When a free ModelPool is supplied, PoolUnavailable and budget/deadline
exhaustion produce a valid partial package with explicit missing evidence and preserve
every attempted usage record without falling back to paid models.
"""

from __future__ import annotations

import fcntl
import math
import os
import stat
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from causivern_connectors.bundles import BundleAdapter
from causivern_contracts.models import (
    ApprovalPackage,
    RunEvent,
    RunState,
    RunTrace,
    SourceKind,
    Usage,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .budget import BudgetExceeded, RunBudget
from .investigation import (
    InvestigationBudget,
    InvestigationResult,
    investigate,
)
from .model_gateway import GatewayError
from .model_pool import ModelPool, PoolUnavailable, TaskTier
from .reasoner import reason as run_reasoning
from .redaction import redact

StepName = Literal["observe", "investigate", "model_synthesis", "finalize"]
_MAX_MODEL_SUMMARY = 1000


class OrchestrationError(RuntimeError):
    """Raised when a checkpoint is corrupted or unsafe."""


class CheckpointBusyError(OrchestrationError):
    """A worker already owns this checkpoint claim."""


@dataclass(frozen=True)
class OrchestrationBudget:
    max_tool_calls: int = 30
    max_seconds: float = 240.0
    # Counts every attempt, and free accounts answer many with a quick 429. Time and
    # tokens are the real limits.
    max_model_calls: int = 16
    # Reservations count prompt bytes as tokens, so this is far above real usage.
    max_model_tokens: int = 400_000

    def __post_init__(self) -> None:
        if (
            self.max_tool_calls <= 0
            or not math.isfinite(self.max_seconds)
            or self.max_seconds <= 0
            or self.max_model_calls <= 0
            or self.max_model_tokens <= 0
        ):
            raise ValueError("orchestration budgets must be positive")


class WorkflowCheckpoint(BaseModel):
    """Durable per-step state enabling restart without repeating tool reads."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: UUID
    revision: int = Field(ge=1)
    completed_steps: tuple[StepName, ...] = ()
    pending_step: StepName | None = None
    incident_id: UUID
    data_kind: Literal["synthetic", "redacted"]
    allowed_sources: tuple[SourceKind, ...]
    deadline_at: datetime
    events: tuple[RunEvent, ...] = ()
    package_json: str | None = None
    trace_json: str | None = None
    model_usage: tuple[Usage, ...] = ()
    model_summary: str | None = None
    model_cited_evidence_ids: tuple[UUID, ...] = ()
    missing_evidence: tuple[str, ...] = ()
    stopped_reason: str | None = None
    feedback_digest: str | None = None


class CheckpointStore(Protocol):
    def claim(self, run_id: UUID, revision: int) -> AbstractContextManager[None]: ...

    def load(self, run_id: UUID, revision: int) -> WorkflowCheckpoint | None: ...

    def save(self, checkpoint: WorkflowCheckpoint) -> None: ...


class MemoryCheckpointStore:
    """Thread-safe in-memory checkpoint store for tests and single-run usage."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[tuple[UUID, int], WorkflowCheckpoint] = {}
        self._active: set[tuple[UUID, int]] = set()

    @contextmanager
    def claim(self, run_id: UUID, revision: int) -> Iterator[None]:
        key = (run_id, revision)
        with self._lock:
            if key in self._active:
                raise OrchestrationError("checkpoint is already running")
            self._active.add(key)
        try:
            yield
        finally:
            with self._lock:
                self._active.remove(key)

    def load(self, run_id: UUID, revision: int) -> WorkflowCheckpoint | None:
        with self._lock:
            return self._items.get((run_id, revision))

    def save(self, checkpoint: WorkflowCheckpoint) -> None:
        with self._lock:
            self._items[(checkpoint.run_id, checkpoint.revision)] = checkpoint


class FileCheckpointStore:
    """Atomic owner-only JSON checkpoint store (0o600 files, 0o700 directory)."""

    def __init__(self, directory: str | Path) -> None:
        self._dir = Path(directory)
        if ".." in self._dir.parts:
            raise OrchestrationError("checkpoint directory cannot contain traversal")
        self._lock = threading.RLock()

    def _path(self, run_id: UUID, revision: int) -> Path:
        if revision < 1:
            raise OrchestrationError("checkpoint revision must be positive")
        return self._dir / f"{run_id}.rev-{revision}.json"

    def _check_dir(self) -> None:
        for parent in (self._dir.absolute(), *self._dir.absolute().parents):
            if parent.is_symlink():
                raise OrchestrationError("checkpoint directory must be symlink-free")
            if parent.exists():
                mode = parent.stat().st_mode
                if not stat.S_ISDIR(mode) or (mode & 0o022 and not mode & stat.S_ISVTX):
                    raise OrchestrationError("checkpoint directory must be owner-only")
        if self._dir.exists() and (
            self._dir.stat().st_uid != os.getuid() or self._dir.stat().st_mode & 0o077
        ):
            raise OrchestrationError("checkpoint directory must be owner-only")

    @contextmanager
    def claim(self, run_id: UUID, revision: int) -> Iterator[None]:
        self._check_dir()
        self._dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._check_dir()
        lock_path = self._path(run_id, revision).with_suffix(".lock")
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            mode = os.fstat(fd)
            if (
                not stat.S_ISREG(mode.st_mode)
                or mode.st_uid != os.getuid()
                or mode.st_mode & 0o077
            ):
                raise OrchestrationError("checkpoint lock must be owner-only")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OrchestrationError("checkpoint is already running") from None
            yield
        finally:
            os.close(fd)

    def load(self, run_id: UUID, revision: int) -> WorkflowCheckpoint | None:
        with self._lock:
            self._check_dir()
            path = self._path(run_id, revision)
            if not path.exists() and not path.is_symlink():
                return None
            st = os.lstat(path)
            if (
                not stat.S_ISREG(st.st_mode)
                or st.st_mode & 0o077
                or st.st_uid != os.getuid()
            ):
                raise OrchestrationError("checkpoint file must be owner-only")
            try:
                checkpoint = WorkflowCheckpoint.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
                if (checkpoint.run_id, checkpoint.revision) != (run_id, revision):
                    raise OrchestrationError("checkpoint identity mismatch")
                return checkpoint
            except (OSError, ValidationError, ValueError):
                raise OrchestrationError("checkpoint file is corrupt") from None

    def save(self, checkpoint: WorkflowCheckpoint) -> None:
        with self._lock:
            self._check_dir()
            if not self._dir.exists():
                self._dir.mkdir(parents=True, mode=0o700, exist_ok=True)
                os.chmod(self._dir, 0o700)
            path = self._path(checkpoint.run_id, checkpoint.revision)
            if path.is_symlink():
                raise OrchestrationError("checkpoint file must not be a symlink")
            payload = checkpoint.model_dump_json().encode("utf-8")
            fd, tmp_name = tempfile.mkstemp(
                prefix=".causivern-ckpt-", dir=str(self._dir)
            )
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, path)
                directory_fd = os.open(self._dir, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _next_event(
    run_id: UUID,
    events: list[RunEvent],
    sequence_start: int,
    occurred_at: datetime,
    kind: Literal[
        "state",
        "hypothesis",
        "tool",
        "loop",
        "budget",
        "diagnosis",
        "recommendation",
        "review",
    ],
    summary: str,
    evidence_ids: tuple[UUID, ...] = (),
    tool_event_id: UUID | None = None,
) -> RunEvent:
    used = max(
        (event.sequence for event in events),
        default=sequence_start,
    )
    event = RunEvent(
        run_id=run_id,
        sequence=used + 1,
        occurred_at=occurred_at,
        kind=kind,
        summary=summary,
        evidence_ids=evidence_ids,
        tool_event_id=tool_event_id,
    )
    events.append(event)
    return event


def _partial_deadline_result(
    adapter: BundleAdapter,
    sanitize: Callable[[str], str],
    *,
    run_id: UUID,
    revision: int,
    started_at: datetime,
    now: datetime,
    events: list[RunEvent],
    reason: str,
) -> InvestigationResult:
    incident = adapter.project_incident(sanitize)
    generated_at = max(started_at, now)
    run_data = {
        "schema_version": "1.0",
        "id": run_id,
        "incident_id": incident.id,
        "revision": revision,
        "state": RunState.AWAITING_REVIEW,
        "created_at": started_at,
        "model_calls": 0,
        "tool_calls": 0,
    }
    package = ApprovalPackage.model_validate(
        {
            "schema_version": "1.0",
            "incident": incident.model_dump(mode="python"),
            "run": run_data,
            "generated_at": generated_at,
            "missing_evidence": (reason,),
            "completion": "partial",
        }
    )
    trace = RunTrace.model_validate(
        {
            "run": run_data,
            "events": tuple(events),
            "tool_events": (),
            "evidence": (),
            "usage": (),
        }
    )
    return InvestigationResult(package=package, trace=trace)


def pending_result(
    adapter: BundleAdapter,
    sanitize: Callable[[str], str],
    *,
    run_id: UUID,
    now: datetime,
) -> InvestigationResult:
    """Placeholder stored while an investigation runs in the background."""
    return _partial_deadline_result(
        adapter,
        sanitize,
        run_id=run_id,
        revision=1,
        started_at=now,
        now=now,
        events=[],
        reason="The investigation has not finished",
    )


def _merge_final_result(
    base_pkg: ApprovalPackage,
    base_trace: RunTrace,
    *,
    events: list[RunEvent],
    model_usage: tuple[Usage, ...],
    missing_extra: tuple[str, ...],
    stopped_reason: str | None,
    now: datetime,
) -> InvestigationResult:
    all_usage = (*base_trace.usage, *model_usage)
    total_model_calls = sum(item.model_calls for item in all_usage)
    run_payload = base_pkg.run.model_dump(mode="python")
    run_payload["model_calls"] = total_model_calls
    run_payload["tool_calls"] = len(base_trace.tool_events)

    combined_missing = tuple(
        dict.fromkeys((*base_pkg.missing_evidence, *missing_extra))
    )
    completion = base_pkg.completion
    if stopped_reason is not None:
        completion = "partial"
    if completion == "partial" and not combined_missing:
        combined_missing = ("Investigation stopped before completion",)

    generated_at = max(base_pkg.generated_at, now)
    ordered_events = tuple(sorted(events, key=lambda event: event.sequence))
    pkg_payload = base_pkg.model_dump(mode="python")
    pkg_payload["run"] = run_payload
    pkg_payload["usage"] = all_usage
    pkg_payload["missing_evidence"] = combined_missing
    pkg_payload["completion"] = completion
    if (
        completion == "partial"
        and base_pkg.classification
        and base_pkg.classification.outcome == "false_alarm"
    ):
        pkg_payload["classification"] = base_pkg.classification.model_dump() | {
            "outcome": "uncertain"
        }
    pkg_payload["generated_at"] = generated_at

    trace_payload = base_trace.model_dump(mode="python")
    trace_payload["run"] = run_payload
    trace_payload["events"] = ordered_events
    trace_payload["usage"] = all_usage

    return InvestigationResult(
        package=ApprovalPackage.model_validate(pkg_payload),
        trace=RunTrace.model_validate(trace_payload),
    )


async def run_resumable_investigation(
    adapter: BundleAdapter,
    sanitize: Callable[[str], str] = redact,
    *,
    run_id: UUID,
    revision: int = 1,
    budget: OrchestrationBudget = OrchestrationBudget(),
    checkpoints: CheckpointStore | None = None,
    model_pool: ModelPool | None = None,
    task: TaskTier = "deep",
    data_kind: Literal["synthetic", "redacted"] = "redacted",
    allowed_sources: Iterable[SourceKind] = tuple(SourceKind),
    clock: Callable[[], datetime] = _utc_now,
    sequence_start: int = 0,
    stop_after_step: StepName | None = None,
    feedback: str | None = None,
    on_step_committed: Callable[[StepName, WorkflowCheckpoint], None] | None = None,
    on_events: Callable[[tuple[RunEvent, ...]], None] | None = None,
) -> tuple[InvestigationResult, WorkflowCheckpoint]:
    """Run or resume a bounded investigation with optional free ModelPool routing.

    `on_events` receives every event recorded so far whenever new ones are added.
    """
    store: CheckpointStore = (
        checkpoints if checkpoints is not None else MemoryCheckpointStore()
    )
    sources = tuple(sorted(set(allowed_sources), key=str))
    feedback_digest = (
        sha256(sanitize(feedback).encode()).hexdigest() if feedback else None
    )
    with store.claim(run_id, revision):
        existing = store.load(run_id, revision)
        if existing is not None and (
            existing.run_id != run_id
            or existing.revision != revision
            or existing.incident_id != adapter.incident_id
            or existing.data_kind != data_kind
            or existing.allowed_sources != sources
            or existing.feedback_digest != feedback_digest
        ):
            raise OrchestrationError("checkpoint scope mismatch")
        started_at = clock()
        if existing is not None:
            completed: list[StepName] = list(existing.completed_steps)
            events: list[RunEvent] = list(existing.events)
            deadline_at = existing.deadline_at
            package_json = existing.package_json
            trace_json = existing.trace_json
            model_usage: tuple[Usage, ...] = existing.model_usage
            model_summary = existing.model_summary
            model_cited = existing.model_cited_evidence_ids
            missing: list[str] = list(existing.missing_evidence)
            stopped_reason = existing.stopped_reason
            pending_step = existing.pending_step
            last_step = completed[-1] if completed else "start"
            _next_event(
                run_id,
                events,
                sequence_start,
                started_at,
                "loop",
                f"Resumed investigation from last committed step: {last_step}",
            )
        else:
            completed = []
            events = []
            deadline_at = started_at + timedelta(seconds=budget.max_seconds)
            package_json = None
            trace_json = None
            model_usage = ()
            model_summary = None
            model_cited = ()
            missing = []
            stopped_reason = None
            pending_step = None

        def publish() -> None:
            if on_events is not None:
                on_events(tuple(events))

        def commit(
            step: StepName, *, pending: bool = False, skipped: bool = False
        ) -> WorkflowCheckpoint:
            nonlocal pending_step
            pending_step = step if pending else None
            if not pending and not skipped and step not in completed:
                completed.append(step)
            ckpt = WorkflowCheckpoint(
                run_id=run_id,
                revision=revision,
                completed_steps=tuple(completed),
                pending_step=pending_step,
                incident_id=adapter.incident_id,
                data_kind=data_kind,
                allowed_sources=sources,
                deadline_at=deadline_at,
                events=tuple(events),
                package_json=package_json,
                trace_json=trace_json,
                model_usage=model_usage,
                model_summary=model_summary,
                model_cited_evidence_ids=model_cited,
                missing_evidence=tuple(missing),
                stopped_reason=stopped_reason,
                feedback_digest=feedback_digest,
            )
            try:
                store.save(ckpt)
            except (OSError, OrchestrationError):
                raise OrchestrationError(
                    "checkpoint write failed; step not confirmed durable"
                ) from None
            publish()
            if on_step_committed is not None and not pending and not skipped:
                on_step_committed(step, ckpt)
            return ckpt

        def deadline_exceeded(step: StepName) -> bool:
            nonlocal stopped_reason
            if stopped_reason == "deadline_exceeded":
                return True
            now = clock()
            if now >= deadline_at:
                stopped_reason = "deadline_exceeded"
                reason = f"Investigation deadline exceeded before step '{step}'"
                if reason not in missing:
                    missing.append(reason)
                _next_event(run_id, events, sequence_start, now, "budget", reason)
                return True
            return False

        def build_result() -> InvestigationResult:
            if package_json is not None and trace_json is not None:
                base_pkg = ApprovalPackage.model_validate_json(package_json)
                base_trace = RunTrace.model_validate_json(trace_json)
                return _merge_final_result(
                    base_pkg,
                    base_trace,
                    events=events,
                    model_usage=model_usage,
                    missing_extra=tuple(missing),
                    stopped_reason=stopped_reason,
                    now=clock(),
                )
            reason = (
                missing[0]
                if missing
                else "Investigation stopped before evidence retrieval completed"
            )
            return _partial_deadline_result(
                adapter,
                sanitize,
                run_id=run_id,
                revision=revision,
                started_at=started_at,
                now=clock(),
                events=events,
                reason=reason,
            )

        if pending_step:
            stopped_reason = "interrupted_operation"
            reason = f"Interrupted {pending_step} operation; completion and usage are unknown, so it was not repeated"
            missing.append(reason)
            _next_event(run_id, events, sequence_start, clock(), "budget", reason)
            ckpt = commit("finalize")
            return build_result(), ckpt

        if "finalize" in completed or stopped_reason == "deadline_exceeded":
            assert existing is not None
            return build_result(), existing

        # Step 1: observe
        if "observe" not in completed:
            if deadline_exceeded("observe"):
                ckpt = commit("finalize", skipped=True)
                return build_result(), ckpt
            _next_event(
                run_id,
                events,
                sequence_start,
                clock(),
                "state",
                "Observed incident bundle and validated read-only scope",
            )
            ckpt = commit("observe")
            if stop_after_step == "observe":
                return build_result(), ckpt

        # Step 2: investigate (deterministic read-only tool pass, never repeated on resume)
        if "investigate" not in completed:
            if deadline_exceeded("investigate"):
                ckpt = commit("finalize", skipped=True)
                return build_result(), ckpt
            next_seq = max((event.sequence for event in events), default=sequence_start)
            commit("investigate", pending=True)
            inv = investigate(
                adapter,
                sanitize,
                run_id=run_id,
                revision=revision,
                budget=InvestigationBudget(max_tool_calls=budget.max_tool_calls),
                clock=clock,
                allowed_sources=sources,
                sequence_start=next_seq,
                feedback=feedback,
            )
            events.extend(inv.trace.events)
            package_json = inv.package.model_dump_json()
            trace_json = inv.trace.model_dump_json()
            ckpt = commit("investigate")
            if stop_after_step == "investigate":
                return build_result(), ckpt

        # Step 3: optional ModelPool synthesis (offline CI skips this cleanly)
        if "model_synthesis" not in completed:
            if deadline_exceeded("model_synthesis"):
                ckpt = commit("model_synthesis", skipped=True)
                return build_result(), ckpt
            elif model_pool is None:
                _next_event(
                    run_id,
                    events,
                    sequence_start,
                    clock(),
                    "state",
                    "Offline deterministic mode: no external model pool configured",
                )
            else:
                assert package_json is not None and trace_json is not None
                base_pkg = ApprovalPackage.model_validate_json(package_json)
                remaining = max(0.001, (deadline_at - clock()).total_seconds())
                run_budget = RunBudget(
                    max_calls=budget.max_model_calls,
                    max_tokens=budget.max_model_tokens,
                    max_seconds=remaining,
                )
                commit("model_synthesis", pending=True)

                def emit(
                    kind: str, summary: str, ids: tuple[UUID, ...], tool: UUID | None
                ) -> None:
                    _next_event(
                        run_id,
                        events,
                        sequence_start,
                        clock(),
                        kind,  # type: ignore[arg-type]
                        sanitize(summary),
                        evidence_ids=ids,
                        tool_event_id=tool,
                    )
                    publish()

                recorded = len(events)
                try:
                    reasoning = await run_reasoning(
                        InvestigationResult(
                            package=base_pkg,
                            trace=RunTrace.model_validate_json(trace_json),
                        ),
                        adapter,
                        sanitize,
                        pool=model_pool,
                        budget=run_budget,
                        data_kind=data_kind,
                        task=task,
                        clock=clock,
                        allowed_sources=sources,
                        max_tool_calls=budget.max_tool_calls,
                        emit=emit,
                        feedback=feedback,
                    )
                    if reasoning.result is not None:
                        package_json = reasoning.result.package.model_dump_json()
                        trace_json = reasoning.result.trace.model_dump_json()
                        model_cited = reasoning.cited
                        model_summary = sanitize(events[-1].summary)[
                            :_MAX_MODEL_SUMMARY
                        ]
                    elif reasoning.note:
                        missing.append(reasoning.note)
                except (PoolUnavailable, BudgetExceeded) as exc:
                    stopped_reason = (
                        "pool_unavailable"
                        if isinstance(exc, PoolUnavailable)
                        else "budget_exhausted"
                    )
                    stop_reason = (
                        "Free model pool unavailable; returning partial result without paid fallback"
                        if isinstance(exc, PoolUnavailable)
                        else "Model budget exhausted; returning partial result without paid fallback"
                    )
                    if stop_reason not in missing:
                        missing.append(stop_reason)
                    _next_event(
                        run_id, events, sequence_start, clock(), "budget", stop_reason
                    )
                except GatewayError as exc:
                    # Only fixed gateway categories are safe to publish.
                    category = str(exc)
                    allowed = {
                        "provider_reported_nonzero_cost",
                        "provider_dns_failed",
                        "provider_dns_resolved_nonpublic_address",
                        "provider_response_too_large",
                        "provider_invalid_structured_output",
                        "provider_returned_unapproved_model",
                        "provider_completion_incomplete",
                        "provider_refused_or_requested_tool",
                        "provider_response_contains_sensitive_data",
                    }
                    stopped_reason = (
                        category if category in allowed else "gateway_error"
                    )
                    stop_reason = f"Model gateway rejected the request ({stopped_reason}); returning partial result"
                    if stop_reason not in missing:
                        missing.append(stop_reason)
                    _next_event(
                        run_id, events, sequence_start, clock(), "state", stop_reason
                    )
                finally:
                    # Preserve every attempted request (including 429/failed attempts).
                    model_usage = tuple(run_budget.usage)
                    if model_cited == () and model_summary is None:
                        # The searches of an abandoned loop are not in the package, so
                        # events must not reference their evidence.
                        events[recorded:] = [
                            event.model_copy(
                                update={"evidence_ids": (), "tool_event_id": None}
                            )
                            for event in events[recorded:]
                        ]
            ckpt = commit("model_synthesis")
            if stop_after_step == "model_synthesis":
                return build_result(), ckpt

        # Step 4: finalize
        if "finalize" not in completed and not deadline_exceeded("finalize"):
            _next_event(
                run_id,
                events,
                sequence_start,
                clock(),
                "state",
                "Finalized validated package and trace",
            )
        ckpt = commit("finalize", skipped=stopped_reason == "deadline_exceeded")
        return build_result(), ckpt
