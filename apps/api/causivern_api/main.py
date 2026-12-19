"""HTTP API for ingestion, investigation runs, packages, traces and reviews (#13, #19).

Single-tenant: one API token (CAUSIVERN_API_TOKEN) authorizes every call except
/health. Interactive docs are disabled; the OpenAPI schema is served only to
authorized callers at /openapi.json. Requests are read-only with respect to sources.
Errors never include bundle contents.

State is durable in a local SQLite file (CAUSIVERN_DB_PATH, default
data/causivern.sqlite3). Restarting the process reloads every incident, run,
revision, review and idempotency key. Multi-user authorization is not implemented
yet and is tracked in #13.
"""

import hmac
import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

import simplejson
from causivern_agent.investigation import InvestigationResult, investigate
from causivern_agent.redaction import redact
from causivern_agent.render import render_markdown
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

from .storage import Storage, decode_run, encode_run

DEFAULT_DB_PATH = Path("data/causivern.sqlite3")
_ACTOR = "api-user"
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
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


def _now() -> datetime:
    return datetime.now(UTC)


class _Service:
    """Process-wide state: the durable store, a review cache and one write lock."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.storage = Storage(path)
        self.lock = threading.Lock()
        self.store = ReviewStore()
        self.incidents: dict[UUID, tuple[str, BundleAdapter, Incident]] = {}
        for record in self.storage.all_runs():
            self.store.add(record)


_service: _Service | None = None
_service_lock = threading.Lock()


def _svc() -> _Service:
    """The service for the configured database. A changed path reloads from that file."""
    global _service
    path = Path(os.environ.get("CAUSIVERN_DB_PATH") or DEFAULT_DB_PATH)
    with _service_lock:
        if _service is None or _service.path != path:
            replacement = _Service(path)
            if _service is not None:
                _service.storage.close()
            _service = replacement
        return _service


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
RevisionQuery = Annotated[int | None, Query(ge=1)]


def _incident(
    svc: _Service, incident_id: UUID
) -> tuple[str, BundleAdapter, Incident] | None:
    cached = svc.incidents.get(incident_id)
    if cached is not None:
        return cached
    row = svc.storage.get_incident(incident_id)
    if row is None:
        return None
    digest, bundle, incident_json = row
    entry = (
        digest,
        BundleAdapter.from_json(bundle),
        Incident.model_validate_json(incident_json),
    )
    svc.incidents[incident_id] = entry
    return entry


def _run_or_404(run_id: UUID) -> RunRecord:
    try:
        return _svc().store.get(run_id)
    except ReviewError as exc:
        raise HTTPException(exc.status, exc.message) from None


def _revision_or_404(record: RunRecord, revision: int | None) -> InvestigationResult:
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


def _safe_identifier(value: str) -> str:
    safe = redact(value)
    return value if safe == value else "redacted-" + sha256(value.encode()).hexdigest()


def _sanitize_content(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_sanitize_content(item) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            # A credential field may contain an object, number or string. Mask the
            # full value before traversing it, and sanitize untrusted field names.
            safe_key = _safe_identifier(key)
            if redact(key + "=maskprobe") != key + "=maskprobe":
                result[safe_key] = "[REDACTED]"
            else:
                result[safe_key] = _sanitize_content(item)
        return result
    return value


def _sanitized_bundle(body: bytes) -> bytes:
    data = json.loads(body, parse_float=Decimal)
    data["bundle_id"] = _safe_identifier(data["bundle_id"])
    for signal in data["signals"]:
        signal["source_id"] = _safe_identifier(signal["source_id"])
        signal["component"] = _safe_identifier(signal["component"])
        signal["summary"] = redact(signal["summary"])
    for record in data.get("records", []):
        record["source_id"] = _safe_identifier(record["source_id"])
        record["component"] = _safe_identifier(record["component"])
        if record.get("source_locator") is not None:
            record["source_locator"] = _safe_identifier(record["source_locator"])
        record["content"] = _sanitize_content(record["content"])
    return simplejson.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


@app.exception_handler(sqlite3.Error)
@app.exception_handler(OSError)
async def storage_failure(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": "local storage unavailable"}, status_code=503)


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
        BundleAdapter.from_json(body)
        safe_bundle = _sanitized_bundle(body)
        adapter = BundleAdapter.from_json(safe_bundle)
    except BundleError as exc:
        raise HTTPException(422, str(exc)) from None
    incident = adapter.project_incident(redact)
    digest = _canonical_digest(body)
    svc = _svc()
    with svc.lock:
        stored = _incident(svc, incident.id)
        if stored is not None:
            if stored[0] != digest:
                raise HTTPException(409, "bundle id was reused with different contents")
            response.status_code = 200
            return stored[2]
        svc.storage.put_incident(
            incident.id, digest, safe_bundle, incident.model_dump_json()
        )
        svc.incidents[incident.id] = (digest, adapter, incident)
    return incident


@app.post("/incidents/{incident_id}/runs", status_code=202, response_model=Run)
def start_run(
    incident_id: UUID,
    body: StartRunRequest,
    response: Response,
    _: Auth,
) -> Run:
    svc = _svc()
    with svc.lock:
        stored = _incident(svc, incident_id)
        if stored is None:
            raise HTTPException(404, "incident not found")
        prior = svc.storage.run_for_key(incident_id, body.idempotency_key)
        if prior is not None:
            response.status_code = 200
            return svc.store.get(prior).run()
        active = svc.storage.active_run(incident_id)
        if active is not None and svc.store.get(active).state == "awaiting_review":
            raise HTTPException(
                409, "an investigation for this incident is awaiting review"
            )
        run_id = uuid4()
        record = RunRecord(
            result=investigate(stored[1], redact, run_id=run_id, clock=_now)
        )
        svc.storage.commit_run(
            run_id, incident_id, encode_run(record), start_key=body.idempotency_key
        )
        svc.store.add(record)
    return record.run()


@app.get("/runs/{run_id}", response_model=Run)
def get_run(run_id: UUID, _: Auth) -> Run:
    return _run_or_404(run_id).run()


@app.get("/runs/{run_id}/package", response_model=ApprovalPackage)
def get_package(
    run_id: UUID, _: Auth, revision: RevisionQuery = None
) -> ApprovalPackage:
    return _revision_or_404(_run_or_404(run_id), revision).package


@app.get("/runs/{run_id}/package.md", response_class=PlainTextResponse)
def get_package_markdown(
    run_id: UUID, _: Auth, revision: RevisionQuery = None
) -> PlainTextResponse:
    result = _revision_or_404(_run_or_404(run_id), revision)
    return PlainTextResponse(
        render_markdown(result.package), media_type="text/markdown; charset=utf-8"
    )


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
    svc = _svc()

    def rerun(
        revision: int, incident_id: UUID, sequence_start: int
    ) -> InvestigationResult:
        stored = _incident(svc, incident_id)
        if stored is None:  # the run's incident was stored before the run existed
            raise ReviewError(500, "incident for run is missing")
        return investigate(
            stored[1],
            redact,
            run_id=run_id,
            revision=revision,
            clock=_now,
            sequence_start=sequence_start,
        )

    try:
        with svc.lock:
            if body.feedback is not None and redact(body.feedback) != body.feedback:
                raise HTTPException(422, "remove sensitive data from review feedback")
            current = svc.store.get(run_id)
            staged = ReviewStore()
            staged.add(decode_run(encode_run(current)))
            review = staged.decide(run_id, body, actor, _now(), rerun)
            updated = staged.get(run_id)
            svc.storage.commit_run(
                run_id, current.result.package.run.incident_id, encode_run(updated)
            )
            svc.store.add(updated)
            return review
    except ReviewError as exc:
        raise HTTPException(exc.status, exc.message) from None
