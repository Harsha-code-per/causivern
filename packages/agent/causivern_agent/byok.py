"""Server-side BYOK encrypted credential vault and per-workspace ModelPool settings.

Credentials are write-only from external callers, encrypted at rest with
AES-256-GCM bound to (workspace_id, provider, key_version), and never returned
in metadata, status views, exceptions, or logs.
"""

from __future__ import annotations

import base64
import binascii
import fcntl
import json
import os
import re
import stat
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal, Protocol

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .model_catalog import CatalogError, CatalogModel, discover_models
from .model_config import (
    DEFAULT_ENDPOINTS,
    DEFAULT_KEYS,
    ModelProfile,
    Provider,
    validate_endpoint,
)
from .model_pool import ModelPool, PoolAccount, PoolConfig, PoolModel
from .quota_store import RelationalQuotaStore

_WORKSPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,127}$")
_MASTER_KEY_BYTES = 32
_NONCE_BYTES = 12
_MAX_SECRET_LENGTH = 2048
_KEY_VERSION = 1

Positive = Annotated[int, Field(gt=0)]


class ByokError(ValueError):
    """Safe domain error carrying a short code without secret or raw input values."""


def generate_master_key() -> str:
    """Return a URL-safe base64-encoded 256-bit key for CAUSIVERN_VAULT_KEY."""
    return base64.urlsafe_b64encode(os.urandom(_MASTER_KEY_BYTES)).decode("ascii")


def _decode_master_key(encoded: str) -> bytes:
    if not isinstance(encoded, str) or not encoded.strip():
        raise ByokError("invalid_master_key")
    try:
        raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
    except (ValueError, UnicodeEncodeError, binascii.Error):
        raise ByokError("invalid_master_key") from None
    if len(raw) != _MASTER_KEY_BYTES:
        raise ByokError("invalid_master_key")
    return raw


def load_master_key_from_env(env_var: str = "CAUSIVERN_VAULT_KEY") -> bytes:
    """Load and validate a 32-byte base64url master key from the environment."""
    if not _ENV_NAME_RE.fullmatch(env_var):
        raise ByokError("invalid_master_key_env")
    value = os.getenv(env_var)
    if value is None:
        raise ByokError("missing_master_key")
    return _decode_master_key(value)


def _validate_workspace_id(workspace_id: str) -> str:
    if (
        not isinstance(workspace_id, str)
        or not _WORKSPACE_RE.fullmatch(workspace_id)
        or ".." in workspace_id
    ):
        raise ByokError("invalid_workspace")
    return workspace_id


def _validate_secret(secret: str) -> str:
    if not isinstance(secret, str):
        raise ByokError("invalid_credential")
    if (
        not secret
        or not secret.strip()
        or len(secret) > _MAX_SECRET_LENGTH
        or not secret.isascii()
        or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in secret)
    ):
        raise ByokError("invalid_credential")
    return secret


def _validate_env_binding(
    provider: Provider,
    env_var: str,
    allowed_env_vars: frozenset[str],
) -> str:
    if not isinstance(env_var, str) or not _ENV_NAME_RE.fullmatch(env_var):
        raise ByokError("env_reference_not_allowed")
    if env_var == "CAUSIVERN_VAULT_KEY" or (
        env_var in DEFAULT_KEYS.values() and env_var != DEFAULT_KEYS.get(provider)
    ):
        raise ByokError("env_reference_not_allowed")
    if env_var not in allowed_env_vars:
        raise ByokError("env_reference_not_allowed")
    return env_var


def _aad(
    workspace_id: str, provider: Provider, key_version: int, endpoint: str | None = None
) -> bytes:
    return json.dumps(
        ["causivern-byok-v1", workspace_id, provider.value, key_version]
        + ([endpoint] if endpoint is not None else []),
        separators=(",", ":"),
    ).encode("utf-8")


def _as_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class CredentialMetadata(BaseModel):
    """Non-secret metadata describing a stored credential binding."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    workspace_id: str
    provider: Provider
    configured: bool
    source: Literal["vault", "env"] | None = None
    env_var: str | None = None
    revision: int = 0
    updated_at: str | None = None


class CredentialRecord(BaseModel):
    """Internal persistence record containing ciphertext or env reference only."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    source: Literal["vault", "env"]
    nonce_b64: str | None = None
    ciphertext_b64: str | None = None
    endpoint: str | None = None
    env_var: str | None = None
    key_version: int = _KEY_VERSION
    revision: Positive = 1
    updated_at: str


