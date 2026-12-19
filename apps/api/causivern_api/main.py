"""HTTP API for ingestion, investigation runs, packages, traces and reviews (#13).

Single-tenant, in-process: one API token (CAUSIVERN_API_TOKEN) authorizes every
call except /health. Interactive docs are disabled; the OpenAPI schema is served
only to authorized callers at /openapi.json. Requests are read-only with respect to
sources. Errors never include bundle contents. Durable storage and multi-user
authorization are not implemented yet and are tracked in #13 and #19.
"""

import hmac
import json
import os
import threading
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Any
from uuid import UUID, uuid4

import simplejson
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
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class RequestSizeLimit:
    """Bound all HTTP request bodies before framework decoding."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return
        declared = Request(scope).headers.get("content-length")
        if declared is not None and (not declared.isdigit() or len(declared) > 10):
            await JSONResponse({"detail": "invalid content-length"}, status_code=400)(
                scope, receive, send
            )
            return
        if declared is not None and int(declared) > MAX_BUNDLE_BYTES:
            await JSONResponse(
                {"detail": "request exceeds the size limit"}, status_code=413
            )(scope, receive, send)
            return
        chunks: list[bytes] = []
        received = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            received += len(chunk)
            if received > MAX_BUNDLE_BYTES:
                await JSONResponse(
                    {"detail": "request exceeds the size limit"}, status_code=413
                )(scope, receive, send)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        pending = True

        async def replay():
            nonlocal pending
            if pending:
                pending = False
                return {
                    "type": "http.request",
                    "body": b"".join(chunks),
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay, send)


app = FastAPI(
    title="Causivern",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(RequestSizeLimit)


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Framework validation details can include submitted credentials or evidence.
    return JSONResponse({"detail": "invalid request"}, status_code=422)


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
    # RFC 7235: the scheme is case-insensitive and any run of whitespace may separate it.
    parts = (authorization or "").split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(401, "missing or invalid token")
    if not hmac.compare_digest(parts[1].encode(), expected.encode()):
        raise HTTPException(401, "missing or invalid token")
    return _ACTOR


Auth = Annotated[str, Depends(require_token)]


def _run_or_404(run_id: UUID) -> RunRecord:
    try:
        return _STORE.get(run_id)
    except ReviewError as exc:
        raise HTTPException(exc.status, exc.message) from None


def _revision_or_404(record: RunRecord, revision: int | None):
    """The current investigation, or the immutable snapshot of a given revision."""
    if revision is None:
        return record.result
    found = record.result_for(revision)
    if found is None:
        raise HTTPException(404, "revision not found")
    return found


def _canonical_digest(body: bytes) -> str:
    """Digest of the parsed bundle, so equivalent JSON (whitespace, key order) matches."""
    canonical = simplejson.dumps(
        json.loads(body, parse_float=Decimal),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/openapi.json", include_in_schema=False)
def openapi_schema(_: Auth) -> dict[str, Any]:
    return app.openapi()


@app.post("/incidents", status_code=201, response_model=Incident)
async def create_incident(request: Request, response: Response, _: Auth) -> Incident:
    body = await request.body()
    try:
        adapter = BundleAdapter.from_json(body)
    except BundleError as exc:
        raise HTTPException(422, str(exc)) from None
    incident = adapter.project_incident(redact)
    digest = _canonical_digest(body)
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


RevisionQuery = Annotated[int | None, Query(ge=1)]


@app.get("/runs/{run_id}/package", response_model=ApprovalPackage)
def get_package(
    run_id: UUID, _: Auth, revision: RevisionQuery = None
) -> ApprovalPackage:
    return _revision_or_404(_run_or_404(run_id), revision).package


@app.get("/runs/{run_id}/trace", response_model=RunTrace)
def get_trace(run_id: UUID, _: Auth, revision: RevisionQuery = None) -> RunTrace:
    record = _run_or_404(run_id)
    result = _revision_or_404(record, revision)
    if result is record.result:
        return result.trace.model_copy(update={"run": record.run()})
    return result.trace


@app.get("/runs/{run_id}/events", response_model=list[RunEvent])
def get_events(
    run_id: UUID,
    _: Auth,
    after: Annotated[int, Query(ge=0)] = 0,
) -> list[RunEvent]:
    record = _run_or_404(run_id)
    return [
        event
        for result in (*record.history, record.result)
        for event in result.trace.events
        if event.sequence > after
    ]


@app.post("/runs/{run_id}/review", status_code=201, response_model=ReviewRecord)
def review_run(run_id: UUID, body: ReviewRequest, actor: Auth) -> ReviewRecord:
    def rerun(
        revision: int, incident_id: UUID, sequence_start: int
    ) -> InvestigationResult:
        adapter = _INCIDENTS[incident_id][1]
        return investigate(
            adapter,
            redact,
            run_id=run_id,
            revision=revision,
            clock=_now,
            sequence_start=sequence_start,
        )

    try:
        # Shares _LOCK with start_run, so the active-run check and a re-investigation
        # cannot interleave and leave two runs awaiting review for one incident.
        with _LOCK:
            if body.feedback is not None and redact(body.feedback) != body.feedback:
                raise HTTPException(422, "remove sensitive data from review feedback")
            return _STORE.decide(run_id, body, actor, _now(), rerun)
    except ReviewError as exc:
        raise HTTPException(exc.status, exc.message) from None
