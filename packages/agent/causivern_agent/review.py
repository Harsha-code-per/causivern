"""Human review of run revisions (#19).

Reviews are human decisions only: they set the run's decision state and never
touch a source system. Packages are immutable snapshots of the investigation, so
the decision state lives on the run record. `RunRecord.package_for` adds it on reading.

Rejected: stale revisions, replayed idempotency keys with a different payload,
decisions on finished runs, approval of partial results, and re-investigation
beyond MAX_REVISIONS. A re-investigation runs before any state changes, so a failed
re-run leaves the run awaiting review. Earlier revisions stay retrievable. Storage
is in memory; durable storage is tracked in #13.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from causivern_contracts.models import (
    ApprovalPackage,
    ReviewRecord,
    ReviewRequest,
    Run,
)

from .investigation import InvestigationResult

MAX_REVISIONS = 3
APPROVABLE = ("complete", "false_alarm")


class ReviewError(Exception):
    """A rejected request. `status` is the HTTP status the API returns."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# Re-runs the investigation for a new revision, continuing event numbering from
# `sequence_start`. Must not call back into the store.
Rerun = Callable[[int, UUID, int], InvestigationResult]


@dataclass
class RunRecord:
    result: InvestigationResult
    # Defaults to the investigation's own state, so a failed assembly is never reviewable.
    state: str = ""
    feedback: list[str] = field(default_factory=list)
    reviews: list[ReviewRecord] = field(default_factory=list)
    keys: dict[UUID, ReviewRecord] = field(default_factory=dict)
    # Superseded revisions, oldest first. Their packages stay immutable and retrievable.
    history: list[InvestigationResult] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.state:
            self.state = self.result.package.run.state

    @property
    def run_id(self) -> UUID:
        return self.result.package.run.id

    def run(self) -> Run:
        return self.result.package.run.model_copy(update={"state": self.state})

    def result_for(self, revision: int) -> InvestigationResult | None:
        for past in (*self.history, self.result):
            if past.package.run.revision == revision:
                return past
        return None

    def package_for(self, revision: int | None = None) -> ApprovalPackage | None:
        """The package of one revision as a reader should see it, with its decision.

        The stored investigation is not changed. `reviews` holds the decision on this
        revision and those on earlier ones, because they explain why it exists.
        """
        found = self.result if revision is None else self.result_for(revision)
        if found is None:
            return None
        number = found.package.run.revision
        status = (
            "superseded"
            if found is not self.result
            else self.state
            if self.state in ("approved", "rejected")
            else "pending"
        )
        return ApprovalPackage.model_validate(
            found.package.model_dump()
            | {
                "approval_status": status,
                "reviews": [
                    review.model_dump()
                    for review in self.reviews
                    if review.request.revision <= number
                ],
            }
        )

    def last_sequence(self) -> int:
        return max((event.sequence for event in self.result.trace.events), default=0)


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
                if replay.request != request:
                    raise ReviewError(
                        409, "idempotency key was used with a different decision"
                    )
                if replay.actor_id != actor_id:
                    raise ReviewError(
                        409, "idempotency key was already used by another reviewer"
                    )
                return replay

            if record.state == "investigating":
                raise ReviewError(409, "the investigation is still running")
            if record.state != "awaiting_review":
                raise ReviewError(409, "run is already final")
            run = record.result.package.run
            if request.revision != run.revision:
                raise ReviewError(409, "stale revision; reload the run before deciding")
            if (
                request.guard_accepted is not None
                and record.result.package.guard is None
            ):
                raise ReviewError(409, "this revision has no guard to decide on")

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
                # Run first: if the re-investigation fails, no state has changed.
                try:
                    rerun_result = rerun(
                        run.revision + 1,
                        record.result.package.incident.id,
                        record.last_sequence(),
                    )
                except ReviewError:
                    raise  # a refusal with its own reason
                except Exception:  # noqa: BLE001 - report failure without internals
                    raise ReviewError(
                        500, "re-investigation failed; the run is unchanged"
                    ) from None
                record.feedback.append(request.feedback)
                record = RunRecord(
                    result=rerun_result,
                    feedback=record.feedback,
                    reviews=record.reviews,
                    keys=record.keys,
                    history=[*record.history, record.result],
                )
                self._runs[run_id] = record

            review = ReviewRecord(
                run_id=run_id, actor_id=actor_id, decided_at=now, request=request
            )
            record.reviews.append(review)
            record.keys[request.idempotency_key] = review
            return review