class CredentialStore(Protocol):
    def get(self, workspace_id: str, provider: Provider) -> CredentialRecord | None: ...

    def put(
        self, workspace_id: str, provider: Provider, record: CredentialRecord
    ) -> CredentialRecord: ...

    def delete(self, workspace_id: str, provider: Provider) -> bool: ...

    def list_workspace(self, workspace_id: str) -> dict[Provider, CredentialRecord]: ...

    def get_configs(self, workspace_id: str) -> list[dict[str, object]]: ...

    def put_configs(
        self,
        workspace_id: str,
        configs: list[dict[str, object]],
        *,
        expected: list[dict[str, object]] | None = None,
    ) -> None: ...


class MemoryCredentialStore:
    """Thread-safe in-memory store for tests and ephemeral local runs."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._entries: dict[tuple[str, str], CredentialRecord] = {}
        self._configs: dict[str, list[dict[str, object]]] = {}

    def get(self, workspace_id: str, provider: Provider) -> CredentialRecord | None:
        with self._lock:
            return self._entries.get((workspace_id, provider.value))

    def put(
        self, workspace_id: str, provider: Provider, record: CredentialRecord
    ) -> CredentialRecord:
        with self._lock:
            old = self._entries.get((workspace_id, provider.value))
            record = record.model_copy(
                update={"revision": old.revision + 1 if old else 1}
            )
            self._entries[(workspace_id, provider.value)] = record
            return record

    def delete(self, workspace_id: str, provider: Provider) -> bool:
        with self._lock:
            return self._entries.pop((workspace_id, provider.value), None) is not None

    def list_workspace(self, workspace_id: str) -> dict[Provider, CredentialRecord]:
        with self._lock:
            return {
                Provider(prov): record
                for (ws, prov), record in self._entries.items()
                if ws == workspace_id
            }

    def get_configs(self, workspace_id: str) -> list[dict[str, object]]:
        with self._lock:
            return list(self._configs.get(workspace_id, []))

    def put_configs(
        self,
        workspace_id: str,
        configs: list[dict[str, object]],
        *,
        expected: list[dict[str, object]] | None = None,
    ) -> None:
        with self._lock:
            if expected is not None and self._configs.get(workspace_id, []) != expected:
                raise ByokError("provider_busy")
            self._configs[workspace_id] = list(configs)


class DocumentCredentialStore:
    def _load(self) -> dict[str, dict[str, dict[str, object]]]:
        raise NotImplementedError

    def _save(self, entries: dict[str, dict[str, dict[str, object]]]) -> None:
        raise NotImplementedError

    def _transaction(self, *, read_only: bool = False) -> AbstractContextManager[None]:
        raise NotImplementedError

    def get_configs(self, workspace_id: str) -> list[dict[str, object]]:
        with self._transaction(read_only=True):
            raw = (
                self._load()
                .get("__settings__", {})
                .get(workspace_id, {})
                .get("configs", [])
            )
            if not isinstance(raw, list) or not all(
                isinstance(item, dict) for item in raw
            ):
                raise ByokError("credential_store_corrupt")
            return raw

    def put_configs(
        self,
        workspace_id: str,
        configs: list[dict[str, object]],
        *,
        expected: list[dict[str, object]] | None = None,
    ) -> None:
        with self._transaction():
            entries = self._load()
            settings = entries.setdefault("__settings__", {})
            if (
                expected is not None
                and settings.get(workspace_id, {}).get("configs", []) != expected
            ):
                raise ByokError("provider_busy")
            settings[workspace_id] = {"configs": configs}
            self._save(entries)

    def get(self, workspace_id: str, provider: Provider) -> CredentialRecord | None:
        with self._transaction(read_only=True):
            raw = self._load().get(workspace_id, {}).get(provider.value)
            if raw is None:
                return None
            try:
                return CredentialRecord.model_validate(raw)
            except ValidationError:
                raise ByokError("credential_store_corrupt") from None

    def put(
        self, workspace_id: str, provider: Provider, record: CredentialRecord
    ) -> CredentialRecord:
        with self._transaction():
            entries = self._load()
            bucket = entries.setdefault(workspace_id, {})
            old = bucket.get(provider.value)
            record = record.model_copy(
                update={
                    "revision": CredentialRecord.model_validate(old).revision + 1
                    if old
                    else 1
                }
            )
            bucket[provider.value] = record.model_dump(mode="json")
            self._save(entries)
            return record

    def delete(self, workspace_id: str, provider: Provider) -> bool:
        with self._transaction():
            entries = self._load()
            bucket = entries.get(workspace_id)
            if not bucket or provider.value not in bucket:
                return False
            del bucket[provider.value]
            if not bucket:
                del entries[workspace_id]
            self._save(entries)
            return True

    def list_workspace(self, workspace_id: str) -> dict[Provider, CredentialRecord]:
        with self._transaction(read_only=True):
            bucket = self._load().get(workspace_id, {})
            result: dict[Provider, CredentialRecord] = {}
            for raw_provider, raw_record in bucket.items():
                try:
                    provider = Provider(raw_provider)
                    result[provider] = CredentialRecord.model_validate(raw_record)
                except (ValueError, ValidationError):
                    raise ByokError("credential_store_corrupt") from None
            return result


class FileCredentialStore(DocumentCredentialStore):
    """Atomic single-file encrypted credential store with owner-only permissions."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        if not self._path.name or self._path.name in (".", ".."):
            raise ByokError("credential_store_unsafe_path")
        if ".." in self._path.parts:
            raise ByokError("credential_store_unsafe_path")
        self._lock = threading.RLock()
        self._check_existing_path()

    def _check_existing_path(self) -> None:
        parent = self._path.parent
        for ancestor in (parent.absolute(), *parent.absolute().parents):
            if ancestor.is_symlink():
                raise ByokError("credential_store_unsafe_path")
            if ancestor.exists():
                mode = ancestor.stat().st_mode
                if not stat.S_ISDIR(mode) or (mode & 0o022 and not mode & stat.S_ISVTX):
                    raise ByokError("credential_store_unsafe_path")
        if parent.exists() and (
            parent.stat().st_uid != os.getuid() or parent.stat().st_mode & 0o022
        ):
            raise ByokError("credential_store_unsafe_path")
        if (parent.exists() or parent.is_symlink()) and (
            parent.is_symlink() or not parent.is_dir()
        ):
            raise ByokError("credential_store_unsafe_path")
        if self._path.exists() or self._path.is_symlink():
            st = os.lstat(self._path)
            if not stat.S_ISREG(st.st_mode):
                raise ByokError("credential_store_unsafe_path")
            if st.st_mode & 0o077 or st.st_uid != os.getuid():
                raise ByokError("credential_store_unsafe_path")

    def _load(self) -> dict[str, dict[str, dict[str, object]]]:
        self._check_existing_path()
        if not self._path.exists():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ByokError("credential_store_corrupt") from None
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ByokError("credential_store_corrupt")
        entries = data.get("entries")
        if not isinstance(entries, dict):
            raise ByokError("credential_store_corrupt")
        for ws_key, bucket in entries.items():
            if not isinstance(ws_key, str) or not isinstance(bucket, dict):
                raise ByokError("credential_store_corrupt")
            for prov_key, record in bucket.items():
                if not isinstance(prov_key, str) or not isinstance(record, dict):
                    raise ByokError("credential_store_corrupt")
        return entries

    def _save(self, entries: dict[str, dict[str, dict[str, object]]]) -> None:
        parent = self._path.parent
        if not parent.exists():
            parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            os.chmod(parent, 0o700)
        self._check_existing_path()
        payload = json.dumps(
            {"version": 1, "entries": entries},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(
            prefix=".causivern-vault-",
            dir=str(parent),
        )
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self._path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    @contextmanager
    def _transaction(self, *, read_only: bool = False) -> Iterator[None]:
        with self._lock:
            self._check_existing_path()
            self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._check_existing_path()
            lock_path = self._path.with_name(self._path.name + ".lock")
            fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                if os.fstat(fd).st_mode & 0o077 or os.fstat(fd).st_uid != os.getuid():
                    raise ByokError("credential_store_unsafe_path")
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                os.close(fd)


class EncryptedCredentialVault:
    """Write-only AES-256-GCM vault scoped by (workspace_id, provider)."""

    def __init__(
        self,
        master_key: bytes,
        store: CredentialStore | None = None,
        *,
        key_version: int = _KEY_VERSION,
    ) -> None:
        if not isinstance(master_key, bytes) or len(master_key) != _MASTER_KEY_BYTES:
            raise ByokError("invalid_master_key")
        if key_version <= 0:
            raise ByokError("invalid_master_key")
        self._aead = AESGCM(master_key)
        self._key_version = key_version
        self._store: CredentialStore = store or MemoryCredentialStore()
        self._lock = threading.RLock()

    def get_configs(self, workspace_id: str) -> list[dict[str, object]]:
        return self._store.get_configs(workspace_id)

    def put_configs(
        self,
        workspace_id: str,
        configs: list[dict[str, object]],
        *,
        expected: list[dict[str, object]] | None = None,
    ) -> None:
        self._store.put_configs(workspace_id, configs, expected=expected)

    def __repr__(self) -> str:
        return f"EncryptedCredentialVault(key_version={self._key_version})"

    def _to_metadata(
        self,
        workspace_id: str,
        provider: Provider,
        record: CredentialRecord | None,
    ) -> CredentialMetadata:
        if record is None:
            return CredentialMetadata(
                workspace_id=workspace_id,
                provider=provider,
                configured=False,
            )
        return CredentialMetadata(
            workspace_id=workspace_id,
            provider=provider,
            configured=True,
            source=record.source,
            env_var=record.env_var,
            revision=record.revision,
            updated_at=record.updated_at,
        )

    def put_secret(
        self,
        workspace_id: str,
        provider: Provider,
        secret: str,
        *,
        endpoint: str | None = None,
    ) -> CredentialMetadata:
        ws = _validate_workspace_id(workspace_id)
        cleaned = _validate_secret(secret)
        with self._lock:
            existing = self._store.get(ws, provider)
            revision = (existing.revision + 1) if existing else 1
            nonce = os.urandom(_NONCE_BYTES)
            ciphertext = self._aead.encrypt(
                nonce,
                cleaned.encode("utf-8"),
                _aad(ws, provider, self._key_version, endpoint),
            )
            record = CredentialRecord(
                source="vault",
                endpoint=endpoint,
                nonce_b64=base64.b64encode(nonce).decode("ascii"),
                ciphertext_b64=base64.b64encode(ciphertext).decode("ascii"),
                key_version=self._key_version,
                revision=revision,
                updated_at=_now_iso(),
            )
            record = self._store.put(ws, provider, record)
            return self._to_metadata(ws, provider, record)

    def bind_env_reference(
        self,
        workspace_id: str,
        provider: Provider,
        env_var: str,
        *,
        allowed_env_vars: frozenset[str],
    ) -> CredentialMetadata:
        ws = _validate_workspace_id(workspace_id)
        if provider == Provider.COMPATIBLE:
            raise ByokError("env_reference_not_allowed")
        validated = _validate_env_binding(provider, env_var, allowed_env_vars)
        with self._lock:
            existing = self._store.get(ws, provider)
            revision = (existing.revision + 1) if existing else 1
            record = CredentialRecord(
                source="env",
                env_var=validated,
                key_version=self._key_version,
                revision=revision,
                updated_at=_now_iso(),
            )
            record = self._store.put(ws, provider, record)
            return self._to_metadata(ws, provider, record)

    def delete(self, workspace_id: str, provider: Provider) -> bool:
        ws = _validate_workspace_id(workspace_id)
        with self._lock:
            return self._store.delete(ws, provider)

    def metadata(self, workspace_id: str, provider: Provider) -> CredentialMetadata:
        ws = _validate_workspace_id(workspace_id)
        with self._lock:
            return self._to_metadata(ws, provider, self._store.get(ws, provider))

    def resolve_secret(
        self,
        workspace_id: str,
        provider: Provider,
        *,
        allowed_env_vars: frozenset[str],
        endpoint: str | None = None,
    ) -> str:
        ws = _validate_workspace_id(workspace_id)
        with self._lock:
            record = self._store.get(ws, provider)
        if record is None:
            raise ByokError("credential_not_found")
        if record.endpoint != endpoint:
            raise ByokError("custom_endpoint_not_trusted")
        if record.source == "env":
            if not record.env_var:
                raise ByokError("credential_store_corrupt")
            env_name = _validate_env_binding(provider, record.env_var, allowed_env_vars)
            value = os.getenv(env_name)
            if not value or not value.strip():
                raise ByokError("credential_not_found")
            return _validate_secret(value)
        if not record.nonce_b64 or not record.ciphertext_b64:
            raise ByokError("credential_store_corrupt")
        try:
            nonce = base64.b64decode(record.nonce_b64.encode("ascii"))
            ciphertext = base64.b64decode(record.ciphertext_b64.encode("ascii"))
            plaintext = self._aead.decrypt(
                nonce,
                ciphertext,
                _aad(ws, provider, record.key_version, record.endpoint),
            )
            return _validate_secret(plaintext.decode("utf-8"))
        except (InvalidTag, ValueError, UnicodeDecodeError, binascii.Error):
            raise ByokError("credential_store_corrupt") from None


class ProviderSettings(BaseModel):
    """Per-workspace, non-secret provider configuration submitted to BYOK settings."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Provider
    base_url: str | None = None
    free_access_confirmed: bool = False
    external_redacted_data_approved: bool = False
    calls_per_minute: Positive = 5
    daily_calls: Positive = 20
    daily_tokens: Positive = 100_000
    models: Annotated[tuple[PoolModel, ...], Field(min_length=1, max_length=20)]


class ProviderStatusView(BaseModel):
    """Safe runtime status combining credential presence and ModelPool health."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Provider
    credential: CredentialMetadata
    configured: bool
    free_access_confirmed: bool = False
    external_redacted_data_approved: bool = False
    disabled: bool = False
    cooldown_seconds: int = 0
    daily_calls: int = 0
    daily_tokens_reserved: int = 0
    daily_calls_limit: int | None = None
    daily_tokens_limit: int | None = None
    calls_per_minute_limit: int | None = None
    in_flight: int = 0
    models: tuple[dict[str, object], ...] = ()


@dataclass
class _WorkspaceState:
    configs: dict[Provider, ProviderSettings] = field(default_factory=dict)
    pool: ModelPool | None = None


class ByokSettingsService:
    """Owns per-workspace credentials, provider configs, discovery and ModelPools."""

    def __init__(
        self,
        vault: EncryptedCredentialVault,
        *,
        allowed_env_vars: frozenset[str] | None = None,
        workspace_env_vars: dict[str, frozenset[str]] | None = None,
        approved_accounts: dict[str, tuple[PoolAccount, ...]] | None = None,
        trusted_custom_endpoints: tuple[str, ...] = (),
        allow_loopback: bool = False,
        transport_factory: Callable[[ModelProfile], httpx.AsyncBaseTransport | None]
        | None = None,
        discovery_transport_factory: Callable[
            [Provider], httpx.AsyncBaseTransport | None
        ]
        | None = None,
        quota_store: RelationalQuotaStore | None = None,
    ) -> None:
        self._vault = vault
        self._quota_store = quota_store
        self._workspace_env_vars = dict(workspace_env_vars or {})
        # Global allowlists cannot safely grant workspace keys. Kept for compatibility
        # only as an additional restriction on explicitly assigned references.
        if allowed_env_vars is not None:
            self._workspace_env_vars = {
                ws: names & allowed_env_vars
                for ws, names in self._workspace_env_vars.items()
            }
        names = [
            name for values in self._workspace_env_vars.values() for name in values
        ]
        if len(names) != len(set(names)):
            raise ByokError("env_reference_not_allowed")
        self._approved_accounts = {
            ws: {account.provider: account for account in accounts}
            for ws, accounts in (approved_accounts or {}).items()
        }
        self._allow_loopback = allow_loopback
        self._trusted_custom_endpoints = tuple(
            validate_endpoint(url, allow_loopback=allow_loopback)
            for url in trusted_custom_endpoints
        )
        if len(self._trusted_custom_endpoints) > 1:
            raise ByokError("custom_endpoint_not_trusted")
        self._transport_factory = transport_factory
        self._discovery_transport_factory = discovery_transport_factory
        self._lock = threading.RLock()
        self._workspaces: dict[str, _WorkspaceState] = {}

    def _state(self, workspace_id: str) -> _WorkspaceState:
        ws = _validate_workspace_id(workspace_id)
        configs = {
            cfg.provider: cfg
            for cfg in (
                ProviderSettings.model_validate(raw)
                for raw in self._vault.get_configs(ws)
            )
        }
        state = self._workspaces.get(ws)
        if state is not None and state.configs == configs:
            return state
        pool = self._build_pool(ws, configs) if configs else None
        if state is not None and state.pool is not None:
            if not state.pool.retire():
                raise ByokError("provider_busy")
            if pool is not None:
                self._preserve_account_state(state.pool, pool)
        state = _WorkspaceState(configs, pool)
        self._workspaces[ws] = state
        return state

    def _build_pool(
        self, ws: str, configs: dict[Provider, ProviderSettings]
    ) -> ModelPool:
        return ModelPool(
            PoolConfig(
                accounts=tuple(
                    self._to_pool_account(ws, cfg) for cfg in configs.values()
                )
            ),
            transport_factory=self._transport_factory,
            credential_resolver=self.credential_resolver_for(ws),
            trusted_custom_endpoints=self._trusted_custom_endpoints,
            quota_store=self._quota_store,
            quota_scope_prefix=ws,
        )

    def _to_pool_account(self, ws: str, settings: ProviderSettings) -> PoolAccount:
        built_in = DEFAULT_ENDPOINTS.get(settings.provider)
        endpoint = settings.base_url or built_in
        if not endpoint:
            raise ByokError("custom_endpoint_not_trusted")
        try:
            normalized = validate_endpoint(
                endpoint, allow_loopback=self._allow_loopback
            )
        except ValueError:
            raise ByokError("custom_endpoint_not_trusted") from None
        is_custom = normalized != built_in
        if is_custom and normalized not in self._trusted_custom_endpoints:
            raise ByokError("custom_endpoint_not_trusted")
        # Built-in providers cannot redirect their credential to a custom endpoint.
        if is_custom and settings.provider != Provider.COMPATIBLE:
            raise ByokError("custom_endpoint_not_trusted")
        key_env = (
            f"COMPATIBLE_VAULT_KEY_{settings.provider.value.upper()}"
            if is_custom
            else DEFAULT_KEYS.get(settings.provider)
        )
        policy = self._approved_accounts.get(ws, {}).get(settings.provider)
        if settings.provider == Provider.OPENROUTER and any(
            not model.model.endswith(":free") for model in settings.models
        ):
            raise ByokError("invalid_provider_config")
        if policy is None or (policy.base_url or built_in) != normalized:
            raise ByokError("provider_not_approved")
        if settings.free_access_confirmed and not policy.free_access_confirmed:
            raise ByokError("provider_not_approved")
        if (
            settings.external_redacted_data_approved
            and not policy.external_redacted_data_approved
        ):
            raise ByokError("provider_not_approved")
        trusted_models = {model.model: model for model in policy.models}
        if any(
            model.model not in trusted_models or not trusted_models[model.model].enabled
            for model in settings.models
        ):
            raise ByokError("provider_not_approved")
        if (
            settings.calls_per_minute > policy.calls_per_minute
            or settings.daily_calls > policy.daily_calls
            or settings.daily_tokens > policy.daily_tokens
        ):
            raise ByokError("provider_not_approved")
        try:
            return PoolAccount(
                provider=settings.provider,
                key_env=key_env,
                base_url=normalized if is_custom else None,
                approved_custom_endpoints=self._trusted_custom_endpoints
                if is_custom
                else (),
                allow_loopback=self._allow_loopback,
                free_access_confirmed=settings.free_access_confirmed,
                external_redacted_data_approved=settings.external_redacted_data_approved,
                calls_per_minute=settings.calls_per_minute,
                daily_calls=settings.daily_calls,
                daily_tokens=settings.daily_tokens,
                limits_per_model=policy.limits_per_model,
                models=tuple(
                    trusted_models[model.model].model_copy(
                        update={"enabled": model.enabled}
                    )
                    for model in settings.models
                ),
            )
        except ValidationError:
            raise ByokError("invalid_provider_config") from None

    def credential_resolver_for(
        self, workspace_id: str
    ) -> Callable[[ModelProfile], str]:
        """Return a tenant-scoped resolver matching ModelPool's contract."""
        ws = _validate_workspace_id(workspace_id)

        def _resolve(profile: ModelProfile) -> str:
            if not profile.free_access_confirmed:
                raise ByokError("free_access_not_confirmed")
            built_in = DEFAULT_ENDPOINTS.get(profile.provider)
            endpoint = profile.base_url or built_in
            if not endpoint:
                raise ByokError("custom_endpoint_not_trusted")
            normalized = validate_endpoint(
                endpoint, allow_loopback=self._allow_loopback
            )
            if normalized != built_in and (
                profile.provider != Provider.COMPATIBLE
                or normalized not in self._trusted_custom_endpoints
            ):
                raise ByokError("custom_endpoint_not_trusted")
            with self._lock:
                state = self._state(ws)
                config = state.configs.get(profile.provider)
                if config is None or not config.free_access_confirmed:
                    raise ByokError("free_access_not_confirmed")
                account = self._to_pool_account(ws, config)
                if not any(
                    account.profile(model) == profile for model in account.models
                ):
                    raise ByokError("provider_not_approved")
            return self._vault.resolve_secret(
                ws,
                profile.provider,
                allowed_env_vars=self._workspace_env_vars.get(ws, frozenset()),
                endpoint=normalized
                if profile.provider == Provider.COMPATIBLE
                else None,
            )

        return _resolve

    def put_credential(
        self, workspace_id: str, provider: Provider, secret: str
    ) -> CredentialMetadata:
        with self._lock:
            state = self._state(workspace_id)
            if state.pool and any(
                account.in_flight for account in state.pool.accounts.values()
            ):
                raise ByokError("provider_busy")
            endpoint = None
            if provider == Provider.COMPATIBLE:
                policy = self._approved_accounts.get(workspace_id, {}).get(provider)
                if (
                    policy is None
                    or policy.base_url not in self._trusted_custom_endpoints
                ):
                    raise ByokError("custom_endpoint_not_trusted")
                endpoint = policy.base_url
            meta = self._vault.put_secret(
                workspace_id, provider, secret, endpoint=endpoint
            )
            self._recover_auth(workspace_id, provider)
            return meta

    def bind_env_reference(
        self, workspace_id: str, provider: Provider, env_var: str
    ) -> CredentialMetadata:
        ws = _validate_workspace_id(workspace_id)
        with self._lock:
            state = self._state(ws)
            if state.pool and any(
                account.in_flight for account in state.pool.accounts.values()
            ):
                raise ByokError("provider_busy")
            meta = self._vault.bind_env_reference(
                ws,
                provider,
                env_var,
                allowed_env_vars=self._workspace_env_vars.get(ws, frozenset()),
            )
            self._recover_auth(ws, provider)
        return meta

    def _recover_auth(self, workspace_id: str, provider: Provider) -> None:
        if self._quota_store is not None:
            self._quota_store.clear_auth_disable(f"{workspace_id}:{provider.value}")
        state = self._workspaces.get(workspace_id)
        pool = state.pool if state else None
        if pool and provider in pool.accounts:
            account = pool.accounts[provider]
            if account.disabled_reason in ("provider_http_401", "provider_http_403"):
                account.disabled = False
                account.disabled_reason = None

    def delete_credential(self, workspace_id: str, provider: Provider) -> bool:
        return self._vault.delete(workspace_id, provider)

    def configure_provider(
        self, workspace_id: str, settings: ProviderSettings
    ) -> ProviderStatusView:
        ws = _validate_workspace_id(workspace_id)
        validated = self._to_pool_account(ws, settings)
        settings = settings.model_copy(
            update={"models": validated.models, "base_url": validated.base_url}
        )
        with self._lock:
            state = self._state(ws)
            staged_configs = dict(state.configs)
            staged_configs[settings.provider] = settings
            new_pool = self._build_pool(ws, staged_configs)
            # Check the fallible metadata read before committing any settings.
            meta = self._vault.metadata(ws, settings.provider)
            old_pool = state.pool
            if old_pool is not None:
                if not old_pool.retire():
                    raise ByokError("provider_busy")
                self._preserve_account_state(old_pool, new_pool)
            try:
                self._vault.put_configs(
                    ws,
                    [cfg.model_dump(mode="json") for cfg in staged_configs.values()],
                    expected=[
                        cfg.model_dump(mode="json") for cfg in state.configs.values()
                    ],
                )
            except Exception:
                if old_pool is not None:
                    old_pool.retired = False
                raise
            state.configs = staged_configs
            state.pool = new_pool
            return self.provider_status(ws, settings.provider, metadata=meta)

    @staticmethod
    def _preserve_account_state(old_pool: ModelPool, new_pool: ModelPool) -> None:
        """Carry over consumed quotas, cooldowns and disabled flags on pool rebuild."""
        for provider, new_account in new_pool.accounts.items():
            old_account = old_pool.accounts.get(provider)
            if old_account is None:
                continue
            old_account.quota.refresh()
            new_account.quota.refresh()
            if old_account.quota.day == new_account.quota.day:
                new_account.quota.daily_calls = old_account.quota.daily_calls
                new_account.quota.daily_tokens = old_account.quota.daily_tokens
            new_account.quota.recent_calls.extend(old_account.quota.recent_calls)
            new_account.cooldown_until = max(
                new_account.cooldown_until, old_account.cooldown_until
            )
            new_account.disabled = new_account.disabled or old_account.disabled
            new_account.disabled_reason = old_account.disabled_reason
        previous = {
            (
                route.gateway.profile.provider,
                route.gateway.profile.endpoint,
                route.model.model,
            ): route
            for route in old_pool.routes
        }
        for route in new_pool.routes:
            old = previous.get(
                (
                    route.gateway.profile.provider,
                    route.gateway.profile.endpoint,
                    route.model.model,
                )
            )
            if old:
                route.disabled = old.disabled
                route.cooldown_until = old.cooldown_until
                route.latency_ms = old.latency_ms
                route.last_error = old.last_error

    def durable_pool_for(self, workspace_id: str) -> ModelPool | None:
        """Only return a pool when cross-worker quota enforcement is configured."""
        if self._quota_store is None:
            return None
        pool = self.pool_for(workspace_id)
        return pool if pool is not None and pool.routes else None

    def pool_for(self, workspace_id: str) -> ModelPool | None:
        ws = _validate_workspace_id(workspace_id)
        with self._lock:
            return self._state(ws).pool

    def provider_status(
        self,
        workspace_id: str,
        provider: Provider,
        *,
        metadata: CredentialMetadata | None = None,
    ) -> ProviderStatusView:
        ws = _validate_workspace_id(workspace_id)
        with self._lock:
            state = self._state(ws)
            cfg = state.configs.get(provider)
            pool_status_map: dict[str, dict[str, object]] = {}
            if state and state.pool is not None:
                for item in state.pool.status():
                    pool_status_map[str(item["provider"])] = item
        meta = metadata or self._vault.metadata(ws, provider)
        entry = pool_status_map.get(provider.value)
        if entry is None or cfg is None:
            return ProviderStatusView(
                provider=provider,
                credential=meta,
                configured=cfg is not None,
                free_access_confirmed=cfg.free_access_confirmed if cfg else False,
                external_redacted_data_approved=cfg.external_redacted_data_approved
                if cfg
                else False,
            )
        raw_models = entry.get("models")
        models_tuple = (
            tuple(m for m in raw_models if isinstance(m, dict))
            if isinstance(raw_models, list)
            else ()
        )
        return ProviderStatusView(
            provider=provider,
            credential=meta,
            configured=True,
            free_access_confirmed=cfg.free_access_confirmed,
            external_redacted_data_approved=cfg.external_redacted_data_approved,
            disabled=bool(entry.get("disabled", False)),
            cooldown_seconds=_as_int(entry.get("cooldown_seconds")) or 0,
            daily_calls=_as_int(entry.get("daily_calls")) or 0,
            daily_tokens_reserved=_as_int(entry.get("daily_tokens_reserved")) or 0,
            daily_calls_limit=_as_int(entry.get("daily_calls_limit")),
            daily_tokens_limit=_as_int(entry.get("daily_tokens_limit")),
            calls_per_minute_limit=_as_int(entry.get("calls_per_minute_limit")),
            in_flight=_as_int(entry.get("in_flight")) or 0,
            models=models_tuple,
        )

    def list_providers(self, workspace_id: str) -> list[ProviderStatusView]:
        ws = _validate_workspace_id(workspace_id)
        return [self.provider_status(ws, provider) for provider in Provider]

    async def discover_provider_models(
        self,
        workspace_id: str,
        provider: Provider,
        *,
        free_access_confirmed: bool = False,
    ) -> tuple[CatalogModel, ...]:
        """Discover models from a built-in provider endpoint using the workspace key."""
        ws = _validate_workspace_id(workspace_id)
        if not free_access_confirmed:
            raise ByokError("free_access_not_confirmed")
        if provider not in DEFAULT_ENDPOINTS:
            raise ByokError("discovery_unavailable")
        credential = self._vault.resolve_secret(
            ws,
            provider,
            allowed_env_vars=self._workspace_env_vars.get(ws, frozenset()),
        )
        transport = (
            self._discovery_transport_factory(provider)
            if self._discovery_transport_factory
            else None
        )
        try:
            return await discover_models(provider, credential, transport=transport)
        except CatalogError as exc:
            raise ByokError(str(exc)) from None
