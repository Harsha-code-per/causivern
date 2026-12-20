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


def test_two_model_pools_share_durable_quota_and_disablement(tmp_path: Path) -> None:
    import asyncio
    import json

    import httpx
    from causivern_agent.budget import RunBudget
    from causivern_agent.model_config import Provider
    from causivern_agent.model_gateway import Message
    from causivern_agent.model_pool import (
        ModelPool,
        PoolAccount,
        PoolConfig,
        PoolModel,
        PoolUnavailable,
    )
    from pydantic import BaseModel

    class _Reply(BaseModel):
        answer: str

    def ok_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "openai/gpt-oss-20b",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps({"answer": "ok"})},
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    def make_pool(
        qstore: SqliteQuotaStore,
        handler: httpx.MockTransport,
        *,
        daily_calls: int = 2,
    ) -> ModelPool:
        return ModelPool(
            PoolConfig(
                accounts=(
                    PoolAccount(
                        provider=Provider.GROQ,
                        free_access_confirmed=True,
                        calls_per_minute=10,
                        daily_calls=daily_calls,
                        daily_tokens=50_000,
                        models=(
                            PoolModel(
                                model="openai/gpt-oss-20b",
                                tier="fast",
                                context_tokens=8192,
                                max_output_tokens=256,
                            ),
                        ),
                    ),
                ),
                max_attempts=1,
            ),
            transport_factory=lambda _p: handler,
            credential_resolver=lambda _p: "synthetic-shared-quota-key-123",
            quota_store=qstore,
            quota_scope_prefix="ws-shared",
        )

    db = tmp_path / "pool-quotas.sqlite3"
    s1 = SqliteQuotaStore(db)
    s2 = SqliteQuotaStore(db)
    try:
        p1 = make_pool(s1, httpx.MockTransport(ok_handler), daily_calls=2)
        p2 = make_pool(s2, httpx.MockTransport(ok_handler), daily_calls=2)

        for pool in (p1, p2):
            budget = RunBudget(max_calls=2, max_tokens=16_000, max_seconds=30)
            res = asyncio.run(
                pool.complete(
                    (Message(role="user", content="hi"),),
                    _Reply,
                    budget,
                    prompt_version="v1",
                    data_kind="synthetic",
                    task="fast",
                )
            )
            assert res.value.answer == "ok"

        # 3rd call across either worker pool must be blocked by the shared ledger.
        with pytest.raises(PoolUnavailable):
            asyncio.run(
                p1.complete(
                    (Message(role="user", content="hi"),),
                    _Reply,
                    RunBudget(max_calls=2, max_tokens=16_000, max_seconds=30),
                    prompt_version="v1",
                    data_kind="synthetic",
                    task="fast",
                )
            )
        assert p2.status()[0]["daily_calls"] == 2

        # 401 disable on worker 1 propagates durably to worker 2.
        db2 = tmp_path / "pool-disable.sqlite3"
        d1 = SqliteQuotaStore(db2)
        d2 = SqliteQuotaStore(db2)
        try:
            err_pool = make_pool(
                d1,
                httpx.MockTransport(
                    lambda _r: httpx.Response(401, json={"error": "bad"})
                ),
                daily_calls=5,
            )
            peer_pool = make_pool(d2, httpx.MockTransport(ok_handler), daily_calls=5)
            with pytest.raises(PoolUnavailable):
                asyncio.run(
                    err_pool.complete(
                        (Message(role="user", content="hi"),),
                        _Reply,
                        RunBudget(max_calls=2, max_tokens=16_000, max_seconds=30),
                        prompt_version="v1",
                        data_kind="synthetic",
                        task="fast",
                    )
                )
            assert peer_pool.status()[0]["disabled"] is True
            assert peer_pool.status()[0]["models"][0]["eligible"] is False  # type: ignore[index]
        finally:
            d1.close()
            d2.close()
    finally:
        s1.close()
        s2.close()


def test_rotated_credentials_ignore_stale_auth_failures(tmp_path):
    first = SqliteQuotaStore(tmp_path / "quota.db")
    second = SqliteQuotaStore(tmp_path / "quota.db")
    try:
        scope = "team:groq"
        generation = first.auth_generation(scope)
        first.disable(scope, "provider_http_401", generation=generation)
        assert second.snapshot(scope).disabled
        second.clear_auth_disable(scope)
        first.disable(scope, "provider_http_403", generation=generation)
        assert not second.snapshot(scope).disabled
        first.disable(scope, "provider_reported_nonzero_cost", generation=generation)
        assert second.snapshot(scope).disabled
        assert not second.clear_auth_disable(scope)
    finally:
        first.close()
        second.close()


def test_policy_migration_preserves_usage_and_rejects_stale_workers(tmp_path):
    store = SqliteQuotaStore(tmp_path / "quota.db")
    try:
        store.reserve(
            "team:groq", 10, calls_per_minute=5, max_daily_calls=5, max_daily_tokens=100
        )
        store.replace_policy("team:groq", (5, 5, 100), (4, 3, 80))
        assert store.snapshot("team:groq").daily_calls == 1
        with pytest.raises(QuotaExceeded, match="policy mismatch"):
            store.reserve(
                "team:groq",
                10,
                calls_per_minute=5,
                max_daily_calls=5,
                max_daily_tokens=100,
            )
        store.reserve(
            "team:groq", 10, calls_per_minute=4, max_daily_calls=3, max_daily_tokens=80
        )
        assert store.snapshot("team:groq").daily_calls == 2
    finally:
        store.close()
