"""Offline tests for the BYOK encrypted vault, settings service and FastAPI router."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import stat
from pathlib import Path

import httpx
import pytest
from causivern_agent.budget import RunBudget
from causivern_agent.byok import (
    ByokError,
    ByokSettingsService,
    EncryptedCredentialVault,
    FileCredentialStore,
    MemoryCredentialStore,
    ProviderSettings,
    generate_master_key,
    load_master_key_from_env,
)
from causivern_agent.model_config import Provider
from causivern_agent.model_gateway import Message
from causivern_agent.model_pool import PoolAccount, PoolModel
from causivern_api.settings_api import (
    create_settings_router,
    install_safe_validation_handler,
)
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

_KEY_A = "synthetic-byok-alpha-000000000000001"
_KEY_B = "synthetic-byok-bravo-000000000000002"
_KEY_GEMINI = "synthetic-byok-gemini-000000000000003"


class _TinyReply(BaseModel):
    answer: str


def _master_key() -> bytes:
    return os.urandom(32)


def _model(
    model_id: str = "openai/gpt-oss-20b",
    tier: str = "fast",
    *,
    context_tokens: int = 8192,
    max_output_tokens: int = 256,
) -> PoolModel:
    return PoolModel(
        model=model_id,
        tier=tier,  # type: ignore[arg-type]
        context_tokens=context_tokens,
        max_output_tokens=max_output_tokens,
    )


def _service(vault, **kwargs):
    trusted = kwargs.get("trusted_custom_endpoints", ())
    accounts = [
        PoolAccount(
            provider=Provider.GROQ,
            free_access_confirmed=True,
            calls_per_minute=100,
            daily_calls=100,
            daily_tokens=1_000_000,
            models=(_model(),),
        ),
        PoolAccount(
            provider=Provider.GEMINI,
            free_access_confirmed=True,
            calls_per_minute=100,
            daily_calls=100,
            daily_tokens=1_000_000,
            models=(_model("gemini-3.1-flash-lite"),),
        ),
    ]
    if trusted:
        accounts.append(
            PoolAccount(
                provider=Provider.COMPATIBLE,
                base_url=trusted[0],
                key_env="COMPATIBLE_VAULT_KEY_COMPATIBLE",
                approved_custom_endpoints=trusted,
                free_access_confirmed=True,
                calls_per_minute=100,
                daily_calls=100,
                daily_tokens=1_000_000,
                models=(_model("custom-free"),),
            )
        )
    return ByokSettingsService(
        vault,
        approved_accounts={
            ws: tuple(accounts) for ws in ("ws-a", "ws-b", "ws-alpha", "ws-beta")
        },
        **kwargs,
    )


def _chat_response(model_id: str, answer: str = "ok") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model_id,
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": json.dumps({"answer": answer})},
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8},
        },
        headers={"Content-Type": "application/json"},
    )


def test_master_key_env_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    encoded = generate_master_key()
    monkeypatch.setenv("CAUSIVERN_VAULT_KEY", encoded)
    assert load_master_key_from_env() == __import__("base64").urlsafe_b64decode(encoded)

    bad = "not-a-valid-key"
    monkeypatch.setenv("CAUSIVERN_VAULT_KEY", bad)
    with pytest.raises(ByokError) as exc:
        load_master_key_from_env()
    assert str(exc.value) == "invalid_master_key"
    assert bad not in str(exc.value)

    monkeypatch.delenv("CAUSIVERN_VAULT_KEY", raising=False)
    with pytest.raises(ByokError, match="missing_master_key"):
        load_master_key_from_env()


def test_vault_write_only_rotation_delete_and_aad_binding() -> None:
    store = MemoryCredentialStore()
    master = _master_key()
    vault = EncryptedCredentialVault(master, store)

    meta1 = vault.put_secret("ws-alpha", Provider.GROQ, _KEY_A)
    assert meta1.configured is True
    assert meta1.source == "vault"
    assert meta1.revision == 1
    assert _KEY_A not in meta1.model_dump_json()
    assert _KEY_A not in repr(vault)

    raw_record = store.get("ws-alpha", Provider.GROQ)
    assert raw_record is not None
    assert _KEY_A not in raw_record.model_dump_json()

    meta2 = vault.put_secret("ws-alpha", Provider.GROQ, _KEY_B)
    assert meta2.revision == 2
    assert (
        vault.resolve_secret("ws-alpha", Provider.GROQ, allowed_env_vars=frozenset())
        == _KEY_B
    )

    # Swapping ciphertext to another workspace or provider must fail authentication.
    store.put("ws-beta", Provider.GROQ, raw_record)
    with pytest.raises(ByokError, match="credential_store_corrupt"):
        vault.resolve_secret("ws-beta", Provider.GROQ, allowed_env_vars=frozenset())

    store.put("ws-alpha", Provider.NVIDIA, raw_record)
    with pytest.raises(ByokError, match="credential_store_corrupt"):
        vault.resolve_secret("ws-alpha", Provider.NVIDIA, allowed_env_vars=frozenset())

    # Wrong master key must fail cleanly without leaking material.
    wrong_vault = EncryptedCredentialVault(_master_key(), store)
    with pytest.raises(ByokError, match="credential_store_corrupt"):
        wrong_vault.resolve_secret(
            "ws-alpha", Provider.GROQ, allowed_env_vars=frozenset()
        )

    assert vault.delete("ws-alpha", Provider.GROQ) is True
    assert vault.delete("ws-alpha", Provider.GROQ) is False
    assert vault.metadata("ws-alpha", Provider.GROQ).configured is False


def test_file_store_permissions_restart_and_safety(tmp_path: Path) -> None:
    master = _master_key()
    vault_dir = tmp_path / "secure"
    vault_path = vault_dir / "vault.json"

    store = FileCredentialStore(vault_path)
    vault = EncryptedCredentialVault(master, store)
    vault.put_secret("ws-one", Provider.GROQ, _KEY_A)

    assert vault_path.exists()
    assert stat.S_IMODE(vault_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(vault_dir.stat().st_mode) == 0o700
    assert _KEY_A not in vault_path.read_text(encoding="utf-8")

    # Restart recovery from disk with a fresh store & vault instance.
    reloaded = EncryptedCredentialVault(master, FileCredentialStore(vault_path))
    assert (
        reloaded.resolve_secret("ws-one", Provider.GROQ, allowed_env_vars=frozenset())
        == _KEY_A
    )

    # Reject overly permissive file mode.
    os.chmod(vault_path, 0o644)
    with pytest.raises(ByokError, match="credential_store_unsafe_path"):
        FileCredentialStore(vault_path)
    os.chmod(vault_path, 0o600)

    # Reject symlinked vault file and symlinked parent directory.
    link_path = tmp_path / "link.json"
    link_path.symlink_to(vault_path)
    with pytest.raises(ByokError, match="credential_store_unsafe_path"):
        FileCredentialStore(link_path)

    link_dir = tmp_path / "linkdir"
    link_dir.symlink_to(vault_dir)
    with pytest.raises(ByokError, match="credential_store_unsafe_path"):
        FileCredentialStore(link_dir / "vault.json")

    # Reject traversal segments and malformed JSON.
    with pytest.raises(ByokError, match="credential_store_unsafe_path"):
        FileCredentialStore(vault_dir / ".." / "vault.json")

    corrupt_path = tmp_path / "corrupt.json"
    corrupt_path.write_text(
        '{"version": 1, "entries": {"ws": "oops"}}', encoding="utf-8"
    )
    os.chmod(corrupt_path, 0o600)
    corrupt_store = FileCredentialStore(corrupt_path)
    with pytest.raises(ByokError, match="credential_store_corrupt"):
        corrupt_store.get("ws", Provider.GROQ)


def test_env_reference_allowlist_and_cross_provider_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", _KEY_A)
    monkeypatch.setenv("GEMINI_API_KEY", _KEY_GEMINI)
    monkeypatch.setenv("CAUSIVERN_VAULT_KEY", generate_master_key())

    vault = EncryptedCredentialVault(_master_key())
    allowed = frozenset({"GROQ_API_KEY", "GEMINI_API_KEY"})
    service = _service(
        vault, allowed_env_vars=allowed, workspace_env_vars={"ws-a": allowed}
    )

    meta = service.bind_env_reference("ws-a", Provider.GROQ, "GROQ_API_KEY")
    assert meta.source == "env"
    assert meta.env_var == "GROQ_API_KEY"
    assert _KEY_A not in meta.model_dump_json()

    with pytest.raises(ByokError, match="env_reference_not_allowed"):
        service.bind_env_reference("ws-a", Provider.GROQ, "GEMINI_API_KEY")

    with pytest.raises(ByokError, match="env_reference_not_allowed"):
        service.bind_env_reference("ws-a", Provider.GROQ, "CAUSIVERN_VAULT_KEY")


def test_custom_endpoint_and_free_tier_guards() -> None:
    vault = EncryptedCredentialVault(_master_key())
    trusted = ("https://llm.example.org/v1",)
    service = _service(vault, trusted_custom_endpoints=trusted)
    service.put_credential("ws-a", Provider.GROQ, _KEY_A)
    service.put_credential("ws-a", Provider.COMPATIBLE, _KEY_B)

    # Untrusted custom endpoint is rejected.
    with pytest.raises(ByokError, match="custom_endpoint_not_trusted"):
        service.configure_provider(
            "ws-a",
            ProviderSettings(
                provider=Provider.COMPATIBLE,
                base_url="https://untrusted.example.org/v1",
                free_access_confirmed=True,
                models=(_model("custom-free"),),
            ),
        )

    # Built-in provider key cannot be redirected to a custom endpoint even if trusted.
    with pytest.raises(ByokError, match="custom_endpoint_not_trusted"):
        service.configure_provider(
            "ws-a",
            ProviderSettings(
                provider=Provider.GROQ,
                base_url=trusted[0],
                free_access_confirmed=True,
                models=(_model("openai/gpt-oss-20b"),),
            ),
        )

    # OpenRouter requires :free model IDs.
    with pytest.raises(ByokError, match="invalid_provider_config"):
        service.configure_provider(
            "ws-a",
            ProviderSettings(
                provider=Provider.OPENROUTER,
                free_access_confirmed=True,
                models=(_model("openai/gpt-4o"),),
            ),
        )

    # Trusted compatible endpoint succeeds and resolves only compatible key.
    status = service.configure_provider(
        "ws-a",
        ProviderSettings(
            provider=Provider.COMPATIBLE,
            base_url=trusted[0],
            free_access_confirmed=True,
            models=(_model("custom-free"),),
        ),
    )
    assert status.configured is True
    pool = service.pool_for("ws-a")
    assert pool is not None
    resolver = service.credential_resolver_for("ws-a")
    assert resolver(pool.routes[0].gateway.profile) == _KEY_B

    # Unconfirmed free access blocks resolution even with a stored key.
    service.configure_provider(
        "ws-a",
        ProviderSettings(
            provider=Provider.GROQ,
            free_access_confirmed=False,
            models=(_model("openai/gpt-oss-20b"),),
        ),
    )
    groq_route = next(
        r
        for r in service.pool_for("ws-a").routes  # type: ignore[union-attr]
        if r.gateway.profile.provider == Provider.GROQ
    )
    with pytest.raises(ByokError, match="free_access_not_confirmed"):
        resolver(groq_route.gateway.profile)


def test_pool_integration_isolation_failover_and_quota_preservation() -> None:
    seen_auth: dict[str, list[str]] = {}

    def transport_factory(profile: object) -> httpx.AsyncBaseTransport:
        provider_name = profile.provider.value  # type: ignore[attr-defined]
        model_id = profile.model  # type: ignore[attr-defined]

        def handler(request: httpx.Request) -> httpx.Response:
            seen_auth.setdefault(provider_name, []).append(
                request.headers.get("Authorization", "")
            )
            if provider_name == "groq":
                return httpx.Response(
                    429,
                    headers={"Retry-After": "60"},
                    json={"error": "rate_limited"},
                )
            return _chat_response(model_id, answer="recovered")

        return httpx.MockTransport(handler)

    vault = EncryptedCredentialVault(_master_key())
    service = _service(vault, transport_factory=transport_factory)

    service.put_credential("ws-a", Provider.GROQ, _KEY_A)
    service.put_credential("ws-a", Provider.GEMINI, _KEY_GEMINI)
    service.put_credential("ws-b", Provider.GROQ, _KEY_B)

    service.configure_provider(
        "ws-a",
        ProviderSettings(
            provider=Provider.GROQ,
            free_access_confirmed=True,
            daily_calls=10,
            models=(_model("openai/gpt-oss-20b", "fast"),),
        ),
    )
    service.configure_provider(
        "ws-a",
        ProviderSettings(
            provider=Provider.GEMINI,
            free_access_confirmed=True,
            daily_calls=10,
            models=(_model("gemini-3.1-flash-lite", "fast"),),
        ),
    )
    service.configure_provider(
        "ws-b",
        ProviderSettings(
            provider=Provider.GROQ,
            free_access_confirmed=True,
            daily_calls=10,
            models=(_model("openai/gpt-oss-20b", "fast"),),
        ),
    )

    pool_a = service.pool_for("ws-a")
    pool_b = service.pool_for("ws-b")
    assert pool_a is not None and pool_b is not None and pool_a is not pool_b

    budget = RunBudget(max_calls=4, max_tokens=16_000, max_seconds=30)
    result = asyncio.run(
        pool_a.complete(
            (Message(role="user", content="ping"),),
            _TinyReply,
            budget,
            prompt_version="byok-test-v1",
            data_kind="synthetic",
            task="fast",
        )
    )
    assert result.usage.provider == Provider.GEMINI
    assert result.value.answer == "recovered"
    assert seen_auth["groq"] == [f"Bearer {_KEY_A}"]
    assert seen_auth["gemini"] == [f"Bearer {_KEY_GEMINI}"]

    # Workspace B's Groq account is unaffected by workspace A's 429 cooldown.
    status_a = {s.provider: s for s in service.list_providers("ws-a")}
    status_b = {s.provider: s for s in service.list_providers("ws-b")}
    assert status_a[Provider.GROQ].cooldown_seconds > 0
    assert status_a[Provider.GEMINI].daily_calls == 1
    assert status_b[Provider.GROQ].cooldown_seconds == 0
    assert status_b[Provider.GROQ].daily_calls == 0

    # Reconfiguring a provider must preserve consumed quota and active cooldown.
    updated = service.configure_provider(
        "ws-a",
        ProviderSettings(
            provider=Provider.GEMINI,
            free_access_confirmed=True,
            daily_calls=20,
            models=(_model("gemini-3.1-flash-lite", "fast"),),
        ),
    )
    assert updated.daily_calls == 1
    after = {s.provider: s for s in service.list_providers("ws-a")}
    assert after[Provider.GROQ].cooldown_seconds > 0

    serialized = json.dumps([s.model_dump(mode="json") for s in after.values()])
    for secret in (_KEY_A, _KEY_B, _KEY_GEMINI):
        assert secret not in serialized


def test_discovery_uses_workspace_credential_and_hides_errors() -> None:
    seen_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("Authorization", ""))
        if request.headers.get("Authorization") == f"Bearer {_KEY_B}":
            return httpx.Response(401, json={"error": f"bad key {_KEY_B}"})
        return httpx.Response(
            200,
            json={"data": [{"id": "openai/gpt-oss-20b", "context_window": 131072}]},
        )

    vault = EncryptedCredentialVault(_master_key())
    service = _service(
        vault,
        discovery_transport_factory=lambda _provider: httpx.MockTransport(handler),
    )
    service.put_credential("ws-a", Provider.GROQ, _KEY_A)
    service.put_credential("ws-b", Provider.GROQ, _KEY_B)

    models = asyncio.run(
        service.discover_provider_models(
            "ws-a", Provider.GROQ, free_access_confirmed=True
        )
    )
    assert [m.id for m in models] == ["openai/gpt-oss-20b"]
    assert seen_headers[0] == f"Bearer {_KEY_A}"

    with pytest.raises(ByokError) as exc:
        asyncio.run(
            service.discover_provider_models(
                "ws-b", Provider.GROQ, free_access_confirmed=True
            )
        )
    assert _KEY_B not in str(exc.value)
    assert str(exc.value) == "catalog_http_401"


def test_settings_api_auth_isolation_and_no_secret_echo(
    caplog: pytest.LogCaptureFixture,
) -> None:
    tokens = {"tok-alpha": "ws-alpha", "tok-beta": "ws-beta"}

    def require_workspace(authorization: str | None = Header(default=None)) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="missing_token")
        token = authorization.removeprefix("Bearer ").strip()
        ws = tokens.get(token)
        if not ws:
            raise HTTPException(status_code=401, detail="invalid_token")
        return ws

    vault = EncryptedCredentialVault(_master_key())
    service = _service(
        vault,
        discovery_transport_factory=lambda _p: httpx.MockTransport(
            lambda _r: httpx.Response(
                200, json={"data": [{"id": "openai/gpt-oss-20b"}]}
            )
        ),
    )
    app = FastAPI()
    install_safe_validation_handler(app)
    app.include_router(create_settings_router(service, require_workspace))
    client = TestClient(app)

    # Unauthenticated calls fail closed.
    assert client.get("/settings/providers").status_code == 401

    alpha_headers = {"Authorization": "Bearer tok-alpha"}
    beta_headers = {"Authorization": "Bearer tok-beta"}

    with caplog.at_level(logging.DEBUG):
        put_res = client.put(
            "/settings/providers/groq/credential",
            headers=alpha_headers,
            json={"api_key": _KEY_A},
        )
        assert put_res.status_code == 200
        assert put_res.headers["cache-control"] == "no-store"
        assert _KEY_A not in put_res.text
        assert put_res.json()["configured"] is True

        # Alpha cannot pass workspace_id to target beta.
        spoof = client.put(
            "/settings/providers/groq/credential",
            headers=alpha_headers,
            json={"api_key": _KEY_A, "workspace_id": "ws-beta"},
        )
        assert spoof.status_code == 422
        assert _KEY_A not in spoof.text

        # Malformed credential never echoes submitted value in 422.
        bad_key = "synthetic\ncontrol-char-secret-999"
        bad_res = client.put(
            "/settings/providers/groq/credential",
            headers=alpha_headers,
            json={"api_key": bad_key},
        )
        assert bad_res.status_code == 422
        assert bad_key not in bad_res.text
        assert "control-char-secret-999" not in bad_res.text

        # Beta cannot see or delete Alpha's credential.
        beta_list = client.get("/settings/providers", headers=beta_headers)
        assert beta_list.status_code == 200
        beta_groq = next(x for x in beta_list.json() if x["provider"] == "groq")
        assert beta_groq["credential"]["configured"] is False

        beta_del = client.delete(
            "/settings/providers/groq/credential", headers=beta_headers
        )
        assert beta_del.status_code == 200
        assert beta_del.json()["deleted"] is False

        # Discovery uses Alpha's stored credential and returns catalog only.
        disc = client.post(
            "/settings/providers/groq/discover?free_access_confirmed=true",
            headers=alpha_headers,
        )
        assert disc.status_code == 200
        assert disc.json()["models"][0]["id"] == "openai/gpt-oss-20b"
        assert _KEY_A not in disc.text

        # Configure provider through HTTP API.
        cfg_res = client.put(
            "/settings/providers/groq/config",
            headers=alpha_headers,
            json={
                "free_access_confirmed": True,
                "daily_calls": 15,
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
        assert cfg_res.json()["free_access_confirmed"] is True
        assert cfg_res.json()["daily_calls_limit"] == 15

        # Delete removes credential cleanly.
        del_res = client.delete(
            "/settings/providers/groq/credential", headers=alpha_headers
        )
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True

        # Ensure discovery fails cleanly with 404 after deletion.
        missing = client.post(
            "/settings/providers/groq/discover?free_access_confirmed=true",
            headers=alpha_headers,
        )
        assert missing.status_code == 404

    assert _KEY_A not in caplog.text
    assert _KEY_B not in caplog.text


def test_server_policy_blocks_paid_models_and_unapproved_data():
    service = _service(EncryptedCredentialVault(_master_key()))
    with pytest.raises(ByokError, match="provider_not_approved"):
        service.configure_provider(
            "ws-a",
            ProviderSettings(
                provider=Provider.GROQ,
                free_access_confirmed=True,
                models=(_model("paid-model"),),
            ),
        )
    with pytest.raises(ByokError, match="provider_not_approved"):
        service.configure_provider(
            "ws-a",
            ProviderSettings(
                provider=Provider.GROQ,
                free_access_confirmed=True,
                external_redacted_data_approved=True,
                models=(_model(),),
            ),
        )


def test_settings_restore_and_endpoint_binding(tmp_path):
    key = _master_key()
    path = tmp_path / "vault.json"
    service = _service(
        EncryptedCredentialVault(key, FileCredentialStore(path)),
        trusted_custom_endpoints=("https://one.example/v1",),
    )
    service.put_credential("ws-a", Provider.COMPATIBLE, _KEY_A)
    service.configure_provider(
        "ws-a",
        ProviderSettings(
            provider=Provider.COMPATIBLE,
            base_url="https://one.example/v1",
            free_access_confirmed=True,
            models=(_model("custom-free"),),
        ),
    )
    restored = _service(
        EncryptedCredentialVault(key, FileCredentialStore(path)),
        trusted_custom_endpoints=("https://one.example/v1",),
    )
    pool = restored.pool_for("ws-a")
    assert pool is not None
    assert (
        restored.credential_resolver_for("ws-a")(pool.routes[0].gateway.profile)
        == _KEY_A
    )
    with pytest.raises(ByokError, match="custom_endpoint_not_trusted"):
        EncryptedCredentialVault(key, FileCredentialStore(path)).resolve_secret(
            "ws-a",
            Provider.COMPATIBLE,
            allowed_env_vars=frozenset(),
            endpoint="https://two.example/v1",
        )


def test_default_env_and_discovery_are_denied():
    service = ByokSettingsService(EncryptedCredentialVault(_master_key()))
    with pytest.raises(ByokError, match="env_reference_not_allowed"):
        service.bind_env_reference("ws-a", Provider.GROQ, "GROQ_API_KEY")
    with pytest.raises(ByokError, match="free_access_not_confirmed"):
        asyncio.run(service.discover_provider_models("ws-a", Provider.GROQ))
    with pytest.raises(ByokError, match="invalid_credential"):
        service.put_credential("ws-a", Provider.GROQ, "démo-key")


def test_pool_reconfiguration_cannot_discard_an_active_request():
    from causivern_agent.model_pool import PoolUnavailable

    async def exercise():
        entered, release = asyncio.Event(), asyncio.Event()

        async def handler(request):
            entered.set()
            await release.wait()
            return _chat_response("openai/gpt-oss-20b")

        service = _service(
            EncryptedCredentialVault(_master_key()),
            transport_factory=lambda _: httpx.MockTransport(handler),
        )
        service.put_credential("ws-a", Provider.GROQ, _KEY_A)
        config = ProviderSettings(
            provider=Provider.GROQ, free_access_confirmed=True, models=(_model(),)
        )
        service.configure_provider("ws-a", config)
        pool = service.pool_for("ws-a")
        assert pool is not None

        async def call():
            return await pool.complete(
                (Message(role="user", content="ping"),),
                _TinyReply,
                RunBudget(4, 16000, 30),
                prompt_version="test",
                data_kind="synthetic",
            )

        running = asyncio.create_task(call())
        await entered.wait()
        with pytest.raises(ByokError, match="provider_busy"):
            service.configure_provider("ws-a", config)
        release.set()
        await running
        service.configure_provider("ws-a", config)
        assert service.provider_status("ws-a", Provider.GROQ).daily_calls == 1
        with pytest.raises(PoolUnavailable):
            await call()

    asyncio.run(exercise())


def test_master_key_reference_always_denied(monkeypatch):
    monkeypatch.setenv("CAUSIVERN_VAULT_KEY", generate_master_key())
    service = ByokSettingsService(
        EncryptedCredentialVault(_master_key()),
        workspace_env_vars={"ws-a": frozenset({"CAUSIVERN_VAULT_KEY"})},
    )
    with pytest.raises(ByokError, match="env_reference_not_allowed"):
        service.bind_env_reference("ws-a", Provider.GROQ, "CAUSIVERN_VAULT_KEY")


def test_concurrent_vault_revisions(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "vault.json"
    master = _master_key()
    first = EncryptedCredentialVault(master, FileCredentialStore(path))
    second = EncryptedCredentialVault(master, FileCredentialStore(path))
    with ThreadPoolExecutor(max_workers=2) as executor:
        revisions = list(
            executor.map(
                lambda vault: (
                    vault.put_secret("ws-one", Provider.GROQ, _KEY_A).revision
                ),
                (first, second),
            )
        )
    assert sorted(revisions) == [1, 2]
