"""Durable cross-process quota and cooldown store for free model accounts (#47, #32).

Uses SQLite WAL mode with BEGIN IMMEDIATE transactions so separate worker processes
share exact daily call/token limits, sliding per-minute rate windows, cooldowns, and
account disablements across restarts with zero paid infrastructure.
"""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .budget import AccountQuota, DailyQuotaExceeded, QuotaExceeded
from .pg_connection import PostgresConnection

_WINDOW_SECONDS = 60.0
_AUTH_DISABLE_REASONS = frozenset({"provider_http_401", "provider_http_403"})

_SCHEMA = """
CREATE TABLE IF NOT EXISTS account_quotas (
    scope_key TEXT PRIMARY KEY,
    day TEXT NOT NULL,
    daily_calls INTEGER NOT NULL DEFAULT 0,
    daily_tokens INTEGER NOT NULL DEFAULT 0,
    recent_calls_json TEXT NOT NULL DEFAULT '[]',
    cooldown_until REAL NOT NULL DEFAULT 0.0,
    disabled INTEGER NOT NULL DEFAULT 0,
    disabled_reason TEXT
);
CREATE TABLE IF NOT EXISTS quota_generations (scope_key TEXT PRIMARY KEY, generation INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS quota_limits (scope_key TEXT PRIMARY KEY, rpm INTEGER NOT NULL, calls INTEGER NOT NULL, tokens INTEGER NOT NULL);
"""


@dataclass(frozen=True)
class QuotaSnapshot:
    scope_key: str
    day: str
    daily_calls: int
    daily_tokens: int
    recent_calls_count: int
    cooldown_until: float
    disabled: bool
    disabled_reason: str | None


def _check_safe_path(path: Path) -> None:
    if ".." in path.parts:
        raise OSError("quota database path cannot contain traversal")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    for ancestor in (path.parent.absolute(), *path.parent.absolute().parents):
        if ancestor.is_symlink():
            raise OSError("quota database directory must be symlink-free")
        mode = ancestor.stat().st_mode
        if mode & 0o022 and not mode & stat.S_ISVTX:
            raise OSError("quota database directory must be protected")
    parent = path.parent.stat()
    if parent.st_uid != os.getuid() or parent.st_mode & 0o022:
        raise OSError("quota database parent must be owner-controlled")
    if path.exists() or path.is_symlink():
        st = os.lstat(path)
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_uid != os.getuid()
            or st.st_mode & 0o077
        ):
            raise OSError("quota database path must be owner-only")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_uid != os.getuid()
            or st.st_mode & 0o077
        ):
            raise OSError("quota database path must be owner-only")
    finally:
        os.close(fd)


