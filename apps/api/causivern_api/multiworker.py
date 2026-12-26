"""Multi-worker, workspace-scoped store and authenticated API factory (#47).

Uses SQLite WAL mode with BEGIN IMMEDIATE transactions and optimistic version
checks so multiple workers share consistent state at zero infrastructure cost.
The StoreBackend protocol isolates storage so PostgreSQL can replace SQLite
without changing route handlers or domain logic.
"""

from __future__ import annotations

import asyncio
import fcntl
import hmac
import json
import logging
import os
import re
import sqlite3
import stat
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Protocol
from uuid import UUID

import psycopg
import simplejson
from causivern_agent.byok import (
    ByokSettingsService,
    EncryptedCredentialVault,
    FileCredentialStore,
    load_master_key_from_env,
)
from causivern_agent.investigation import InvestigationResult, investigate
from causivern_agent.model_pool import ModelPool, PoolAccount, pool_config_from_env
from causivern_agent.orchestrator import (
    CheckpointBusyError,
    CheckpointStore,
    FileCheckpointStore,
    OrchestrationError,
    pending_result,
    run_resumable_investigation,
)
from causivern_agent.pg_connection import PostgresConnection
from causivern_agent.postgres import (
    PostgresCheckpointStore,
    PostgresCredentialStore,
)
from causivern_agent.quota_store import PostgresQuotaStore, SqliteQuotaStore
from causivern_agent.redaction import is_sensitive_field, redact
from causivern_agent.render import render_markdown
from causivern_agent.review import ReviewError, ReviewStore, RunRecord
from causivern_connectors.bundles import MAX_BUNDLE_BYTES, BundleAdapter, BundleError
from causivern_connectors.normalize import normalize_upload
from causivern_contracts.models import (
    ApprovalPackage,
    Incident,
    ReviewRecord,
    ReviewRequest,
    Run,
    RunEvent,
    RunState,
    RunTrace,
    StartRunRequest,
)
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Receive, Scope, Send

from .accounts import (
    ACCOUNTS_SCHEMA,
    SESSION_PREFIX,
    Accounts,
    create_accounts_router,
    is_account,
)
from .settings_api import create_settings_router, install_safe_validation_handler
from .storage import decode_run, encode_run

_WORKSPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

# Only one investigation per incident may be running or waiting for a decision.
_OPEN_STATES = ("investigating", "awaiting_review")
MAX_BACKGROUND_RUNS = 2
LOCAL_WORKSPACE = "local"

_SCHEMA = (
    """
CREATE TABLE IF NOT EXISTS mw_incidents (
    workspace_id TEXT NOT NULL,
    id TEXT NOT NULL,
    digest TEXT NOT NULL,
    bundle BLOB NOT NULL,
    incident TEXT NOT NULL,
    PRIMARY KEY (workspace_id, id)
);
CREATE TABLE IF NOT EXISTS mw_runs (
    workspace_id TEXT NOT NULL,
    id TEXT NOT NULL,
    incident_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL,
    document TEXT NOT NULL,
    PRIMARY KEY (workspace_id, id)
);
CREATE INDEX IF NOT EXISTS idx_mw_runs_ws_incident
    ON mw_runs (workspace_id, incident_id);
CREATE TABLE IF NOT EXISTS mw_start_keys (
    workspace_id TEXT NOT NULL,
    incident_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    run_id TEXT NOT NULL,
    PRIMARY KEY (workspace_id, incident_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS mw_active_runs (
    workspace_id TEXT NOT NULL,
    incident_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    PRIMARY KEY (workspace_id, incident_id)
);
"""
    + ACCOUNTS_SCHEMA
)


class StoreConflictError(RuntimeError):
    """Raised when a concurrent or conflicting mutation is rejected."""


class StoreNotFoundError(RuntimeError):
    """Raised when a record does not exist within the caller's workspace."""


class StoreBackend(Protocol):
    def fingerprint(self, data: bytes) -> str: ...

    def put_incident(
        self,
        workspace_id: str,
        incident_id: UUID,
        digest: str,
        bundle: bytes,
        incident_json: str,
    ) -> tuple[bool, str, bytes, str]: ...

    def get_incident(
        self, workspace_id: str, incident_id: UUID
    ) -> tuple[str, bytes, str] | None: ...

    def list_incidents(
        self, workspace_id: str, *, limit: int = 100, offset: int = 0
    ) -> list[str]: ...

    def incident_exists(self, workspace_id: str, incident_id: UUID) -> bool: ...

    def run_for_key(
        self, workspace_id: str, incident_id: UUID, key: UUID
    ) -> RunRecord | None: ...

    def awaiting_review(self, workspace_id: str, incident_id: UUID) -> bool: ...

    def create_run_atomic(
        self,
        workspace_id: str,
        incident_id: UUID,
        idempotency_key: UUID,
        run_id: UUID,
        document: str,
        state: str,
    ) -> tuple[bool, RunRecord]: ...

    def get_run(
        self, workspace_id: str, run_id: UUID
    ) -> tuple[int, RunRecord] | None: ...

    def list_runs(
        self, workspace_id: str, incident_id: UUID, *, limit: int = 50
    ) -> list[RunRecord]: ...

    def update_run_cas(
        self,
        workspace_id: str,
        run_id: UUID,
        expected_version: int,
        new_state: str,
        document: str,
    ) -> bool: ...


def _check_owner_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    for ancestor in (path.parent.absolute(), *path.parent.absolute().parents):
        if ancestor.is_symlink():
            raise OSError("database directory must be symlink-free")
        mode = ancestor.stat()
        if mode.st_mode & 0o022 and not mode.st_mode & stat.S_ISVTX:
            raise OSError("database directory must be protected")
    parent = path.parent.stat()
    if parent.st_uid != os.getuid() or parent.st_mode & 0o022:
        raise OSError("database parent must be owner-controlled")


