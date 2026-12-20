"""Local durable storage for incidents, runs, reviews and idempotency keys (#13, #19).

Standard-library SQLite, so there is no service to run and no cost. Each run is one
JSON document holding its current investigation, every superseded revision, review
records and idempotency keys. A write is one transaction, so a restart reloads the
last committed state. Bundles are stored as sanitized snapshots so a re-investigation uses the same redacted data.

Single process only: SQLite serializes writes, and the API layer holds its own lock
around each decision. Multi-worker operation needs a shared store (tracked in #13).
"""

from __future__ import annotations

import fcntl
import hmac
import json
import os
import sqlite3
import stat
import threading
from pathlib import Path
from typing import Any
from uuid import UUID

from causivern_agent.investigation import InvestigationResult
from causivern_agent.review import RunRecord
from causivern_contracts.models import ApprovalPackage, ReviewRecord, RunTrace

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    digest TEXT NOT NULL,
    bundle BLOB NOT NULL,
    incident TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS start_keys (
    incident_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    run_id TEXT NOT NULL,
    PRIMARY KEY (incident_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS active_runs (
    incident_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL,
    document TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_incident_id ON runs (incident_id);
"""


def _encode_result(result: InvestigationResult) -> dict[str, str]:
    return {
        "package": result.package.model_dump_json(),
        "trace": result.trace.model_dump_json(),
    }


def _decode_result(data: dict[str, str]) -> InvestigationResult:
    return InvestigationResult(
        package=ApprovalPackage.model_validate_json(data["package"]),
        trace=RunTrace.model_validate_json(data["trace"]),
    )


def encode_run(record: RunRecord) -> str:
    """Serialize a run record, including its superseded revisions and review keys."""
    document: dict[str, Any] = {
        "state": record.state,
        "feedback": record.feedback,
        "reviews": [review.model_dump_json() for review in record.reviews],
        "keys": {
            str(key): review.model_dump_json() for key, review in record.keys.items()
        },
        "current": _encode_result(record.result),
        "history": [_encode_result(past) for past in record.history],
    }
    return json.dumps(document, sort_keys=True)


def decode_run(document: str) -> RunRecord:
    data = json.loads(document)
    return RunRecord(
        result=_decode_result(data["current"]),
        state=data["state"],
        feedback=list(data["feedback"]),
        reviews=[ReviewRecord.model_validate_json(item) for item in data["reviews"]],
        keys={
            UUID(key): ReviewRecord.model_validate_json(value)
            for key, value in data["keys"].items()
        },
        history=[_decode_result(item) for item in data["history"]],
    )


class Storage:
    def __init__(self, path: Path) -> None:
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
        # The legacy service caches run state in memory. Hold an exclusive lease
        # for the entire lifetime of that cache, including initialization.
        self._lease: int | None = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        try:
            fcntl.flock(self._lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._initialize(path)
        except BaseException:
            os.close(self._lease)
            raise

    def _initialize(self, path: Path) -> None:
        key_path = path.with_name(path.name + ".key")
        try:
            key_fd = os.open(
                key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
            )
        except FileExistsError:
            pass
        else:
            with os.fdopen(key_fd, "wb") as key_file:
                key_file.write(os.urandom(32))
                key_file.flush()
                os.fsync(key_file.fileno())
        key_fd = os.open(key_path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(key_fd, "rb") as key_file:
            mode = os.fstat(key_file.fileno())
            if (
                not stat.S_ISREG(mode.st_mode)
                or mode.st_uid != os.getuid()
                or mode.st_mode & 0o077
            ):
                raise OSError("database fingerprint key must be owner-only")
            self._fingerprint_key = key_file.read(33)
            if len(self._fingerprint_key) != 32:
                raise OSError("invalid database fingerprint key")
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(SCHEMA)
        self._lock = threading.Lock()

    def fingerprint(self, data: bytes) -> str:
        return hmac.digest(self._fingerprint_key, data, "sha256").hex()

    def close(self) -> None:
        with self._lock:
            self._db.close()
            if self._lease is not None:
                os.close(self._lease)
                self._lease = None

    def _read(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
        with self._lock:
            return list(self._db.execute(sql, params).fetchall())

    def _write(self, statements: list[tuple[str, tuple[object, ...]]]) -> None:
        with self._lock, self._db:
            for sql, params in statements:
                self._db.execute(sql, params)

    def put_incident(
        self, incident_id: UUID, digest: str, bundle: bytes, incident_json: str
    ) -> None:
        self._write(
            [
                (
                    "INSERT INTO incidents (id, digest, bundle, incident) VALUES (?, ?, ?, ?)",
                    (str(incident_id), digest, bundle, incident_json),
                )
            ]
        )

    def get_incident(self, incident_id: UUID) -> tuple[str, bytes, str] | None:
        rows = self._read(
            "SELECT digest, bundle, incident FROM incidents WHERE id = ?",
            (str(incident_id),),
        )
        return (rows[0][0], bytes(rows[0][1]), rows[0][2]) if rows else None

    def run_for_key(self, incident_id: UUID, key: UUID) -> UUID | None:
        rows = self._read(
            "SELECT run_id FROM start_keys WHERE incident_id = ? AND idempotency_key = ?",
            (str(incident_id), str(key)),
        )
        return UUID(rows[0][0]) if rows else None

    def active_run(self, incident_id: UUID) -> UUID | None:
        rows = self._read(
            "SELECT run_id FROM active_runs WHERE incident_id = ?", (str(incident_id),)
        )
        return UUID(rows[0][0]) if rows else None

    def commit_run(
        self,
        run_id: UUID,
        incident_id: UUID,
        document: str,
        *,
        start_key: UUID | None = None,
    ) -> None:
        """Write a run and, for a new run, its start key and active marker atomically."""
        statements: list[tuple[str, tuple[object, ...]]] = [
            (
                (
                    "INSERT INTO runs (id, incident_id, document) VALUES (?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET document = excluded.document"
                ),
                (str(run_id), str(incident_id), document),
            )
        ]
        if start_key is not None:
            statements.append(
                (
                    "INSERT INTO start_keys (incident_id, idempotency_key, run_id) VALUES (?, ?, ?)",
                    (str(incident_id), str(start_key), str(run_id)),
                )
            )
            statements.append(
                (
                    (
                        "INSERT INTO active_runs (incident_id, run_id) VALUES (?, ?) "
                        "ON CONFLICT(incident_id) DO UPDATE SET run_id = excluded.run_id"
                    ),
                    (str(incident_id), str(run_id)),
                )
            )
        self._write(statements)

    def all_runs(self) -> list[RunRecord]:
        return [decode_run(row[0]) for row in self._read("SELECT document FROM runs")]

    def incident_exists(self, incident_id: UUID) -> bool:
        return bool(
            self._read("SELECT 1 FROM incidents WHERE id = ?", (str(incident_id),))
        )

    def list_incidents(self, *, limit: int = 100, offset: int = 0) -> list[str]:
        rows = self._read(
            "SELECT incident FROM incidents ORDER BY rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [row[0] for row in rows]

    def runs_for_incident(
        self, incident_id: UUID, *, limit: int = 50
    ) -> list[RunRecord]:
        rows = self._read(
            "SELECT document FROM runs WHERE incident_id = ? ORDER BY rowid DESC LIMIT ?",
            (str(incident_id), limit),
        )
        return [decode_run(row[0]) for row in rows]