class RelationalQuotaStore:
    """Thread-safe and process-safe SQLite WAL quota ledger."""

    _db: sqlite3.Connection | PostgresConnection
    _lock: Any

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @staticmethod
    def _day_and_epoch(now_utc: datetime | None) -> tuple[str, float]:
        if now_utc is not None and now_utc.utcoffset() is None:
            raise ValueError("quota clock must be timezone-aware")
        dt = datetime.now(UTC) if now_utc is None else now_utc.astimezone(UTC)
        return dt.date().isoformat(), dt.timestamp()

    def _load_or_default(
        self, scope_key: str, today: str
    ) -> tuple[str, int, int, list[float], float, bool, str | None]:
        row = self._db.execute(
            "SELECT day, daily_calls, daily_tokens, recent_calls_json, "
            "cooldown_until, disabled, disabled_reason "
            "FROM account_quotas WHERE scope_key = ?",
            (scope_key,),
        ).fetchone()
        if row is None:
            return today, 0, 0, [], 0.0, False, None
        day, calls, tokens, recent_json, cooldown_until, disabled, reason = row
        recent = [float(ts) for ts in json.loads(recent_json)]
        if day < today:
            return today, 0, 0, recent, float(cooldown_until), bool(disabled), reason
        return (
            day,
            int(calls),
            int(tokens),
            recent,
            float(cooldown_until),
            bool(disabled),
            reason,
        )

    def replace_policy(
        self,
        scope_key: str,
        expected: tuple[int, int, int],
        replacement: tuple[int, int, int],
    ) -> None:
        """Operator migration: preserve counters and reject stale worker policies."""
        if min(replacement) <= 0:
            raise ValueError("quota limits must be positive")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                result = self._db.execute(
                    "UPDATE quota_limits SET rpm = ?, calls = ?, tokens = ? WHERE scope_key = ? AND rpm = ? AND calls = ? AND tokens = ?",
                    (*replacement, scope_key, *expected),
                )
                if result.rowcount != 1:
                    raise QuotaExceeded("quota policy mismatch")
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def reserve(
        self,
        scope_key: str,
        tokens: int,
        *,
        calls_per_minute: int,
        max_daily_calls: int,
        max_daily_tokens: int,
        now_utc: datetime | None = None,
    ) -> None:
        """Atomically verify and reserve one request and conservative token estimate."""
        if tokens < 0:
            raise ValueError("token reservation must be nonnegative")
        if min(calls_per_minute, max_daily_calls, max_daily_tokens) <= 0:
            raise ValueError("quota limits must be positive")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                today, now_epoch = self._day_and_epoch(now_utc)
                cutoff = now_epoch - _WINDOW_SECONDS
                limits = (calls_per_minute, max_daily_calls, max_daily_tokens)
                self._db.execute(
                    "INSERT INTO quota_limits VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (scope_key, *limits),
                )
                canonical = self._db.execute(
                    "SELECT rpm, calls, tokens FROM quota_limits WHERE scope_key = ?",
                    (scope_key,),
                ).fetchone()
                if canonical != limits:
                    raise QuotaExceeded("quota policy mismatch")
                day, calls, used_tokens, recent, cooldown_until, disabled, reason = (
                    self._load_or_default(scope_key, today)
                )
                recent = [ts for ts in recent if ts > cutoff]
                if disabled:
                    raise QuotaExceeded(
                        f"provider account is disabled ({reason or 'policy'})"
                    )
                if cooldown_until > now_epoch:
                    raise QuotaExceeded("provider account is in cooldown")
                if calls + 1 > max_daily_calls:
                    raise DailyQuotaExceeded("daily call quota exhausted")
                if used_tokens + tokens > max_daily_tokens:
                    raise DailyQuotaExceeded("daily token quota exhausted")
                if len(recent) >= calls_per_minute:
                    raise QuotaExceeded("per-minute call quota exhausted")
                recent.append(now_epoch)
                self._db.execute(
                    "INSERT INTO account_quotas "
                    "(scope_key, day, daily_calls, daily_tokens, recent_calls_json, "
                    "cooldown_until, disabled, disabled_reason) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(scope_key) DO UPDATE SET "
                    "day = excluded.day, "
                    "daily_calls = excluded.daily_calls, "
                    "daily_tokens = excluded.daily_tokens, "
                    "recent_calls_json = excluded.recent_calls_json, "
                    "cooldown_until = excluded.cooldown_until, "
                    "disabled = excluded.disabled, "
                    "disabled_reason = excluded.disabled_reason",
                    (
                        scope_key,
                        day,
                        calls + 1,
                        used_tokens + tokens,
                        json.dumps(recent, separators=(",", ":")),
                        cooldown_until,
                        int(disabled),
                        reason,
                    ),
                )
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def charge_extra(
        self,
        scope_key: str,
        extra_tokens: int,
        *,
        now_utc: datetime | None = None,
    ) -> None:
        if extra_tokens <= 0:
            return
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                today, _ = self._day_and_epoch(now_utc)
                day, calls, used_tokens, recent, cooldown_until, disabled, reason = (
                    self._load_or_default(scope_key, today)
                )
                self._db.execute(
                    "INSERT INTO account_quotas "
                    "(scope_key, day, daily_calls, daily_tokens, recent_calls_json, "
                    "cooldown_until, disabled, disabled_reason) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(scope_key) DO UPDATE SET "
                    "day = excluded.day, "
                    "daily_calls = excluded.daily_calls, daily_tokens = excluded.daily_tokens",
                    (
                        scope_key,
                        day,
                        calls,
                        used_tokens + extra_tokens,
                        json.dumps(recent, separators=(",", ":")),
                        cooldown_until,
                        int(disabled),
                        reason,
                    ),
                )
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def set_cooldown(
        self,
        scope_key: str,
        until_epoch: float,
        *,
        now_utc: datetime | None = None,
    ) -> None:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                today, _ = self._day_and_epoch(now_utc)
                day, calls, used_tokens, recent, cooldown_until, disabled, reason = (
                    self._load_or_default(scope_key, today)
                )
                next_until = max(cooldown_until, float(until_epoch))
                self._db.execute(
                    "INSERT INTO account_quotas "
                    "(scope_key, day, daily_calls, daily_tokens, recent_calls_json, "
                    "cooldown_until, disabled, disabled_reason) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(scope_key) DO UPDATE SET "
                    "cooldown_until = excluded.cooldown_until",
                    (
                        scope_key,
                        day,
                        calls,
                        used_tokens,
                        json.dumps(recent, separators=(",", ":")),
                        next_until,
                        int(disabled),
                        reason,
                    ),
                )
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def disable(
        self,
        scope_key: str,
        reason: str,
        *,
        now_utc: datetime | None = None,
        generation: int | None = None,
    ) -> None:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                if (
                    reason in _AUTH_DISABLE_REASONS
                    and generation is not None
                    and generation != self.auth_generation(scope_key)
                ):
                    self._db.execute("COMMIT")
                    return
                today, _ = self._day_and_epoch(now_utc)
                (
                    day,
                    calls,
                    used_tokens,
                    recent,
                    cooldown_until,
                    disabled,
                    old_reason,
                ) = self._load_or_default(scope_key, today)
                if disabled and old_reason not in _AUTH_DISABLE_REASONS:
                    reason = old_reason or "policy"
                self._db.execute(
                    "INSERT INTO account_quotas "
                    "(scope_key, day, daily_calls, daily_tokens, recent_calls_json, "
                    "cooldown_until, disabled, disabled_reason) "
                    "VALUES (?, ?, ?, ?, ?, ?, 1, ?) "
                    "ON CONFLICT(scope_key) DO UPDATE SET "
                    "disabled = 1, disabled_reason = excluded.disabled_reason",
                    (
                        scope_key,
                        day,
                        calls,
                        used_tokens,
                        json.dumps(recent, separators=(",", ":")),
                        cooldown_until,
                        reason[:64],
                    ),
                )
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def auth_generation(self, scope_key: str) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT generation FROM quota_generations WHERE scope_key = ?",
                (scope_key,),
            ).fetchone()
            return int(row[0]) if row else 0

    def clear_auth_disable(self, scope_key: str) -> bool:
        """Clear 401/403 disablement after key rotation; never clear billing/cost stops."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute(
                    "INSERT INTO quota_generations VALUES (?, 1) ON CONFLICT(scope_key) DO UPDATE SET generation = generation + 1",
                    (scope_key,),
                )
                row = self._db.execute(
                    "SELECT disabled, disabled_reason FROM account_quotas "
                    "WHERE scope_key = ?",
                    (scope_key,),
                ).fetchone()
                if row is None or not row[0] or row[1] not in _AUTH_DISABLE_REASONS:
                    self._db.execute("COMMIT")
                    return False
                self._db.execute(
                    "UPDATE account_quotas SET disabled = 0, disabled_reason = NULL "
                    "WHERE scope_key = ?",
                    (scope_key,),
                )
                self._db.execute("COMMIT")
                return True
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def snapshot(
        self, scope_key: str, *, now_utc: datetime | None = None
    ) -> QuotaSnapshot:
        today, now_epoch = self._day_and_epoch(now_utc)
        cutoff = now_epoch - _WINDOW_SECONDS
        with self._lock:
            day, calls, used_tokens, recent, cooldown_until, disabled, reason = (
                self._load_or_default(scope_key, today)
            )
            active_recent = [ts for ts in recent if ts > cutoff]
            return QuotaSnapshot(
                scope_key=scope_key,
                day=day,
                daily_calls=calls,
                daily_tokens=used_tokens,
                recent_calls_count=len(active_recent),
                cooldown_until=cooldown_until,
                disabled=disabled,
                disabled_reason=reason,
            )


class SqliteQuotaStore(RelationalQuotaStore):
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        _check_safe_path(self._path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(
            self._path,
            timeout=5.0,
            isolation_level=None,
            check_same_thread=False,
        )
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.executescript(_SCHEMA)


class PostgresQuotaStore(RelationalQuotaStore):
    def __init__(self, dsn: str) -> None:
        self._lock = threading.RLock()
        self._db = PostgresConnection(
            dsn,
            _SCHEMA.replace(" REAL ", " DOUBLE PRECISION ").replace(
                " INTEGER ", " BIGINT "
            ),
            8702,
        )


class DurableAccountQuota(AccountQuota):
    """AccountQuota backed by a shared cross-process SqliteQuotaStore."""

    def __init__(
        self,
        store: RelationalQuotaStore,
        scope_key: str,
        calls_per_minute: int,
        daily_calls: int,
        daily_tokens: int,
    ) -> None:
        super().__init__(calls_per_minute, daily_calls, daily_tokens)
        self.store = store
        self.scope_key = scope_key

    def _sync(self, snap: QuotaSnapshot) -> None:
        self.day = datetime.fromisoformat(snap.day).date()
        self.daily_calls = snap.daily_calls
        self.daily_tokens = snap.daily_tokens

    def refresh(self) -> None:
        self._sync(self.store.snapshot(self.scope_key))

    def snapshot(self) -> QuotaSnapshot:
        snap = self.store.snapshot(self.scope_key)
        self._sync(snap)
        return snap

    def available(self) -> bool:
        snap = self.snapshot()
        now_epoch = time.time()
        return (
            not snap.disabled
            and snap.cooldown_until <= now_epoch
            and snap.daily_calls < self.max_daily_calls
            and snap.daily_tokens < self.max_daily_tokens
            and snap.recent_calls_count < self.calls_per_minute
        )

    def minute_full(self) -> bool:
        snap = self.snapshot()
        return (
            not snap.disabled
            and snap.recent_calls_count >= self.calls_per_minute
            and snap.daily_calls < self.max_daily_calls
            and snap.daily_tokens < self.max_daily_tokens
        )

    def reserve(self, tokens: int) -> None:
        self.store.reserve(
            self.scope_key,
            tokens,
            calls_per_minute=self.calls_per_minute,
            max_daily_calls=self.max_daily_calls,
            max_daily_tokens=self.max_daily_tokens,
        )
        self.refresh()

    def cancel_reservation(self, tokens: int) -> None:
        # Conservative accounting: never silently refund durable reservations.
        self.refresh()

    def charge_extra(self, tokens: int) -> None:
        self.store.charge_extra(self.scope_key, tokens)
        self.refresh()

    def set_cooldown(self, wait_seconds: float) -> None:
        if wait_seconds > 0:
            self.store.set_cooldown(self.scope_key, time.time() + wait_seconds)

    def disable(self, reason: str, *, generation: int | None = None) -> None:
        self.store.disable(self.scope_key, reason, generation=generation)

    def auth_generation(self) -> int:
        return self.store.auth_generation(self.scope_key)
