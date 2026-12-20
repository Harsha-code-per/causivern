"""Tests for durable cross-worker SQLite WAL quota coordination (#47, #32)."""

from __future__ import annotations

import stat
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from causivern_agent.budget import DailyQuotaExceeded, QuotaExceeded
from causivern_agent.quota_store import SqliteQuotaStore


def test_two_workers_share_exact_daily_call_limit(tmp_path: Path) -> None:
    db = tmp_path / "quotas.sqlite3"
    w1 = SqliteQuotaStore(db)
    w2 = SqliteQuotaStore(db)
    now = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    try:
        assert stat.S_IMODE(db.stat().st_mode) == 0o600

        def try_reserve(worker: SqliteQuotaStore) -> bool:
            try:
                worker.reserve(
                    "ws-a:groq",
                    100,
                    calls_per_minute=10,
                    max_daily_calls=3,
                    max_daily_tokens=10_000,
                    now_utc=now,
                )
            except DailyQuotaExceeded:
                return False
            return True

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(try_reserve, [w1, w2, w1, w2, w1, w2]))
        assert results.count(True) == 3
        assert results.count(False) == 3

        snap = w2.snapshot("ws-a:groq", now_utc=now)
        assert snap.daily_calls == 3
        assert snap.daily_tokens == 300
        # Independent workspace quota is unaffected.
        assert w2.snapshot("ws-b:groq", now_utc=now).daily_calls == 0
    finally:
        w1.close()
        w2.close()


def test_restart_persistence_rollover_and_cooldowns(tmp_path: Path) -> None:
    db = tmp_path / "persist.sqlite3"
    day1 = datetime(2026, 12, 20, 23, 50, tzinfo=UTC)
    day2 = datetime(2026, 12, 21, 0, 10, tzinfo=UTC)

    store = SqliteQuotaStore(db)
    store.reserve(
        "ws-a:gemini",
        500,
        calls_per_minute=1,
        max_daily_calls=5,
        max_daily_tokens=2000,
        now_utc=day1,
    )
    with pytest.raises(QuotaExceeded, match="per-minute"):
        store.reserve(
            "ws-a:gemini",
            10,
            calls_per_minute=1,
            max_daily_calls=5,
            max_daily_tokens=2000,
            now_utc=day1 + timedelta(seconds=10),
        )
    store.charge_extra("ws-a:gemini", 250, now_utc=day1)
    store.set_cooldown(
        "ws-a:gemini", (day1 + timedelta(minutes=5)).timestamp(), now_utc=day1
    )
    store.close()

    # Reopen simulates process restart.
    reopened = SqliteQuotaStore(db)
    try:
        snap1 = reopened.snapshot("ws-a:gemini", now_utc=day1)
        assert snap1.daily_calls == 1
        assert snap1.daily_tokens == 750
        with pytest.raises(QuotaExceeded, match="cooldown"):
            reopened.reserve(
                "ws-a:gemini",
                10,
                calls_per_minute=1,
                max_daily_calls=5,
                max_daily_tokens=2000,
                now_utc=day1 + timedelta(minutes=2),
            )
        with pytest.raises(QuotaExceeded, match="policy mismatch"):
            reopened.reserve(
                "ws-a:gemini",
                10,
                calls_per_minute=5,
                max_daily_calls=5,
                max_daily_tokens=2000,
                now_utc=day2,
            )
        reopened.charge_extra("ws-a:gemini", 7, now_utc=day2)
        # UTC midnight rolls over daily counters cleanly.
        snap2 = reopened.snapshot("ws-a:gemini", now_utc=day2)
        assert snap2.daily_calls == 0
        assert snap2.daily_tokens == 7
    finally:
        reopened.close()


def test_disable_persists_and_cost_stop_cannot_be_cleared(tmp_path: Path) -> None:
    db = tmp_path / "disable.sqlite3"
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    store = SqliteQuotaStore(db)
    try:
        store.disable("ws-a:groq", "provider_http_401", now_utc=now)
        with pytest.raises(QuotaExceeded, match="disabled"):
            store.reserve(
                "ws-a:groq",
                10,
                calls_per_minute=5,
                max_daily_calls=5,
                max_daily_tokens=2000,
                now_utc=now,
            )
        assert store.clear_auth_disable("ws-a:groq") is True
        assert store.snapshot("ws-a:groq", now_utc=now).disabled is False

        store.disable("ws-a:groq", "provider_reported_nonzero_cost", now_utc=now)
        store.disable("ws-a:groq", "provider_http_401", now_utc=now)
        assert store.clear_auth_disable("ws-a:groq") is False
        assert store.snapshot("ws-a:groq", now_utc=now).disabled is True
    finally:
        store.close()


def test_symlinked_quota_dir_is_rejected(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    with pytest.raises(OSError, match="symlink-free"):
        SqliteQuotaStore(link / "quotas.sqlite3")