def _ensure_owner_only_path(path: Path) -> bytes:
    _check_owner_parent(path)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        mode = os.fstat(fd)
        if (
            not stat.S_ISREG(mode.st_mode)
            or mode.st_uid != os.getuid()
            or mode.st_mode & 0o077
        ):
            raise OSError("database path must be owner-only")
    finally:
        os.close(fd)
    key_path = path.with_name(path.name + ".key")
    if not key_path.exists():
        fd, temporary = tempfile.mkstemp(prefix=".fingerprint-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as key_file:
                key_file.write(os.urandom(32))
                key_file.flush()
                os.fsync(key_file.fileno())
            try:
                os.link(temporary, key_path)
            except FileExistsError:
                pass
        finally:
            os.unlink(temporary)
    key_fd = os.open(key_path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(key_fd, "rb") as key_file:
        mode = os.fstat(key_file.fileno())
        if (
            not stat.S_ISREG(mode.st_mode)
            or mode.st_uid != os.getuid()
            or mode.st_mode & 0o077
        ):
            raise OSError("database fingerprint key must be owner-only")
        key = key_file.read(33)
        if len(key) != 32:
            raise OSError("invalid database fingerprint key")
        return key


class _ScopedSizeLimit:
    """Bound HTTP write bodies before decoding."""

    def __init__(self, app: ASGIApp, limit_bytes: int = MAX_BUNDLE_BYTES) -> None:
        self.app = app
        self.limit_bytes = limit_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return
        limit = (
            4096
            if scope["method"] == "POST"
            and re.fullmatch(r"/incidents/[^/]+/runs", scope["path"])
            else self.limit_bytes
        )
        declared = Request(scope).headers.get("content-length")
        if declared is not None and (not declared.isdigit() or len(declared) > 10):
            await JSONResponse(
                {"detail": "invalid content-length"},
                status_code=400,
                headers={"Cache-Control": "no-store"},
            )(scope, receive, send)
            return
        if declared is not None and int(declared) > limit:
            await JSONResponse(
                {"detail": "request exceeds the size limit"},
                status_code=413,
                headers={"Cache-Control": "no-store"},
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
            if received > limit:
                await JSONResponse(
                    {"detail": "request exceeds the size limit"},
                    status_code=413,
                    headers={"Cache-Control": "no-store"},
                )(scope, receive, send)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        pending = True

        async def replay() -> Any:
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


class RelationalWorkspaceStore:
    """Relational workspace store with isolation and CAS updates."""

    _db: sqlite3.Connection | PostgresConnection
    _lock: Any
    _fingerprint_key: bytes

    def fingerprint(self, data: bytes) -> str:
        return hmac.digest(self._fingerprint_key, data, "sha256").hex()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _begin_immediate(self) -> None:
        self._db.execute("BEGIN IMMEDIATE")

    def put_incident(
        self,
        workspace_id: str,
        incident_id: UUID,
        digest: str,
        bundle: bytes,
        incident_json: str,
    ) -> tuple[bool, str, bytes, str]:
        with self._lock:
            self._begin_immediate()
            try:
                row = self._db.execute(
                    "SELECT digest, bundle, incident FROM mw_incidents "
                    "WHERE workspace_id = ? AND id = ?",
                    (workspace_id, str(incident_id)),
                ).fetchone()
                if row is not None:
                    self._db.execute("COMMIT")
                    return False, row[0], bytes(row[1]), row[2]
                self._db.execute(
                    "INSERT INTO mw_incidents (workspace_id, id, digest, bundle, incident) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (workspace_id, str(incident_id), digest, bundle, incident_json),
                )
                self._db.execute("COMMIT")
                return True, digest, bundle, incident_json
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def get_incident(
        self, workspace_id: str, incident_id: UUID
    ) -> tuple[str, bytes, str] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT digest, bundle, incident FROM mw_incidents "
                "WHERE workspace_id = ? AND id = ?",
                (workspace_id, str(incident_id)),
            ).fetchone()
            return (row[0], bytes(row[1]), row[2]) if row else None

    def list_incidents(
        self, workspace_id: str, *, limit: int = 100, offset: int = 0
    ) -> list[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT incident FROM mw_incidents WHERE workspace_id = ? "
                "ORDER BY rowid DESC LIMIT ? OFFSET ?",
                (workspace_id, limit, offset),
            ).fetchall()
            return [row[0] for row in rows]

    def incident_exists(self, workspace_id: str, incident_id: UUID) -> bool:
        with self._lock:
            return (
                self._db.execute(
                    "SELECT 1 FROM mw_incidents WHERE workspace_id = ? AND id = ?",
                    (workspace_id, str(incident_id)),
                ).fetchone()
                is not None
            )

    def run_for_key(
        self, workspace_id: str, incident_id: UUID, key: UUID
    ) -> RunRecord | None:
        with self._lock:
            row = self._db.execute(
                "SELECT r.document FROM mw_start_keys k JOIN mw_runs r ON r.workspace_id = k.workspace_id AND r.id = k.run_id WHERE k.workspace_id = ? AND k.incident_id = ? AND k.idempotency_key = ?",
                (workspace_id, str(incident_id), str(key)),
            ).fetchone()
            return decode_run(row[0]) if row else None

    def awaiting_review(self, workspace_id: str, incident_id: UUID) -> bool:
        with self._lock:
            row = self._db.execute(
                "SELECT r.state FROM mw_active_runs a "
                "JOIN mw_runs r ON r.workspace_id = a.workspace_id AND r.id = a.run_id "
                "WHERE a.workspace_id = ? AND a.incident_id = ?",
                (workspace_id, str(incident_id)),
            ).fetchone()
            return row is not None and row[0] in _OPEN_STATES

    def create_run_atomic(
        self,
        workspace_id: str,
        incident_id: UUID,
        idempotency_key: UUID,
        run_id: UUID,
        document: str,
        state: str,
    ) -> tuple[bool, RunRecord]:
        with self._lock:
            self._begin_immediate()
            try:
                exists = self._db.execute(
                    "SELECT 1 FROM mw_incidents WHERE workspace_id = ? AND id = ?",
                    (workspace_id, str(incident_id)),
                ).fetchone()
                if exists is None:
                    raise StoreNotFoundError("incident not found")
                prior = self._db.execute(
                    "SELECT r.document FROM mw_start_keys k "
                    "JOIN mw_runs r ON r.workspace_id = k.workspace_id AND r.id = k.run_id "
                    "WHERE k.workspace_id = ? AND k.incident_id = ? AND k.idempotency_key = ?",
                    (workspace_id, str(incident_id), str(idempotency_key)),
                ).fetchone()
                if prior is not None:
                    self._db.execute("COMMIT")
                    return False, decode_run(prior[0])
                active = self._db.execute(
                    "SELECT r.state FROM mw_active_runs a "
                    "JOIN mw_runs r ON r.workspace_id = a.workspace_id AND r.id = a.run_id "
                    "WHERE a.workspace_id = ? AND a.incident_id = ?",
                    (workspace_id, str(incident_id)),
                ).fetchone()
                if active is not None and active[0] in _OPEN_STATES:
                    raise StoreConflictError(
                        "an investigation for this incident is running or awaiting review"
                    )
                self._db.execute(
                    "INSERT INTO mw_runs (workspace_id, id, incident_id, version, state, document) "
                    "VALUES (?, ?, ?, 1, ?, ?)",
                    (workspace_id, str(run_id), str(incident_id), state, document),
                )
                self._db.execute(
                    "INSERT INTO mw_start_keys (workspace_id, incident_id, idempotency_key, run_id) "
                    "VALUES (?, ?, ?, ?)",
                    (workspace_id, str(incident_id), str(idempotency_key), str(run_id)),
                )
                self._db.execute(
                    "INSERT INTO mw_active_runs (workspace_id, incident_id, run_id) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(workspace_id, incident_id) DO UPDATE SET run_id = excluded.run_id",
                    (workspace_id, str(incident_id), str(run_id)),
                )
                self._db.execute("COMMIT")
                return True, decode_run(document)
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def get_run(self, workspace_id: str, run_id: UUID) -> tuple[int, RunRecord] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT version, document FROM mw_runs WHERE workspace_id = ? AND id = ?",
                (workspace_id, str(run_id)),
            ).fetchone()
            return (int(row[0]), decode_run(row[1])) if row else None

    def list_runs(
        self, workspace_id: str, incident_id: UUID, *, limit: int = 50
    ) -> list[RunRecord]:
        with self._lock:
            rows = self._db.execute(
                "SELECT document FROM mw_runs WHERE workspace_id = ? AND incident_id = ? "
                "ORDER BY rowid DESC LIMIT ?",
                (workspace_id, str(incident_id), limit),
            ).fetchall()
            return [decode_run(row[0]) for row in rows]

    def update_run_cas(
        self,
        workspace_id: str,
        run_id: UUID,
        expected_version: int,
        new_state: str,
        document: str,
    ) -> bool:
        with self._lock:
            self._begin_immediate()
            try:
                cursor = self._db.execute(
                    "UPDATE mw_runs SET version = version + 1, state = ?, document = ? "
                    "WHERE workspace_id = ? AND id = ? AND version = ?",
                    (new_state, document, workspace_id, str(run_id), expected_version),
                )
                updated = cursor.rowcount == 1
                self._db.execute("COMMIT")
                return updated
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise


class SqliteWorkspaceStore(RelationalWorkspaceStore):
    def __init__(self, path: Path) -> None:
        self._lock = threading.RLock()
        _check_owner_parent(path)
        lock_path = path.with_name(path.name + ".startup.lock")
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            mode = os.fstat(lock_fd)
            if (
                not stat.S_ISREG(mode.st_mode)
                or mode.st_uid != os.getuid()
                or mode.st_mode & 0o077
            ):
                raise OSError("database startup lock must be owner-only")
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            self._fingerprint_key = _ensure_owner_only_path(path)
            self._db = sqlite3.connect(
                path,
                timeout=5.0,
                isolation_level=None,
                check_same_thread=False,
            )
            self._db.execute("PRAGMA busy_timeout=5000")
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            self._db.execute("PRAGMA busy_timeout=5000")
            self._db.executescript(_SCHEMA)
        finally:
            os.close(lock_fd)

    def import_single_tenant(self, workspace_id: str) -> int:
        """Copy history written by the older single-token API into one workspace.

        Both APIs share this file, the fingerprint key and the run document format. The
        old tables are only read, and rows already imported or since changed are kept,
        so running this at every start is safe. Returns the number of new incidents.
        """
        with self._lock:
            found = self._db.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name IN "
                "('incidents', 'runs', 'start_keys', 'active_runs')"
            ).fetchone()[0]
            if found != 4:
                return 0
            self._db.execute("BEGIN IMMEDIATE")
            try:
                imported = self._db.execute(
                    "INSERT OR IGNORE INTO mw_incidents "
                    "(workspace_id, id, digest, bundle, incident) "
                    "SELECT ?, id, digest, bundle, incident FROM incidents ORDER BY rowid",
                    (workspace_id,),
                ).rowcount
                self._db.execute(
                    "INSERT OR IGNORE INTO mw_runs "
                    "(workspace_id, id, incident_id, state, document) "
                    "SELECT ?, id, incident_id, json_extract(document, '$.state'), document "
                    "FROM runs ORDER BY rowid",
                    (workspace_id,),
                )
                self._db.execute(
                    "INSERT OR IGNORE INTO mw_start_keys "
                    "(workspace_id, incident_id, idempotency_key, run_id) "
                    "SELECT ?, incident_id, idempotency_key, run_id FROM start_keys",
                    (workspace_id,),
                )
                self._db.execute(
                    "INSERT OR IGNORE INTO mw_active_runs "
                    "(workspace_id, incident_id, run_id) "
                    "SELECT ?, incident_id, run_id FROM active_runs",
                    (workspace_id,),
                )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            return int(imported)


