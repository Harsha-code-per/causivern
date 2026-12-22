"""Integration checks against a disposable PostgreSQL database."""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from causivern_agent.budget import DailyQuotaExceeded
from causivern_agent.byok import EncryptedCredentialVault
from causivern_agent.model_config import Provider
from causivern_agent.orchestrator import OrchestrationError, WorkflowCheckpoint
from causivern_agent.postgres import PostgresCheckpointStore, PostgresCredentialStore
from causivern_agent.quota_store import PostgresQuotaStore


@pytest.fixture
def dsn() -> str:
    value = os.environ.get("CAUSIVERN_TEST_POSTGRES_URL")
    if not value:
        pytest.skip("requires a disposable PostgreSQL database")
    return value


def test_postgres_credentials_and_quota(dsn: str) -> None:
    workspace = f"test-{uuid4()}"
    first = EncryptedCredentialVault(b"v" * 32, PostgresCredentialStore(dsn))
    second = EncryptedCredentialVault(b"v" * 32, PostgresCredentialStore(dsn))
    first.put_secret(workspace, Provider.GROQ, "synthetic-secret-for-test")
    assert (
        second.resolve_secret(workspace, Provider.GROQ, allowed_env_vars=frozenset())
        == "synthetic-secret-for-test"
    )
    ledger1 = PostgresQuotaStore(dsn)
    ledger2 = PostgresQuotaStore(dsn)
    try:
        limits = {"calls_per_minute": 5, "max_daily_calls": 1, "max_daily_tokens": 100}
        ledger1.reserve(workspace, 10, **limits)
        assert ledger2.snapshot(workspace).daily_tokens == 10
        with pytest.raises(DailyQuotaExceeded):
            ledger2.reserve(workspace, 10, **limits)
    finally:
        ledger1.close()
        ledger2.close()


def test_postgres_checkpoint_claim_and_persistence(dsn: str) -> None:
    first = PostgresCheckpointStore(dsn)
    second = PostgresCheckpointStore(dsn)
    run_id = uuid4()
    checkpoint = WorkflowCheckpoint(
        run_id=run_id,
        revision=1,
        incident_id=uuid4(),
        data_kind="synthetic",
        allowed_sources=(),
        deadline_at=datetime.now(UTC) + timedelta(minutes=1),
    )
    with first.claim(run_id, 1):
        with (
            pytest.raises(OrchestrationError, match="already running"),
            second.claim(run_id, 1),
        ):
            pytest.fail("duplicate claim")
        first.save(checkpoint)
    with second.claim(run_id, 1):
        assert second.load(run_id, 1) == checkpoint


def test_hosted_factory_rejects_missing_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from causivern_api.multiworker import create_scoped_app_from_env

    monkeypatch.setenv(
        "CAUSIVERN_WORKSPACE_TOKENS", '{"demo":"synthetic-reviewer-token"}'
    )
    monkeypatch.setenv("CAUSIVERN_REQUIRE_POSTGRES", "1")
    monkeypatch.delenv("CAUSIVERN_DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="hosted PostgreSQL"):
        create_scoped_app_from_env()
