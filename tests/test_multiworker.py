"""Tests for multi-worker WAL storage, workspace isolation and BYOK mounting (#47)."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from causivern_agent.byok import ByokSettingsService, EncryptedCredentialVault
from causivern_agent.model_config import Provider
from causivern_api.multiworker import (
    PostgresWorkspaceStore,
    SqliteWorkspaceStore,
    WorkspaceAuthenticator,
    create_scoped_app,
)
from fastapi.testclient import TestClient

_TOKEN_A = "workspace-alpha-token-00001"
_TOKEN_B = "workspace-bravo-token-00002"
_HEAD_A = {"Authorization": f"Bearer {_TOKEN_A}"}
_HEAD_B = {"Authorization": f"Bearer {_TOKEN_B}"}

_BUNDLE_PATH = (
    Path(__file__).resolve().parents[1]
    / "evaluations"
    / "dataset"
    / "scenarios"
    / "pipeline-oom.json"
)


def _bundle(bundle_id: str | None = None) -> bytes:
    data = json.loads(_BUNDLE_PATH.read_text(encoding="utf-8"))
    if bundle_id is not None:
        data["bundle_id"] = bundle_id
    return json.dumps(data).encode("utf-8")


def _auth() -> WorkspaceAuthenticator:
    return WorkspaceAuthenticator({"ws-alpha": _TOKEN_A, "ws-bravo": _TOKEN_B})


def test_authenticator_rejects_weak_and_duplicate_tokens() -> None:
    with pytest.raises(ValueError, match="12 ASCII"):
        WorkspaceAuthenticator({"ws-a": "short"})
    with pytest.raises(ValueError, match="distinct"):
        WorkspaceAuthenticator({"ws-a": _TOKEN_A, "ws-b": _TOKEN_A})
    with pytest.raises(ValueError, match="invalid workspace"):
        WorkspaceAuthenticator({"../bad": _TOKEN_A})


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_two_workers_share_consistent_state_and_serialize_concurrency(
    tmp_path: Path,
    backend: str,
) -> None:
    db_path = tmp_path / "mw.sqlite3"
    if backend == "postgres":
        dsn = os.environ.get("CAUSIVERN_TEST_POSTGRES_URL")
        if not dsn:
            pytest.skip("requires an empty disposable PostgreSQL database")
        worker1 = PostgresWorkspaceStore(dsn, b"f" * 32)
        worker2 = PostgresWorkspaceStore(dsn, b"f" * 32)
    else:
        worker1 = SqliteWorkspaceStore(db_path)
        worker2 = SqliteWorkspaceStore(db_path)
    try:
        auth = WorkspaceAuthenticator({f"test-{uuid4()}": _TOKEN_A})
        app1 = create_scoped_app(worker1, auth)
        app2 = create_scoped_app(worker2, auth)
        c1 = TestClient(app1)
        c2 = TestClient(app2)

        # Ingest via worker 1, immediately visible on worker 2.
        inc_res = c1.post("/incidents", content=_bundle("mw-inc-1"), headers=_HEAD_A)
        assert inc_res.status_code == 201
        inc_id = inc_res.json()["id"]
        assert [r["id"] for r in c2.get("/incidents", headers=_HEAD_A).json()] == [
            inc_id
        ]

        # Concurrent duplicate start requests with the same idempotency key yield one run.
        idem_key = str(uuid4())

        def start_on(client: TestClient) -> tuple[int, str]:
            res = client.post(
                f"/incidents/{inc_id}/runs",
                json={"idempotency_key": idem_key},
                headers=_HEAD_A,
            )
            return res.status_code, res.json()["id"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(start_on, c1)
            f2 = pool.submit(start_on, c2)
            r1, r2 = f1.result(), f2.result()
        assert sorted([r1[0], r2[0]]) == [200, 202]
        assert r1[1] == r2[1]
        run_id = r1[1]
        history = c2.get(f"/incidents/{inc_id}/runs", headers=_HEAD_A)
        assert history.status_code == 200
        assert [run["id"] for run in history.json()] == [run_id]

        # Concurrent distinct review decisions: exactly one wins, the other gets 409.
        def review_on(client: TestClient, decision: str) -> int:
            res = client.post(
                f"/runs/{run_id}/review",
                json={
                    "revision": 1,
                    "idempotency_key": str(uuid4()),
                    "decision": decision,
                },
                headers=_HEAD_A,
            )
            return res.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            rf1 = pool.submit(review_on, c1, "approve")
            rf2 = pool.submit(review_on, c2, "reject")
            statuses = sorted([rf1.result(), rf2.result()])
        assert statuses == [201, 409]
    finally:
        worker1.close()
        worker2.close()


def test_start_run_replays_when_key_commits_before_awaiting_review_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteWorkspaceStore(tmp_path / "race.sqlite3")
    try:
        client = TestClient(create_scoped_app(store, _auth()))
        inc_id = client.post(
            "/incidents", content=_bundle("race-inc"), headers=_HEAD_A
        ).json()["id"]
        key = str(uuid4())
        first = client.post(
            f"/incidents/{inc_id}/runs",
            json={"idempotency_key": key},
            headers=_HEAD_A,
        )
        assert first.status_code == 202

        # Simulate Worker B observing run_for_key == None just before Worker A commits.
        real_run_for_key = store.run_for_key
        calls = 0

        def racing_run_for_key(workspace_id: str, incident_id: UUID, idem_key: UUID):  # type: ignore[no-untyped-def]
            nonlocal calls
            calls += 1
            if calls == 1:
                return None
            return real_run_for_key(workspace_id, incident_id, idem_key)

        monkeypatch.setattr(store, "run_for_key", racing_run_for_key)
        second = client.post(
            f"/incidents/{inc_id}/runs",
            json={"idempotency_key": key},
            headers=_HEAD_A,
        )
        assert second.status_code == 200
        assert second.json()["id"] == first.json()["id"]
        assert calls == 2

        # A distinct key while awaiting review still returns 409.
        other = client.post(
            f"/incidents/{inc_id}/runs",
            json={"idempotency_key": str(uuid4())},
            headers=_HEAD_A,
        )
        assert other.status_code == 409
    finally:
        store.close()


def test_cross_account_isolation_blocks_every_route(tmp_path: Path) -> None:
    store = SqliteWorkspaceStore(tmp_path / "iso.sqlite3")
    try:
        client = TestClient(create_scoped_app(store, _auth()))
        inc_res = client.post(
            "/incidents", content=_bundle("ws-alpha-only"), headers=_HEAD_A
        )
        assert inc_res.status_code == 201
        inc_id = inc_res.json()["id"]
        run_res = client.post(
            f"/incidents/{inc_id}/runs",
            json={"idempotency_key": str(uuid4())},
            headers=_HEAD_A,
        )
        assert run_res.status_code == 202
        run_id = run_res.json()["id"]

        # Workspace B cannot see, start, export, or review Workspace A's data.
        assert client.get("/incidents", headers=_HEAD_B).json() == []
        assert (
            client.get(f"/incidents/{inc_id}/runs", headers=_HEAD_B).status_code == 404
        )
        assert (
            client.post(
                f"/incidents/{inc_id}/runs",
                json={"idempotency_key": str(uuid4())},
                headers=_HEAD_B,
            ).status_code
            == 404
        )
        assert client.get(f"/runs/{run_id}", headers=_HEAD_B).status_code == 404
        assert client.get(f"/runs/{run_id}/package", headers=_HEAD_B).status_code == 404
        assert (
            client.get(f"/runs/{run_id}/package.md", headers=_HEAD_B).status_code == 404
        )
        assert (
            client.post(
                f"/runs/{run_id}/review",
                json={
                    "revision": 1,
                    "idempotency_key": str(uuid4()),
                    "decision": "reject",
                },
                headers=_HEAD_B,
            ).status_code
            == 404
        )
    finally:
        store.close()


def test_run_request_rejects_secrets_and_arbitrary_endpoints(tmp_path: Path) -> None:
    store = SqliteWorkspaceStore(tmp_path / "strict.sqlite3")
    try:
        client = TestClient(create_scoped_app(store, _auth()))
        inc_id = client.post(
            "/incidents", content=_bundle("strict-inc"), headers=_HEAD_A
        ).json()["id"]
        secret_probe = "synthetic-run-secret-value-999"
        for extra in (
            {"api_key": secret_probe},
            {"base_url": "https://attacker.example.invalid/v1"},
            {"endpoint": "http://169.254.169.254/latest/meta-data"},
            {"provider": "openai"},
        ):
            res = client.post(
                f"/incidents/{inc_id}/runs",
                json={"idempotency_key": str(uuid4()), **extra},
                headers=_HEAD_A,
            )
            assert res.status_code == 422
            assert secret_probe not in res.text
            assert "attacker.example.invalid" not in res.text
    finally:
        store.close()


def test_byok_settings_router_mounts_with_workspace_isolation(tmp_path: Path) -> None:
    store = SqliteWorkspaceStore(tmp_path / "byok.sqlite3")
    vault = EncryptedCredentialVault(os.urandom(32))
    byok = ByokSettingsService(vault)
    try:
        client = TestClient(create_scoped_app(store, _auth(), byok_service=byok))
        key_probe = "synthetic-byok-scoped-00001"
        res = client.put(
            "/settings/providers/groq/credential",
            json={"api_key": key_probe},
            headers=_HEAD_A,
        )
        assert res.status_code == 200
        assert key_probe not in res.text

        # Workspace B sees groq as unconfigured.
        beta = client.get("/settings/providers", headers=_HEAD_B).json()
        beta_groq = next(row for row in beta if row["provider"] == "groq")
        assert beta_groq["credential"]["configured"] is False
        assert byok.pool_for("ws-bravo") is None
        assert vault.metadata("ws-alpha", Provider.GROQ).configured is True
    finally:
        store.close()


def test_legacy_database_and_scoped_revision_endpoints(tmp_path):
    from causivern_api.storage import Storage

    path = tmp_path / "shared.sqlite3"
    legacy = Storage(path)
    legacy.close()
    store = SqliteWorkspaceStore(path)
    try:
        client = TestClient(create_scoped_app(store, _auth()))
        inc = client.post(
            "/incidents", content=_bundle("scope-history"), headers=_HEAD_A
        ).json()["id"]
        run = client.post(
            f"/incidents/{inc}/runs",
            json={"idempotency_key": str(uuid4())},
            headers=_HEAD_A,
        ).json()["id"]
        for endpoint in (
            "trace",
            "events",
            "package?revision=1",
            "package.md?revision=1",
        ):
            assert (
                client.get(f"/runs/{run}/{endpoint}", headers=_HEAD_A).status_code
                == 200
            )
            assert (
                client.get(f"/runs/{run}/{endpoint}", headers=_HEAD_B).status_code
                == 404
            )
        assert (
            client.get(f"/runs/{run}/package?revision=2", headers=_HEAD_A).status_code
            == 404
        )
    finally:
        store.close()


def test_start_run_persists_resumable_checkpoints_when_configured(
    tmp_path: Path,
) -> None:
    from causivern_agent.orchestrator import MemoryCheckpointStore

    store = SqliteWorkspaceStore(tmp_path / "ckpt.sqlite3")
    checkpoints = MemoryCheckpointStore()
    try:
        client = TestClient(create_scoped_app(store, _auth(), checkpoints=checkpoints))
        inc_id = client.post(
            "/incidents", content=_bundle("ckpt-inc"), headers=_HEAD_A
        ).json()["id"]
        key = str(uuid4())
        run_res = client.post(
            f"/incidents/{inc_id}/runs",
            json={"idempotency_key": key},
            headers=_HEAD_A,
        )
        assert run_res.status_code == 202
        run_id = UUID(run_res.json()["id"])
        ckpt = checkpoints.load(run_id, 1)
        assert ckpt is not None
        assert ckpt.completed_steps == (
            "observe",
            "investigate",
            "model_synthesis",
            "finalize",
        )
        replay = client.post(
            f"/incidents/{inc_id}/runs", json={"idempotency_key": key}, headers=_HEAD_A
        )
        assert replay.status_code == 200
        assert replay.json()["id"] == str(run_id)
        review = client.post(
            f"/runs/{run_id}/review",
            json={
                "revision": 1,
                "idempotency_key": str(uuid4()),
                "decision": "request_investigation",
                "feedback": "Check execution evidence",
            },
            headers=_HEAD_A,
        )
        assert review.status_code == 201, review.text
        assert checkpoints.load(run_id, 2) is not None
        trace = client.get(f"/runs/{run_id}/trace?revision=2", headers=_HEAD_A)
        assert trace.status_code == 200
        assert trace.json()["run"]["model_calls"] == 0
        # Feedback must reach the checkpointed rerun, not be dropped on that branch.
        assert any(
            "Feedback-guided read-only search" in event["summary"]
            for event in trace.json()["events"]
        )
    finally:
        store.close()


def test_create_scoped_app_from_env_fails_closed_and_wires_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from causivern_agent.byok import generate_master_key
    from causivern_api.multiworker import create_scoped_app_from_env

    monkeypatch.delenv("CAUSIVERN_WORKSPACE_TOKENS", raising=False)
    with pytest.raises(ValueError, match="CAUSIVERN_WORKSPACE_TOKENS"):
        create_scoped_app_from_env()

    monkeypatch.setenv(
        "CAUSIVERN_WORKSPACE_TOKENS",
        json.dumps({"ws-alpha": _TOKEN_A, "ws-bravo": _TOKEN_B}),
    )
    monkeypatch.setenv("CAUSIVERN_DB_PATH", str(tmp_path / "env.sqlite3"))
    monkeypatch.setenv("CAUSIVERN_VAULT_KEY", generate_master_key())
    monkeypatch.setenv("CAUSIVERN_VAULT_PATH", str(tmp_path / "vault.json"))
    monkeypatch.setenv("CAUSIVERN_CHECKPOINT_DIR", str(tmp_path / "ckpts"))
    policy_file = tmp_path / "policy.json"
    policy_file.write_text(
        json.dumps(
            {
                "ws-alpha": [
                    {
                        "provider": "groq",
                        "free_access_confirmed": True,
                        "calls_per_minute": 5,
                        "daily_calls": 20,
                        "daily_tokens": 50000,
                        "models": [
                            {
                                "model": "openai/gpt-oss-20b",
                                "tier": "fast",
                                "context_tokens": 8192,
                                "max_output_tokens": 256,
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CAUSIVERN_POOL_POLICY_FILE", str(policy_file))

    client = TestClient(create_scoped_app_from_env())
    assert client.get("/health").status_code == 200
    assert client.head("/health").status_code == 200
    assert client.get("/incidents").status_code == 401
    assert client.get("/settings/providers", headers=_HEAD_A).status_code == 200
    cfg_res = client.put(
        "/settings/providers/groq/config",
        headers=_HEAD_A,
        json={
            "free_access_confirmed": True,
            "calls_per_minute": 5,
            "daily_calls": 10,
            "daily_tokens": 20000,
            "models": [
                {
                    "model": "openai/gpt-oss-20b",
                    "tier": "fast",
                    "context_tokens": 8192,
                    "max_output_tokens": 256,
                }
            ],
        },
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["configured"] is True
    inc_id = client.post(
        "/incidents", content=_bundle("env-factory-inc"), headers=_HEAD_A
    ).json()["id"]
    run_res = client.post(
        f"/incidents/{inc_id}/runs",
        json={"idempotency_key": str(uuid4())},
        headers=_HEAD_A,
    )
    assert run_res.status_code == 202
    assert list((tmp_path / "ckpts").glob("*.json"))


def test_scoped_api_uses_shared_durable_pool(tmp_path):
    import httpx
    from causivern_agent.byok import ProviderSettings
    from causivern_agent.model_pool import PoolAccount, PoolModel
    from causivern_agent.orchestrator import MemoryCheckpointStore
    from causivern_agent.quota_store import SqliteQuotaStore

    quota = SqliteQuotaStore(tmp_path / "quotas.db")
    store = SqliteWorkspaceStore(tmp_path / "runs.db")
    model = PoolModel(
        model="openai/gpt-oss-20b",
        tier="fast",
        context_tokens=32768,
        max_output_tokens=512,
    )
    policy = PoolAccount(
        provider=Provider.GROQ,
        free_access_confirmed=True,
        external_redacted_data_approved=True,
        calls_per_minute=10,
        daily_calls=1,
        daily_tokens=50000,
        models=(model,),
    )
    calls = []

    def provider(request):
        calls.append(request.url.host)
        return httpx.Response(
            200,
            json={
                "model": model.model,
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {"summary": "synthetic", "cited_evidence_ids": []}
                            )
                        },
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    service = ByokSettingsService(
        EncryptedCredentialVault(os.urandom(32)),
        approved_accounts={"ws-alpha": (policy,)},
        quota_store=quota,
        transport_factory=lambda _: httpx.MockTransport(provider),
    )
    try:
        service.put_credential(
            "ws-alpha", Provider.GROQ, "synthetic-test-key-1234567890"
        )
        service.configure_provider(
            "ws-alpha",
            ProviderSettings(
                provider=Provider.GROQ,
                free_access_confirmed=True,
                external_redacted_data_approved=True,
                calls_per_minute=10,
                daily_calls=1,
                daily_tokens=50000,
                models=(model,),
            ),
        )
        client = TestClient(
            create_scoped_app(
                store,
                _auth(),
                byok_service=service,
                checkpoints=MemoryCheckpointStore(),
            )
        )
        for n in range(2):
            inc = client.post(
                "/incidents", content=_bundle(f"shared-quota-{n}"), headers=_HEAD_A
            ).json()["id"]
            response = client.post(
                f"/incidents/{inc}/runs",
                json={"idempotency_key": str(uuid4())},
                headers=_HEAD_A,
            )
            assert response.status_code == 202, response.text
            package = client.get(
                f"/runs/{response.json()['id']}/package", headers=_HEAD_A
            ).json()
            if n == 1:
                assert package["completion"] == "partial"
        assert len(calls) == 1
        assert quota.snapshot("ws-alpha:groq").daily_calls == 1
    finally:
        store.close()
        quota.close()


def test_individual_reviewer_principals_record_distinct_actors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tok_alice = "alice-reviewer-token-0001"
    tok_bob = "bob-reviewer-token-00002"
    tok_other = "other-ws-token-00000003"
    monkeypatch.setenv(
        "CAUSIVERN_PRINCIPALS",
        json.dumps(
            [
                {"workspace_id": "ws-alpha", "actor_id": "alice", "token": tok_alice},
                {"workspace_id": "ws-alpha", "actor_id": "bob", "token": tok_bob},
                {"workspace_id": "ws-beta", "actor_id": "carol", "token": tok_other},
            ]
        ),
    )
    auth = WorkspaceAuthenticator.from_env()
    store = SqliteWorkspaceStore(tmp_path / "principals.sqlite3")
    try:
        client = TestClient(create_scoped_app(store, auth))
        h_alice = {"Authorization": f"Bearer {tok_alice}"}
        h_bob = {"Authorization": f"Bearer {tok_bob}"}
        h_carol = {"Authorization": f"Bearer {tok_other}"}

        inc_id = client.post(
            "/incidents", content=_bundle("principal-inc"), headers=h_alice
        ).json()["id"]
        run_id = client.post(
            f"/incidents/{inc_id}/runs",
            json={"idempotency_key": str(uuid4())},
            headers=h_alice,
        ).json()["id"]

        # Unauthenticated malformed review bodies must return 401, not 422.
        unauth_bad = client.post(
            f"/runs/{run_id}/review",
            json={"revision": "bad"},
        )
        assert unauth_bad.status_code == 401

        # Bob reusing Alice's idempotency key with the same payload must conflict.
        dup_key = str(uuid4())
        r1 = client.post(
            f"/runs/{run_id}/review",
            json={
                "revision": 1,
                "idempotency_key": dup_key,
                "decision": "request_investigation",
                "feedback": "Check 'OOMKilled' logs",
            },
            headers=h_alice,
        )
        assert r1.status_code == 201
        assert r1.json()["actor_id"] == "alice"

        reused_by_bob = client.post(
            f"/runs/{run_id}/review",
            json={
                "revision": 1,
                "idempotency_key": dup_key,
                "decision": "request_investigation",
                "feedback": "Check 'OOMKilled' logs",
            },
            headers=h_bob,
        )
        assert reused_by_bob.status_code == 409

        # Same reviewer replaying their own key and payload succeeds idempotently.
        replay_alice = client.post(
            f"/runs/{run_id}/review",
            json={
                "revision": 1,
                "idempotency_key": dup_key,
                "decision": "request_investigation",
                "feedback": "Check 'OOMKilled' logs",
            },
            headers=h_alice,
        )
        assert replay_alice.status_code == 201
        assert replay_alice.json()["actor_id"] == "alice"

        # Bob shares ws-alpha and cannot spoof actor_id.
        spoof = client.post(
            f"/runs/{run_id}/review",
            json={
                "revision": 2,
                "idempotency_key": str(uuid4()),
                "decision": "approve",
                "actor_id": "alice",
            },
            headers=h_bob,
        )
        assert spoof.status_code == 422

        r2 = client.post(
            f"/runs/{run_id}/review",
            json={
                "revision": 2,
                "idempotency_key": str(uuid4()),
                "decision": "approve",
            },
            headers=h_bob,
        )
        assert r2.status_code == 201
        assert r2.json()["actor_id"] == "bob"

        # Carol in ws-beta cannot access ws-alpha's run.
        assert client.get(f"/runs/{run_id}", headers=h_carol).status_code == 404
    finally:
        store.close()
