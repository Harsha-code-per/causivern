"""HTTP API for ingestion, investigation runs, packages, traces and reviews (#13).

Single-tenant, in-process: one API token (CAUSIVERN_API_TOKEN) authorizes every
call except /health. Requests are read-only with respect to sources. Errors never
include bundle contents. Durable storage and multi-user authorization are not
implemented yet and are tracked in #13 and #19.
"""

import hmac
import os
import threading
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated
from uuid import UUID, uuid4

from causivern_agent.investigation import InvestigationResult, investigate
from causivern_agent.redaction import redact
from causivern_agent.review import ReviewError, ReviewStore, RunRecord
from causivern_connectors.bundles import MAX_BUNDLE_BYTES, BundleAdapter, BundleError
from causivern_contracts.models import (
    ApprovalPackage,
    Incident,
    ReviewRecord,
    ReviewRequest,
    Run,
    RunEvent,
    RunTrace,
    StartRunRequest,
)
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response

app = FastAPI(title="Causivern", version="0.1.0")

_LOCK = threading.Lock()
_STORE = ReviewStore()
_INCIDENTS: dict[UUID, tuple[str, BundleAdapter, Incident]] = {}
_START_KEYS: dict[tuple[UUID, UUID], UUID] = {}
_ACTIVE: dict[UUID, UUID] = {}
_ACTOR = "api-user"


def _now() -> datetime:
    return datetime.now(UTC)


def require_token(authorization: Annotated[str | None, Header()] = None) -> str:
    expected = os.environ.get("CAUSIVERN_API_TOKEN", "")
    if not expected:
        raise HTTPException(503, "API token is not configured")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme != "Bearer" or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(401, "missing or invalid token")
    return _ACTOR


Auth = Annotated[str, Depends(require_token)]


def _run_or_404(run_id: UUID):
    try:
        return _STORE.get(run_id)
    except ReviewError as exc:
        raise HTTPException(exc.status, exc.message) from None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/incidents", status_code=201, response_model=Incident)
async def create_incident(request: Request, response: Response, _: Auth) -> Incident:
    declared = request.headers.get("content-length")
    if declared is not None:
        if not declared.isdigit():
            raise HTTPException(400, "invalid content-length")
        if int(declared) > MAX_BUNDLE_BYTES:
            raise HTTPException(413, "bundle exceeds the size limit")
    # Stream and count bytes so an absent or chunked length cannot buffer past the cap.
    chunks: list[bytes] = []
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > MAX_BUNDLE_BYTES:
            raise HTTPException(413, "bundle exceeds the size limit")
        chunks.append(chunk)
    body = b"".join(chunks)
    try:
        adapter = BundleAdapter.from_json(body)
    except BundleError as exc:
        raise HTTPException(422, str(exc)) from None
    incident = adapter.project_incident(redact)
    digest = sha256(body).hexdigest()
    with _LOCK:
        stored = _INCIDENTS.get(incident.id)
        if stored is not None:
            if stored[0] != digest:
                raise HTTPException(409, "bundle id was reused with different contents")
            response.status_code = 200
            return stored[2]
        _INCIDENTS[incident.id] = (digest, adapter, incident)
    return incident


@app.post("/incidents/{incident_id}/runs", status_code=202, response_model=Run)
def start_run(
    incident_id: UUID,
    body: StartRunRequest,
    response: Response,
    _: Auth,
) -> Run:
    with _LOCK:
        stored = _INCIDENTS.get(incident_id)
        if stored is None:
            raise HTTPException(404, "incident not found")
        prior = _START_KEYS.get((incident_id, body.idempotency_key))
        if prior is not None:
            response.status_code = 200
            return _STORE.get(prior).run()
        active = _ACTIVE.get(incident_id)
        if active is not None and _STORE.get(active).state == "awaiting_review":
            raise HTTPException(
                409, "an investigation for this incident is awaiting review"
            )
        run_id = uuid4()
        record = RunRecord(
            result=investigate(stored[1], redact, run_id=run_id, clock=_now)
        )
        _STORE.add(record)
        _ACTIVE[incident_id] = run_id
        _START_KEYS[(incident_id, body.idempotency_key)] = run_id
    return record.run()


@app.get("/runs/{run_id}", response_model=Run)
def get_run(run_id: UUID, _: Auth) -> Run:
    return _run_or_404(run_id).run()


@app.get("/runs/{run_id}/package", response_model=ApprovalPackage)
def get_package(run_id: UUID, _: Auth) -> ApprovalPackage:
    return _run_or_404(run_id).result.package


@app.get("/runs/{run_id}/trace", response_model=RunTrace)
def get_trace(run_id: UUID, _: Auth) -> RunTrace:
    record = _run_or_404(run_id)
    return record.result.trace.model_copy(update={"run": record.run()})


@app.get("/runs/{run_id}/events", response_model=list[RunEvent])
def get_events(
    run_id: UUID,
    _: Auth,
    after: Annotated[int, Query(ge=0)] = 0,
) -> list[RunEvent]:
    record = _run_or_404(run_id)
    return [event for event in record.result.trace.events if event.sequence > after]


@app.post("/runs/{run_id}/review", status_code=201, response_model=ReviewRecord)
def review_run(run_id: UUID, body: ReviewRequest, actor: Auth) -> ReviewRecord:
    def rerun(revision: int, incident_id: UUID) -> InvestigationResult:
        adapter = _INCIDENTS[incident_id][1]
        return investigate(
            adapter, redact, run_id=run_id, revision=revision, clock=_now
        )

    try:
        return _STORE.decide(run_id, body, actor, _now(), rerun)
    except ReviewError as exc:
        raise HTTPException(exc.status, exc.message) from None