class PostgresWorkspaceStore(RelationalWorkspaceStore):
    def ready(self) -> None:
        with self._lock:
            self._db.execute("SELECT 1")

    def __init__(self, dsn: str, fingerprint_key: bytes) -> None:
        self._lock = threading.RLock()
        self._fingerprint_key = fingerprint_key
        schema = _SCHEMA.replace(" BLOB ", " BYTEA ").replace(
            "    workspace_id TEXT NOT NULL,\n    id TEXT NOT NULL,",
            "    ordinal BIGINT GENERATED BY DEFAULT AS IDENTITY,\n    workspace_id TEXT NOT NULL,\n    id TEXT NOT NULL,",
        )
        self._db = PostgresConnection(dsn, schema, 8701)


@dataclass(frozen=True)
class Principal:
    """Authenticated caller identity with separate workspace scope and actor ID."""

    workspace_id: str
    actor_id: str


class WorkspaceAuthenticator:
    """Constant-time bearer authenticator mapping tokens to workspace/actor identities."""

    def __init__(
        self,
        tokens_by_workspace: dict[str, str] | None = None,
        *,
        principals: list[dict[str, str]] | None = None,
    ) -> None:
        entries: list[tuple[bytes, Principal]] = []
        if principals is not None:
            if not principals:
                raise ValueError("at least one principal is required")
            for item in principals:
                if not isinstance(item, dict):
                    raise TypeError("each principal must be an object")
                ws = item.get("workspace_id", "")
                actor = item.get("actor_id", "")
                token = item.get("token", "")
                if (
                    not isinstance(ws, str)
                    or not _WORKSPACE_RE.fullmatch(ws)
                    or ".." in ws
                ):
                    raise ValueError("invalid workspace identifier")
                if (
                    not isinstance(actor, str)
                    or not _WORKSPACE_RE.fullmatch(actor)
                    or ".." in actor
                    or redact(actor) != actor
                ):
                    raise ValueError("invalid actor identifier")
                if not isinstance(token, str) or len(token) < 12 or not token.isascii():
                    raise ValueError(
                        "principal token must be at least 12 ASCII characters"
                    )
                entries.append((token.encode("ascii"), Principal(ws, actor)))
        else:
            if not tokens_by_workspace:
                raise ValueError("at least one workspace token is required")
            for workspace_id, token in tokens_by_workspace.items():
                if not _WORKSPACE_RE.fullmatch(workspace_id) or ".." in workspace_id:
                    raise ValueError("invalid workspace identifier")
                if not isinstance(token, str) or len(token) < 12 or not token.isascii():
                    raise ValueError(
                        "workspace token must be at least 12 ASCII characters"
                    )
                entries.append(
                    (token.encode("ascii"), Principal(workspace_id, workspace_id))
                )
        if len({t for t, _ in entries}) != len(entries):
            raise ValueError("workspace tokens must be distinct")
        self._entries = tuple(entries)

    @classmethod
    def from_principals(
        cls, principals: list[dict[str, str]]
    ) -> WorkspaceAuthenticator:
        return cls(principals=principals)

    @classmethod
    def from_env(
        cls,
        env_var: str = "CAUSIVERN_WORKSPACE_TOKENS",
        *,
        principals_env_var: str = "CAUSIVERN_PRINCIPALS",
    ) -> WorkspaceAuthenticator:
        raw_principals = os.environ.get(principals_env_var, "")
        if raw_principals:
            parsed = json.loads(raw_principals)
            if not isinstance(parsed, list):
                raise TypeError(f"{principals_env_var} must be a JSON array")
            return cls(principals=parsed)
        raw = os.environ.get(env_var, "")
        if not raw:
            raise ValueError(f"{env_var} is not configured")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError(f"{env_var} must be a JSON object")
        return cls(data)

    def authenticate_principal(self, authorization: str | None) -> Principal:
        parts = (authorization or "").split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(401, "missing or invalid token")
        candidate = parts[1].encode("utf-8")
        matched: Principal | None = None
        # Compare every entry without early return to avoid token timing leaks.
        for token_bytes, principal in self._entries:
            if hmac.compare_digest(candidate, token_bytes):
                matched = principal
        if matched is None:
            raise HTTPException(401, "missing or invalid token")
        return matched

    def authenticate(self, authorization: str | None) -> str:
        return self.authenticate_principal(authorization).workspace_id


