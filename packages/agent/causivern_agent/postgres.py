"""Durable PostgreSQL stores for encrypted credentials and resumable checkpoints."""

import hashlib
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from .byok import ByokError, DocumentCredentialStore
from .orchestrator import CheckpointBusyError, OrchestrationError, WorkflowCheckpoint
from .pg_connection import PostgresConnection


class PostgresCredentialStore(DocumentCredentialStore):
    def __init__(self, dsn: str) -> None:
        self._lock = threading.RLock()
        self._db = PostgresConnection(
            dsn,
            "CREATE TABLE IF NOT EXISTS vault_document (id INTEGER PRIMARY KEY, document TEXT NOT NULL)",
            8703,
        )

    @contextmanager
    def _transaction(self, *, read_only: bool = False) -> Iterator[None]:
        with self._lock:
            if read_only:
                yield
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def _load(self) -> dict[str, dict[str, dict[str, object]]]:
        row = self._db.execute(
            "SELECT document FROM vault_document WHERE id = 1"
        ).fetchone()
        if row is None:
            return {}
        try:
            entries = json.loads(row[0])
            if not isinstance(entries, dict):
                raise TypeError
            for bucket in entries.values():
                if not isinstance(bucket, dict) or not all(
                    isinstance(record, dict) for record in bucket.values()
                ):
                    raise TypeError
            return entries
        except (ValueError, TypeError):
            raise ByokError("credential_store_corrupt") from None

    def _save(self, entries: dict[str, dict[str, dict[str, object]]]) -> None:
        self._db.execute(
            "INSERT INTO vault_document VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET document = excluded.document",
            (json.dumps(entries),),
        )


class PostgresCheckpointStore:
    def __init__(self, dsn: str) -> None:
        self._lock = threading.RLock()
        self._db = PostgresConnection(
            dsn,
            "CREATE TABLE IF NOT EXISTS checkpoints (run_id TEXT, revision INTEGER, document TEXT NOT NULL, PRIMARY KEY (run_id, revision))",
            8704,
        )

    @contextmanager
    def claim(self, run_id: UUID, revision: int) -> Iterator[None]:
        key = int.from_bytes(
            hashlib.sha256(f"{run_id}:{revision}".encode()).digest()[:8], signed=True
        )
        with self._db.connect() as conn:
            row = conn.execute("SELECT pg_try_advisory_lock(%s)", (key,)).fetchone()
            if not row or not row[0]:
                raise CheckpointBusyError("checkpoint is already running")
            try:
                yield
            finally:
                conn.execute("SELECT pg_advisory_unlock(%s)", (key,))

    def load(self, run_id: UUID, revision: int) -> WorkflowCheckpoint | None:
        with self._lock:
            row = self._db.execute(
                "SELECT document FROM checkpoints WHERE run_id = ? AND revision = ?",
                (str(run_id), revision),
            ).fetchone()
            if row is None:
                return None
            checkpoint = WorkflowCheckpoint.model_validate_json(row[0])
            if (checkpoint.run_id, checkpoint.revision) != (run_id, revision):
                raise OrchestrationError("checkpoint identity mismatch")
            return checkpoint

    def save(self, checkpoint: WorkflowCheckpoint) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO checkpoints VALUES (?, ?, ?) ON CONFLICT(run_id, revision) DO UPDATE SET document = excluded.document",
                (
                    str(checkpoint.run_id),
                    checkpoint.revision,
                    checkpoint.model_dump_json(),
                ),
            )
