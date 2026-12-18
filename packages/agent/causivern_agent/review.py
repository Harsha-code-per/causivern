"""Human review of run revisions (#19).

Reviews are human decisions only: they set the run's decision state and never
touch a source system. Packages are immutable snapshots of the investigation, so
the decision state lives on the run record, not inside the package.

Rejected: stale revisions, replayed idempotency keys with a different payload,
decisions on finished runs, approval of partial results, and re-investigation
beyond MAX_REVISIONS. Storage is in memory; durable storage is tracked in #13.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from causivern_contracts.models import ReviewRecord, ReviewRequest, Run

from .investigation import InvestigationResult

MAX_REVISIONS = 3
APPROVABLE = ("complete", "false_alarm")


class ReviewError(Exception):
    """A rejected request. `status` is the HTTP status the API returns."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# Re-runs the investigation for a new revision. Must not call back into the store.
Rerun = Callable[[int, UUID], InvestigationResult]


@dataclass
class RunRecord:
    result: InvestigationResult
    state: str = "awaiting_review"
    feedback: list[str] = field(default_factory=list)
    reviews: list[ReviewRecord] = field(default_factory=list)
    keys: dict[UUID, ReviewRecord] = field(default_factory=dict)

    @property
    def run_id(self) -> UUID:
        return self.result.package.run.id

    def run(self) -> Run:
        return self.result.package.run.model_copy(update={"state": self.state})


class ReviewStore:
    def __init__(self) -> None:
        self._runs: dict[UUID, RunRecord] = {}
        self._lock = threading.Lock()

    def add(self, record: RunRecord) -> None:
        with self._lock:
            self._runs[record.run_id] = record

    def get(self, run_id: UUID) -> RunRecord:
        with self._lock:
            record = self._runs.get(run_id)
        if record is None:
            raise ReviewError(404, "run not found")
        return record

    def decide(
        self,
        run_id: UUID,
        request: ReviewRequest,
        actor_id: str,
        now: datetime,
        rerun: Rerun,
    ) -> ReviewRecord:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise ReviewError(404, "run not found")

            replay = record.keys.get(request.idempotency_key)
            if replay is not None:
                if replay.request == request:
                    return replay
                raise ReviewError(
                    409, "idempotency key was used with a different decision"
                )

            if record.state != "awaiting_review":
                raise ReviewError(409, "run is already final")
            run = record.result.package.run
            if request.revision != run.revision:
                raise ReviewError(409, "stale revision; reload the run before deciding")

            if request.decision == "approve":
                if record.result.package.completion not in APPROVABLE:
                    raise ReviewError(
                        409,
                        "partial results cannot be approved; reject or request more investigation",
                    )
                record.state = "approved"
            elif request.decision == "reject":
                record.state = "rejected"
            else:
                if run.revision >= MAX_REVISIONS:
                    raise ReviewError(409, "investigation revision limit reached")
                assert request.feedback is not None  # enforced by ReviewRequest
                record.feedback.append(request.feedback)
                record.state = "superseded"
                rerun_result = rerun(
                    run.revision + 1, record.result.package.incident.id
                )
                record = RunRecord(
                    result=rerun_result,
                    feedback=record.feedback,
                    reviews=record.reviews,
                    keys=record.keys,
                )
                self._runs[run_id] = record

            review = ReviewRecord(
                run_id=run_id, actor_id=actor_id, decided_at=now, request=request
            )
            record.reviews.append(review)
            record.keys[request.idempotency_key] = review
            return review
