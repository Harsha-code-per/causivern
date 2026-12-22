"""PostgreSQL connection for the fixed, parameterized relational store queries."""

from typing import Any

import psycopg
from psycopg.pq import TransactionStatus


class PostgresConnection:
    def __init__(self, dsn: str, schema: str, lock_id: int) -> None:
        self._dsn = dsn
        self._lock_id = lock_id
        self._transaction_active = False
        self._connection = self.connect()
        with self._connection.transaction():
            self._connection.execute("SELECT pg_advisory_xact_lock(8700)")
            self._connection.execute("CREATE SCHEMA IF NOT EXISTS causivern")
            self._connection.execute("REVOKE ALL ON SCHEMA causivern FROM PUBLIC")
            for statement in schema.split(";"):
                if statement.strip():
                    self._connection.execute(statement)

    def connect(self) -> psycopg.Connection[Any]:
        parameters = psycopg.conninfo.conninfo_to_dict(self._dsn)
        host = parameters.get("host", "")
        hostaddr = parameters.get("hostaddr", host)
        local = host in ("127.0.0.1", "::1", "localhost") and hostaddr in (
            "127.0.0.1",
            "::1",
            "localhost",
        )
        if not local and parameters.get("sslmode") not in ("verify-ca", "verify-full"):
            raise ValueError("remote PostgreSQL requires certificate verification")
        conn = psycopg.connect(self._dsn, autocommit=True, connect_timeout=5)
        conn.execute("SET lock_timeout TO '5s'")
        conn.execute("SET statement_timeout TO '15s'")
        conn.execute("SET search_path TO causivern, pg_catalog")
        return conn

    @property
    def in_transaction(self) -> bool:
        return self._transaction_active or self._connection.info.transaction_status in (
            TransactionStatus.INTRANS,
            TransactionStatus.INERROR,
        )

    def execute(self, statement: str, params: tuple[Any, ...] = ()) -> Any:
        if self._connection.closed and not self._transaction_active:
            self._connection = self.connect()
        if statement == "BEGIN IMMEDIATE":
            self._connection.execute("BEGIN")
            self._transaction_active = True
            try:
                return self._connection.execute(
                    "SELECT pg_advisory_xact_lock(%s)", (self._lock_id,)
                )
            except Exception:
                try:
                    if not self._connection.closed:
                        self._connection.rollback()
                finally:
                    self._transaction_active = False
                raise
        if statement in ("COMMIT", "ROLLBACK"):
            try:
                if statement == "ROLLBACK" and self._connection.closed:
                    return None
                return self._connection.execute(statement)
            finally:
                self._transaction_active = False
        return self._connection.execute(
            statement.replace("?", "%s").replace("ORDER BY rowid", "ORDER BY ordinal"),
            params,
        )

    def close(self) -> None:
        self._connection.close()
