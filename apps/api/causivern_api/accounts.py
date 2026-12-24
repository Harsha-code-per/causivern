"""Self-service accounts: each one owns a private workspace.

Only the web server may create accounts and sessions, because it holds the operator
token. Emails are never stored: an account is found by a keyed fingerprint of its email.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from .multiworker import RelationalWorkspaceStore

SESSION_PREFIX = "cs_"
SESSION_SECONDS = 7 * 24 * 3600
DAILY_RUNS = 30
MAX_STORED_BYTES = 20 * 1024 * 1024
_ACCOUNT_PREFIX = "acct-"

ACCOUNTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS mw_accounts (
    account_id TEXT PRIMARY KEY,
    email_digest TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS mw_sessions (
    token_digest TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    expires_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS mw_usage (
    account_id TEXT NOT NULL,
    day BIGINT NOT NULL,
    runs INTEGER NOT NULL,
    PRIMARY KEY (account_id, day)
);
"""


def is_account(workspace_id: str) -> bool:
    return workspace_id.startswith(_ACCOUNT_PREFIX)


# One hash at a time: each needs 16 MiB, and the free host has 512 MiB and little CPU.
_hashing = threading.Lock()


def _scrypt(password: str, salt: bytes) -> bytes:
    with _hashing:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, expected = stored.split(":")
    return hmac.compare_digest(
        _scrypt(password, bytes.fromhex(salt)), bytes.fromhex(expected)
    )


# Checked when the email is unknown, so both answers take equally long.
_NO_ACCOUNT = f"{'00' * 16}:{'00' * 64}"


class Throttle:
    """At most `limit` hits per key in `seconds`.

    ponytail: kept in memory, so limits are per process and reset when the host sleeps.
    Move to the database if the API ever runs more than one instance.
    """

    def __init__(self, limit: int, seconds: float) -> None:
        self._limit, self._seconds = limit, seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 10_000:
                self._hits = {
                    k: hits
                    for k, hits in self._hits.items()
                    if hits[-1] > now - self._seconds
                }
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self._seconds:
                hits.popleft()
            if len(hits) >= self._limit:
                raise HTTPException(429, "too many attempts; try again later")
            hits.append(now)


class Accounts:
    """Account, session and usage rows, next to the incidents they protect."""

    def __init__(self, store: RelationalWorkspaceStore) -> None:
        self._store = store

    def _run(self, statement: str, params: tuple[object, ...]) -> tuple[object, ...]:
        """Run one statement that returns a row, or an empty tuple without one."""
        with self._store._lock:
            row = self._store._db.execute(statement, params).fetchone()
        return tuple(row) if row is not None else ()

    def _email(self, email: str) -> str:
        return self._store.fingerprint(b"account-email:" + email.lower().encode())

    @staticmethod
    def _token(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def create(self, email: str, password: str) -> str:
        account = _ACCOUNT_PREFIX + uuid4().hex
        created = self._run(
            "INSERT INTO mw_accounts (account_id, email_digest, password, created_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (email_digest) DO NOTHING "
            "RETURNING account_id",
            (account, self._email(email), hash_password(password), int(time.time())),
        )
        if not created:
            raise HTTPException(409, "an account with this email already exists")
        return self._start_session(account)

    def sign_in(self, email: str, password: str) -> str:
        row = self._run(
            "SELECT account_id, password FROM mw_accounts WHERE email_digest = ?",
            (self._email(email),),
        )
        correct = check_password(password, str(row[1]) if row else _NO_ACCOUNT)
        if not row or not correct:
            raise HTTPException(401, "wrong email or password")
        return self._start_session(str(row[0]))

    def _start_session(self, account: str) -> str:
        token = SESSION_PREFIX + secrets.token_urlsafe(32)
        now = int(time.time())
        self._run(
            "DELETE FROM mw_sessions WHERE expires_at <= ? RETURNING account_id", (now,)
        )
        self._run(
            "INSERT INTO mw_sessions (token_digest, account_id, expires_at) "
            "VALUES (?, ?, ?) RETURNING account_id",
            (self._token(token), account, now + SESSION_SECONDS),
        )
        return token

    def account_for(self, token: str) -> str | None:
        row = self._run(
            "SELECT account_id FROM mw_sessions "
            "WHERE token_digest = ? AND expires_at > ?",
            (self._token(token), int(time.time())),
        )
        return str(row[0]) if row else None

    def sign_out(self, token: str) -> None:
        self._run(
            "DELETE FROM mw_sessions WHERE token_digest = ? RETURNING account_id",
            (self._token(token),),
        )

    def spend_run(self, workspace_id: str) -> None:
        """Count one investigation, or refuse it once today's allowance is used."""
        if is_account(workspace_id) and not self._run(
            "INSERT INTO mw_usage (account_id, day, runs) VALUES (?, ?, 1) "
            "ON CONFLICT (account_id, day) DO UPDATE SET runs = mw_usage.runs + 1 "
            "WHERE mw_usage.runs < ? RETURNING runs",
            (workspace_id, int(time.time()) // 86_400, DAILY_RUNS),
        ):
            raise HTTPException(
                429, f"daily limit of {DAILY_RUNS} investigations reached"
            )

    def check_space(self, workspace_id: str, size: int) -> None:
        if not is_account(workspace_id):
            return
        used = self._run(
            "SELECT COALESCE(SUM(LENGTH(bundle)), 0) FROM mw_incidents "
            "WHERE workspace_id = ?",
            (workspace_id,),
        )
        if int(str(used[0])) + size > MAX_STORED_BYTES:
            raise HTTPException(507, "this account has no space left for incidents")


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    email: Annotated[str, Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
    password: Annotated[str, Field(min_length=10, max_length=128)]
    # The visitor's address as the web server saw it, for rate limits only.
    client: Annotated[str, Field(max_length=64)] = "unknown"


class SessionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    token: str
    expires_in: int = SESSION_SECONDS


def create_accounts_router(
    accounts: Accounts, require_operator: Callable[..., str]
) -> APIRouter:
    router = APIRouter(tags=["accounts"], dependencies=[Depends(require_operator)])
    # A whole campus can share one address, so the per-address limits are generous.
    sign_ups = Throttle(30, 3600)
    all_sign_ups = Throttle(300, 86_400)
    sign_ins = Throttle(100, 900)
    guesses = Throttle(10, 900)

    @router.post("/accounts", status_code=201, response_model=SessionResponse)
    def sign_up(body: Credentials) -> SessionResponse:
        sign_ups.hit(body.client)
        all_sign_ups.hit("all")
        return SessionResponse(token=accounts.create(body.email, body.password))

    @router.post("/sessions", status_code=201, response_model=SessionResponse)
    def sign_in(body: Credentials) -> SessionResponse:
        sign_ins.hit(body.client)
        guesses.hit(f"{body.client} {body.email.lower()}")
        return SessionResponse(token=accounts.sign_in(body.email, body.password))

    @router.delete("/sessions", status_code=204)
    def sign_out(x_session: Annotated[str, Header(max_length=128)]) -> Response:
        accounts.sign_out(x_session)
        return Response(status_code=204)

    return router