def _safe_id(value: str, store: StoreBackend) -> str:
    safe = redact(value)
    return value if safe == value else "redacted-" + store.fingerprint(value.encode())


def _sanitize_value(value: Any, store: StoreBackend) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_sanitize_value(item, store) for item in value]
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            safe_key = _safe_id(key, store)
            if safe_key in result:
                raise BundleError("sanitized field collision")
            result[safe_key] = (
                "[REDACTED]"
                if is_sensitive_field(key)
                else _sanitize_value(item, store)
            )
        return result
    return value


def _sanitized_bundle(body: bytes, store: StoreBackend) -> bytes:
    data = json.loads(body, parse_float=Decimal)
    data["bundle_id"] = _safe_id(data["bundle_id"], store)
    for signal in data["signals"]:
        signal["source_id"] = _safe_id(signal["source_id"], store)
        signal["component"] = _safe_id(signal["component"], store)
        signal["summary"] = redact(signal["summary"])
    if data.get("impact") is not None:
        data["impact"]["summary"] = redact(data["impact"]["summary"])
    if data.get("sla") is not None:
        data["sla"]["name"] = _safe_id(data["sla"]["name"], store)
    for record in data.get("records", []):
        record["source_id"] = _safe_id(record["source_id"], store)
        record["component"] = _safe_id(record["component"], store)
        if record.get("source_locator") is not None:
            record["source_locator"] = _safe_id(record["source_locator"], store)
        record["content"] = _sanitize_value(record["content"], store)
    return simplejson.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _canonical_digest(body: bytes, store: StoreBackend) -> str:
    canonical = simplejson.dumps(
        json.loads(body, parse_float=Decimal),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return store.fingerprint(canonical.encode("utf-8"))


def create_scoped_app(
    store: StoreBackend,
    authenticator: WorkspaceAuthenticator,
    *,
    byok_service: ByokSettingsService | None = None,
    checkpoints: CheckpointStore | None = None,
    free_pool: ModelPool | None = None,
) -> FastAPI:
    """Build a workspace-scoped FastAPI application safe for multi-worker use."""
    app = FastAPI(
        title="Causivern Scoped API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(_ScopedSizeLimit)
    install_safe_validation_handler(app)

    @app.middleware("http")
    async def _no_store_headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        if request.url.path != "/health":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(psycopg.Error)
    @app.exception_handler(sqlite3.Error)
    @app.exception_handler(OSError)
    async def _storage_error(_: Request, _exc: Exception) -> JSONResponse:
        logging.getLogger(__name__).warning(
            "storage operation failed (%s)", type(_exc).__name__
        )
        return JSONResponse(
            {"detail": "local storage unavailable"},
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )

    accounts = Accounts(store) if isinstance(store, RelationalWorkspaceStore) else None

    def principal_for(authorization: str | None) -> Principal:
        """An operator token, or the session of a signed-in account."""
        scheme, _, token = (authorization or "").partition(" ")
        if accounts and scheme.lower() == "bearer" and token.startswith(SESSION_PREFIX):
            account = accounts.account_for(token)
            if account is None:
                raise HTTPException(401, "missing or invalid token")
            return Principal(account, account)
        return authenticator.authenticate_principal(authorization)

    def require_workspace(
        authorization: Annotated[str | None, Header()] = None,
    ) -> str:
        return principal_for(authorization).workspace_id

    def require_operator(
        authorization: Annotated[str | None, Header()] = None,
    ) -> str:
        workspace_id = principal_for(authorization).workspace_id
        if is_account(workspace_id):
            raise HTTPException(403, "only the operator may do this")
        return workspace_id

    if accounts is not None:
        app.include_router(create_accounts_router(accounts, require_operator))
    if byok_service is not None:
        app.include_router(create_settings_router(byok_service, require_operator))

    def _now() -> datetime:
        return datetime.now(UTC)

    def pool_for(workspace_id: str) -> ModelPool | None:
        """The workspace's own provider keys first, then the operator's free pool."""
        own = byok_service.durable_pool_for(workspace_id) if byok_service else None
        return own or free_pool

    progress: dict[UUID, tuple[RunEvent, ...]] = {}
    working: set[tuple[UUID, int]] = set()
    working_lock = threading.Lock()
    executor = ThreadPoolExecutor(
        max_workers=MAX_BACKGROUND_RUNS, thread_name_prefix="investigation"
    )
    app.router.on_shutdown.append(lambda: executor.shutdown(wait=False))

    def finish_in_background(workspace_id: str, run_id: UUID) -> None:
        """Run or resume a stored `investigating` run and save its result.

        The checkpoint claim allows one worker per run. A run left behind by a stopped
        process resumes from its last committed step.
        """
        found = store.get_run(workspace_id, run_id)
        if found is None or found[1].state != RunState.INVESTIGATING:
            return
        version, record = found
        package = record.result.package
        stored = store.get_incident(workspace_id, package.incident.id)
        if stored is None or checkpoints is None:
            return

        def report(events: tuple[RunEvent, ...]) -> None:
            progress[run_id] = events

        try:
            result, _ = asyncio.run(
                run_resumable_investigation(
                    BundleAdapter.from_json(stored[1]),
                    redact,
                    run_id=run_id,
                    revision=package.run.revision,
                    checkpoints=checkpoints,
                    model_pool=pool_for(workspace_id),
                    data_kind="redacted",
                    clock=_now,
                    on_events=report,
                )
            )
            finished = RunRecord(result=result)
        except CheckpointBusyError:
            return
        except Exception as exc:  # noqa: BLE001 - a run must never stay stuck
            logging.getLogger(__name__).warning(
                "background investigation failed (%s)", type(exc).__name__
            )
            finished = RunRecord(result=record.result, state=RunState.FAILED)
        store.update_run_cas(
            workspace_id, run_id, version, finished.state, encode_run(finished)
        )

    def ensure_running(workspace_id: str, record: RunRecord) -> None:
        """Start the run here unless this process already works on it."""
        key = (record.run_id, record.result.package.run.revision)
        if record.state != RunState.INVESTIGATING or checkpoints is None:
            return
        with working_lock:
            if key in working:
                return
            working.add(key)

        def work() -> None:
            try:
                finish_in_background(workspace_id, record.run_id)
            finally:
                progress.pop(record.run_id, None)
                with working_lock:
                    working.discard(key)

        executor.submit(work)

    @app.head("/health", include_in_schema=False)  # uptime monitors ask with HEAD
    @app.get("/health")
    def health() -> dict[str, str]:
        if isinstance(store, PostgresWorkspaceStore):
            store.ready()
        return {"status": "ok"}

    @app.get("/openapi.json", include_in_schema=False)
    def openapi_schema(
        _workspace_id: str = Depends(require_workspace),
    ) -> dict[str, Any]:
        return app.openapi()

    @app.post("/incidents", status_code=201, response_model=Incident)
    async def create_incident(
        request: Request,
        response: Response,
        workspace_id: str = Depends(require_workspace),
    ) -> Incident:
        response.headers["Cache-Control"] = "no-store"
        body = await request.body()
        if len(body) > MAX_BUNDLE_BYTES:
            raise HTTPException(413, "request exceeds the size limit")

        def ingest() -> Incident:
            try:
                bundle = normalize_upload(body)
                BundleAdapter.from_json(bundle)
                safe_bundle = _sanitized_bundle(bundle, store)
                adapter = BundleAdapter.from_json(safe_bundle)
            except BundleError as exc:
                raise HTTPException(422, str(exc)) from None
            incident = adapter.project_incident(redact)
            digest = _canonical_digest(bundle, store)
            if accounts and not store.incident_exists(workspace_id, incident.id):
                accounts.check_space(workspace_id, len(safe_bundle))
            created, stored_digest, _, stored_json = store.put_incident(
                workspace_id,
                incident.id,
                digest,
                safe_bundle,
                incident.model_dump_json(),
            )
            if not created:
                if stored_digest != digest:
                    raise HTTPException(
                        409, "bundle id was reused with different contents"
                    )
                response.status_code = 200
            return Incident.model_validate_json(stored_json)

        return await run_in_threadpool(ingest)

    @app.get("/incidents", response_model=list[Incident])
    def list_incidents(
        response: Response,
        workspace_id: str = Depends(require_workspace),
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
        offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    ) -> list[Incident]:
        response.headers["Cache-Control"] = "no-store"
        return [
            Incident.model_validate_json(raw)
            for raw in store.list_incidents(workspace_id, limit=limit, offset=offset)
        ]

    @app.post("/incidents/{incident_id}/runs", status_code=202, response_model=Run)
    async def start_run(
        incident_id: UUID,
        body: StartRunRequest,
        response: Response,
        workspace_id: str = Depends(require_workspace),
        prefer: Annotated[str | None, Header(max_length=200)] = None,
    ) -> Run:
        response.headers["Cache-Control"] = "no-store"
        prior = await run_in_threadpool(
            store.run_for_key, workspace_id, incident_id, body.idempotency_key
        )
        if prior is not None:
            response.status_code = 200
            return prior.run()
        stored = await run_in_threadpool(store.get_incident, workspace_id, incident_id)
        if stored is None:
            raise HTTPException(404, "incident not found")
        if await run_in_threadpool(store.awaiting_review, workspace_id, incident_id):
            # Re-check idempotency key after observing awaiting_review to avoid racing
            # a concurrent worker that just committed the same start request.
            replay = await run_in_threadpool(
                store.run_for_key, workspace_id, incident_id, body.idempotency_key
            )
            if replay is not None:
                response.status_code = 200
                return replay.run()
            raise HTTPException(
                409,
                "an investigation for this incident is running or awaiting review",
            )
        if accounts is not None:
            await run_in_threadpool(accounts.spend_run, workspace_id)
        adapter = BundleAdapter.from_json(stored[1])
        # Stable, scoped identity survives a crash between checkpoint and Run commit.
        run_id = UUID(
            store.fingerprint(
                f"{workspace_id}:{incident_id}:{body.idempotency_key}".encode()
            )[:32]
        )
        # RFC 7240: the caller may ask for the run to continue after the response.
        if checkpoints is not None and "respond-async" in (prefer or "").lower():
            pending = RunRecord(
                result=pending_result(adapter, redact, run_id=run_id, now=_now()),
                state=RunState.INVESTIGATING,
            )
            try:
                created, saved = await run_in_threadpool(
                    store.create_run_atomic,
                    workspace_id,
                    incident_id,
                    body.idempotency_key,
                    run_id,
                    encode_run(pending),
                    pending.state,
                )
            except StoreNotFoundError:
                raise HTTPException(404, "incident not found") from None
            except StoreConflictError as exc:
                raise HTTPException(409, str(exc)) from None
            ensure_running(workspace_id, saved)
            response.headers["Preference-Applied"] = "respond-async"
            if not created:
                response.status_code = 200
            return saved.run()
        if checkpoints is not None:
            try:
                result, _ = await run_in_threadpool(
                    lambda: asyncio.run(
                        run_resumable_investigation(
                            adapter,
                            redact,
                            run_id=run_id,
                            checkpoints=checkpoints,
                            model_pool=pool_for(workspace_id),
                            data_kind="redacted",
                            clock=_now,
                        )
                    )
                )
            except CheckpointBusyError:
                replay = await run_in_threadpool(
                    store.run_for_key, workspace_id, incident_id, body.idempotency_key
                )
                if replay is not None:
                    response.status_code = 200
                    return replay.run()
                raise HTTPException(
                    409,
                    "investigation is in progress; retry with the same idempotency key",
                    headers={"Retry-After": "1", "Cache-Control": "no-store"},
                ) from None
            except OrchestrationError:
                raise HTTPException(
                    503,
                    "checkpoint storage unavailable",
                    headers={"Cache-Control": "no-store"},
                ) from None
        else:
            result = await run_in_threadpool(
                investigate, adapter, redact, run_id=run_id, clock=_now
            )
        record = RunRecord(result=result)
        try:
            created, saved = await run_in_threadpool(
                store.create_run_atomic,
                workspace_id,
                incident_id,
                body.idempotency_key,
                run_id,
                encode_run(record),
                record.state,
            )
        except StoreNotFoundError:
            raise HTTPException(404, "incident not found") from None
        except StoreConflictError as exc:
            raise HTTPException(409, str(exc)) from None
        if not created:
            response.status_code = 200
        return saved.run()

    @app.get("/incidents/{incident_id}/runs", response_model=list[Run])
    def list_runs(
        incident_id: UUID,
        response: Response,
        workspace_id: str = Depends(require_workspace),
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[Run]:
        response.headers["Cache-Control"] = "no-store"
        if not store.incident_exists(workspace_id, incident_id):
            raise HTTPException(404, "incident not found")
        records = store.list_runs(workspace_id, incident_id, limit=limit)
        for record in records:
            ensure_running(workspace_id, record)
        return [record.run() for record in records]

    @app.get("/runs/{run_id}", response_model=Run)
    def get_run(
        run_id: UUID,
        response: Response,
        workspace_id: str = Depends(require_workspace),
    ) -> Run:
        response.headers["Cache-Control"] = "no-store"
        found = store.get_run(workspace_id, run_id)
        if found is None:
            raise HTTPException(404, "run not found")
        ensure_running(workspace_id, found[1])
        return found[1].run()

    def result_for(record: RunRecord, revision: int | None) -> InvestigationResult:
        result = record.result if revision is None else record.result_for(revision)
        if result is None:
            raise HTTPException(404, "revision not found")
        return result

    def package_for(record: RunRecord, revision: int | None) -> ApprovalPackage:
        package = record.package_for(revision)
        if package is None:
            raise HTTPException(404, "revision not found")
        return package

    @app.get("/runs/{run_id}/trace", response_model=RunTrace)
    def get_trace(
        run_id: UUID,
        workspace_id: str = Depends(require_workspace),
        revision: Annotated[int | None, Query(ge=1)] = None,
    ) -> RunTrace:
        found = store.get_run(workspace_id, run_id)
        if found is None:
            raise HTTPException(404, "run not found")
        record = found[1]
        result = result_for(record, revision)
        return (
            result.trace.model_copy(update={"run": record.run()})
            if result is record.result
            else result.trace
        )

    @app.get("/runs/{run_id}/events", response_model=list[RunEvent])
    def get_events(
        run_id: UUID,
        workspace_id: str = Depends(require_workspace),
        after: Annotated[int, Query(ge=0)] = 0,
    ) -> list[RunEvent]:
        found = store.get_run(workspace_id, run_id)
        if found is None:
            raise HTTPException(404, "run not found")
        record = found[1]
        ensure_running(workspace_id, record)
        live = (
            progress.get(run_id, ()) if record.state == RunState.INVESTIGATING else ()
        )
        if record.state == RunState.INVESTIGATING and not live and checkpoints:
            # Another worker owns the run: show its last committed step.
            saved = checkpoints.load(run_id, record.result.package.run.revision)
            live = saved.events if saved else ()
        return [
            event
            for events in (
                *(result.trace.events for result in (*record.history, record.result)),
                live,
            )
            for event in events
            if event.sequence > after
        ]

    @app.get("/runs/{run_id}/package", response_model=ApprovalPackage)
    def get_package(
        run_id: UUID,
        response: Response,
        workspace_id: str = Depends(require_workspace),
        revision: Annotated[int | None, Query(ge=1)] = None,
    ) -> ApprovalPackage:
        response.headers["Cache-Control"] = "no-store"
        found = store.get_run(workspace_id, run_id)
        if found is None:
            raise HTTPException(404, "run not found")
        if found[1].state == RunState.INVESTIGATING and revision is None:
            raise HTTPException(409, "the investigation is still running")
        return package_for(found[1], revision)

    class MarkdownResponse(PlainTextResponse):
        media_type = "text/markdown"

    @app.get("/runs/{run_id}/package.md", response_class=MarkdownResponse)
    def get_package_md(
        run_id: UUID,
        workspace_id: str = Depends(require_workspace),
        revision: Annotated[int | None, Query(ge=1)] = None,
    ) -> PlainTextResponse:
        found = store.get_run(workspace_id, run_id)
        if found is None:
            raise HTTPException(404, "run not found")
        return PlainTextResponse(
            render_markdown(package_for(found[1], revision)),
            media_type="text/markdown",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/runs/{run_id}/review", status_code=201, response_model=ReviewRecord)
    async def review_run(
        run_id: UUID,
        request: Request,
        response: Response,
        authorization: Annotated[str | None, Header()] = None,
    ) -> ReviewRecord:
        principal = await run_in_threadpool(principal_for, authorization)
        workspace_id = principal.workspace_id
        actor_id = principal.actor_id
        response.headers["Cache-Control"] = "no-store"
        try:
            payload = await request.json()
            body = ReviewRequest.model_validate(payload)
        except (ValueError, ValidationError):
            raise HTTPException(422, "invalid request") from None
        if body.feedback is not None and redact(body.feedback) != body.feedback:
            raise HTTPException(422, "remove sensitive data from review feedback")

        def _apply_review() -> ReviewRecord:
            found = store.get_run(workspace_id, run_id)
            if found is None:
                raise HTTPException(404, "run not found")
            version, current = found

            def rerun(
                revision: int, incident_id: UUID, sequence_start: int
            ) -> InvestigationResult:
                inc = store.get_incident(workspace_id, incident_id)
                if inc is None:
                    raise ReviewError(404, "incident not found")
                if accounts is not None:
                    try:
                        accounts.spend_run(workspace_id)
                    except HTTPException as exc:
                        raise ReviewError(exc.status_code, str(exc.detail)) from None
                if checkpoints is not None:
                    result, _ = asyncio.run(
                        run_resumable_investigation(
                            BundleAdapter.from_json(inc[1]),
                            redact,
                            run_id=run_id,
                            revision=revision,
                            checkpoints=checkpoints,
                            model_pool=pool_for(workspace_id),
                            data_kind="redacted",
                            clock=_now,
                            sequence_start=sequence_start,
                            feedback=body.feedback,
                        )
                    )
                    return result
                return investigate(
                    BundleAdapter.from_json(inc[1]),
                    redact,
                    run_id=run_id,
                    revision=revision,
                    clock=_now,
                    sequence_start=sequence_start,
                    feedback=body.feedback,
                )

            staged = ReviewStore()
            staged.add(decode_run(encode_run(current)))
            try:
                review = staged.decide(run_id, body, actor_id, _now(), rerun)
            except ReviewError as exc:
                raise HTTPException(exc.status, exc.message) from None
            updated = staged.get(run_id)
            if not store.update_run_cas(
                workspace_id, run_id, version, updated.state, encode_run(updated)
            ):
                # Another worker committed concurrently; preserve idempotency replay if exact.
                latest = store.get_run(workspace_id, run_id)
                if latest is not None and body.idempotency_key in latest[1].keys:
                    prior = latest[1].keys[body.idempotency_key]
                    if prior.request == body and prior.actor_id == actor_id:
                        return prior
                raise HTTPException(
                    409, "run was updated concurrently; reload and retry"
                )
            return review

        return await run_in_threadpool(_apply_review)

    return app


def _load_approved_accounts(path: Path) -> dict[str, tuple[PoolAccount, ...]]:
    """Load operator-owned workspace -> PoolAccount policy map from JSON."""
    return _parse_approved_accounts(path.read_text(encoding="utf-8"))


def _parse_approved_accounts(policy: str) -> dict[str, tuple[PoolAccount, ...]]:
    raw = json.loads(policy)
    if not isinstance(raw, dict):
        raise TypeError("pool policy file must map workspace_id to account lists")
    approved: dict[str, tuple[PoolAccount, ...]] = {}
    for workspace_id, rows in raw.items():
        if not _WORKSPACE_RE.fullmatch(str(workspace_id)) or ".." in str(workspace_id):
            raise ValueError("invalid workspace identifier in pool policy")
        if not isinstance(rows, list):
            raise TypeError("pool policy workspace entry must be a list")
        approved[str(workspace_id)] = tuple(
            PoolAccount.model_validate(item) for item in rows
        )
    return approved


def create_scoped_app_from_env() -> FastAPI:
    """Entrypoint factory for: uvicorn causivern_api.multiworker:create_scoped_app_from_env --factory."""
    # One operator with one token (local Compose) needs no JSON token map. Hosted
    # deployments never fall back: they must name their workspaces.
    single_token = (
        os.environ.get("CAUSIVERN_API_TOKEN", "")
        if not os.environ.get("CAUSIVERN_WORKSPACE_TOKENS")
        and not os.environ.get("CAUSIVERN_PRINCIPALS")
        and os.environ.get("CAUSIVERN_REQUIRE_POSTGRES") != "1"
        else ""
    )
    authenticator = (
        WorkspaceAuthenticator({LOCAL_WORKSPACE: single_token})
        if single_token
        else WorkspaceAuthenticator.from_env("CAUSIVERN_WORKSPACE_TOKENS")
    )
    db_path = Path(os.environ.get("CAUSIVERN_DB_PATH") or "data/causivern.sqlite3")
    dsn = os.environ.get("CAUSIVERN_DATABASE_URL")
    if os.environ.get("CAUSIVERN_REQUIRE_POSTGRES") == "1":
        if not dsn or not os.environ.get("CAUSIVERN_VAULT_KEY"):
            raise ValueError("hosted PostgreSQL and vault configuration required")
        try:
            ssl_mode = psycopg.conninfo.conninfo_to_dict(dsn).get("sslmode")
        except psycopg.Error:
            raise ValueError(
                "invalid hosted PostgreSQL connection configuration"
            ) from None
        if ssl_mode not in ("verify-ca", "verify-full"):
            raise ValueError("hosted PostgreSQL requires verified TLS")
        if (
            load_master_key_from_env("CAUSIVERN_FINGERPRINT_KEY")
            == load_master_key_from_env()
        ):
            raise ValueError("vault and fingerprint keys must be distinct")
    store: StoreBackend = (
        PostgresWorkspaceStore(
            dsn, load_master_key_from_env("CAUSIVERN_FINGERPRINT_KEY")
        )
        if dsn
        else SqliteWorkspaceStore(db_path)
    )
    if single_token and isinstance(store, SqliteWorkspaceStore):
        store.import_single_tenant(LOCAL_WORKSPACE)
    byok_service: ByokSettingsService | None = None
    if os.environ.get("CAUSIVERN_VAULT_KEY"):
        master_key = load_master_key_from_env("CAUSIVERN_VAULT_KEY")
        vault_path = Path(
            os.environ.get("CAUSIVERN_VAULT_PATH") or "data/causivern-vault.json"
        )
        policy_path = os.environ.get("CAUSIVERN_POOL_POLICY_FILE")
        policy_json = os.environ.get("CAUSIVERN_POOL_POLICY_JSON")
        if policy_path and policy_json:
            raise ValueError("configure only one pool policy source")
        approved_accounts = (
            _parse_approved_accounts(policy_json)
            if policy_json
            else _load_approved_accounts(Path(policy_path))
            if policy_path
            else {}
        )
        vault = EncryptedCredentialVault(
            master_key,
            PostgresCredentialStore(dsn) if dsn else FileCredentialStore(vault_path),
        )
        quota_path = Path(
            os.environ.get("CAUSIVERN_QUOTA_DB_PATH")
            or db_path.with_name("causivern-quotas.sqlite3")
        )
        quota_store = PostgresQuotaStore(dsn) if dsn else SqliteQuotaStore(quota_path)
        byok_service = ByokSettingsService(
            vault,
            approved_accounts=approved_accounts,
            quota_store=quota_store,
        )
    free_config = pool_config_from_env()
    free_pool: ModelPool | None = None
    if free_config is not None:
        quota_path = Path(
            os.environ.get("CAUSIVERN_QUOTA_DB_PATH")
            or db_path.with_name("causivern-quotas.sqlite3")
        )
        free_pool = ModelPool(
            free_config,
            quota_store=PostgresQuotaStore(dsn)
            if dsn
            else SqliteQuotaStore(quota_path),
            quota_scope_prefix="operator",
        )
    checkpoint_dir = os.environ.get("CAUSIVERN_CHECKPOINT_DIR")
    checkpoints: CheckpointStore | None = (
        PostgresCheckpointStore(dsn)
        if dsn
        else FileCheckpointStore(checkpoint_dir)
        if checkpoint_dir
        else None
    )
    return create_scoped_app(
        store,
        authenticator,
        byok_service=byok_service,
        checkpoints=checkpoints,
        free_pool=free_pool,
    )
