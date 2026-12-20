"""Explicitly approved free model pool with shared account quotas and failover."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from time import time as wall_time
from typing import Annotated, Literal, Self

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .budget import (
    AccountQuota,
    ContextBudgetExceeded,
    DailyQuotaExceeded,
    ProfileQuota,
    QuotaExceeded,
    RunBudget,
)
from .model_config import DEFAULT_ENDPOINTS, ModelProfile, Provider, validate_endpoint
from .model_gateway import (
    Completion,
    GatewayError,
    Message,
    ModelGateway,
    RetryableGatewayError,
)
from .quota_store import DurableAccountQuota, SqliteQuotaStore

TaskTier = Literal["fast", "balanced", "deep"]
Positive = Annotated[int, Field(gt=0)]
Name = Annotated[str, Field(min_length=1, max_length=512)]


class PoolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    model: Name
    tier: TaskTier
    context_tokens: Positive
    max_output_tokens: Positive
    enabled: bool = True
    initial_latency_ms: Positive | None = None
    timeout_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)] = 20
    response_mode: Literal["prompt_json", "json_object", "json_schema"] = "prompt_json"
    allowed_returned_models: tuple[Name, ...] = ()


class PoolAccount(BaseModel):
    """Server-owned account settings; credentials are resolved separately."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Provider
    key_env: str | None = None
    base_url: str | None = None
    approved_custom_endpoints: tuple[str, ...] = ()
    allow_loopback: bool = False
    free_access_confirmed: bool = False
    external_redacted_data_approved: bool = False
    calls_per_minute: Positive
    daily_calls: Positive
    daily_tokens: Positive
    models: Annotated[tuple[PoolModel, ...], Field(min_length=1, max_length=20)]

    def profile(self, model: PoolModel) -> ModelProfile:
        return ModelProfile(
            provider=self.provider,
            model=model.model,
            base_url=self.base_url,
            key_env=self.key_env,
            approved_custom_endpoints=self.approved_custom_endpoints,
            allow_loopback=self.allow_loopback,
            free_access_confirmed=self.free_access_confirmed,
            external_redacted_data_approved=self.external_redacted_data_approved,
            response_mode=model.response_mode,
            allowed_returned_models=model.allowed_returned_models,
            context_tokens=model.context_tokens,
            max_output_tokens=model.max_output_tokens,
            timeout_seconds=model.timeout_seconds,
            retry_limit=0,
            calls_per_minute=self.calls_per_minute,
            daily_calls=self.daily_calls,
            daily_tokens=self.daily_tokens,
        )

    @model_validator(mode="after")
    def validate_models(self) -> Self:
        if len({model.model for model in self.models}) != len(self.models):
            raise ValueError("duplicate model in provider account")
        for model in self.models:
            self.profile(model)
        return self


class PoolConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    accounts: Annotated[tuple[PoolAccount, ...], Field(min_length=1, max_length=10)]
    max_attempts: Annotated[int, Field(ge=1, le=8)] = 4
    rate_limit_cooldown_seconds: Annotated[int, Field(ge=1, le=3600)] = 60
    transient_cooldown_seconds: Annotated[int, Field(ge=1, le=3600)] = 15

    @model_validator(mode="after")
    def unique_providers(self) -> Self:
        # One account per provider in a pool prevents accidental independent
        # counters for multiple keys belonging to the same upstream account.
        if len({account.provider for account in self.accounts}) != len(self.accounts):
            raise ValueError("one account per provider is supported per pool")
        return self


@dataclass
class _Route:
    gateway: ModelGateway
    model: PoolModel
    order: int
    latency_ms: float | None
    cooldown_until: float = 0
    in_flight: int = 0
    disabled: bool = False
    last_error: str | None = None


@dataclass
class _AccountState:
    quota: AccountQuota
    cooldown_until: float = 0
    disabled: bool = False
    disabled_reason: str | None = None
    in_flight: int = 0


class PoolUnavailable(GatewayError):
    """No eligible free route is currently available within the run budget."""


_TIER_ORDER: dict[TaskTier, tuple[TaskTier, ...]] = {
    "fast": ("fast", "balanced", "deep"),
    "balanced": ("balanced", "fast", "deep"),
    "deep": ("deep", "balanced", "fast"),
}


class ModelPool:
    """Reuse one instance per workspace/account scope in a single event loop."""

    def __init__(
        self,
        config: PoolConfig,
        *,
        transport_factory: Callable[[ModelProfile], httpx.AsyncBaseTransport | None]
        | None = None,
        credential_resolver: Callable[[ModelProfile], str] | None = None,
        trusted_custom_endpoints: tuple[str, ...] = (),
        quota_store: SqliteQuotaStore | None = None,
        quota_scope_prefix: str | None = None,
    ) -> None:
        if quota_store is not None and not quota_scope_prefix:
            raise ValueError("durable quota requires an explicit account scope")
        self.config = PoolConfig.model_validate(config.model_dump())
        self._selection_lock = RLock()
        self.retired = False
        self.accounts: dict[Provider, _AccountState] = {}
        self.routes: list[_Route] = []
        for account in self.config.accounts:
            quota: AccountQuota = (
                DurableAccountQuota(
                    quota_store,
                    f"{quota_scope_prefix}:{account.provider.value}",
                    account.calls_per_minute,
                    account.daily_calls,
                    account.daily_tokens,
                )
                if quota_store is not None
                else AccountQuota(
                    account.calls_per_minute,
                    account.daily_calls,
                    account.daily_tokens,
                )
            )
            self.accounts[account.provider] = _AccountState(quota)
            for model in account.models:
                profile = account.profile(model)
                if profile.base_url:
                    endpoint = validate_endpoint(
                        profile.base_url, allow_loopback=profile.allow_loopback
                    )
                    if (
                        endpoint != DEFAULT_ENDPOINTS.get(profile.provider)
                        and endpoint not in trusted_custom_endpoints
                    ):
                        raise ValueError(
                            "custom pool endpoint requires trusted server approval"
                        )
                transport = transport_factory(profile) if transport_factory else None
                self.routes.append(
                    _Route(
                        ModelGateway(
                            profile,
                            quota=ProfileQuota(profile, account=quota),
                            transport=transport,
                            credential_resolver=credential_resolver,
                            trusted_custom_endpoints=trusted_custom_endpoints,
                        ),
                        model,
                        len(self.routes),
                        model.initial_latency_ms,
                    )
                )

    def retire(self) -> bool:
        """Stop stale pool references from submitting further requests."""
        with self._selection_lock:
            if any(account.in_flight for account in self.accounts.values()):
                return False
            self.retired = True
            return True

    def _available(
        self,
        task: TaskTier,
        data_kind: Literal["synthetic", "redacted"],
        attempted: set[int],
    ) -> list[_Route]:
        now = monotonic()
        routes = [
            route
            for route in self.routes
            if route.order not in attempted
            and route.model.enabled
            and route.gateway.profile.free_access_confirmed
            and (
                data_kind == "synthetic"
                or route.gateway.profile.external_redacted_data_approved
            )
            and not route.disabled
            and (
                isinstance(
                    self.accounts[route.gateway.profile.provider].quota,
                    DurableAccountQuota,
                )
                or not self.accounts[route.gateway.profile.provider].disabled
            )
            and route.cooldown_until <= now
            and self.accounts[route.gateway.profile.provider].cooldown_until <= now
            and self.accounts[route.gateway.profile.provider].quota.available()
            and route.gateway.quota.available()
        ]
        return sorted(
            routes,
            key=lambda route: (
                route.model.initial_latency_ms is None and route.latency_ms is None,
                _TIER_ORDER[task].index(route.model.tier),
                self.accounts[route.gateway.profile.provider].in_flight,
                route.in_flight,
                route.latency_ms
                if route.latency_ms is not None
                else (route.model.initial_latency_ms or 30_000),
                route.order,
            ),
        )

    async def complete[T: BaseModel](
        self,
        messages: Sequence[Message],
        output: type[T],
        budget: RunBudget,
        *,
        prompt_version: str,
        data_kind: Literal["synthetic", "redacted"],
        seed: int | None = None,
        task: TaskTier = "balanced",
    ) -> Completion[T]:
        if task not in _TIER_ORDER or data_kind not in ("synthetic", "redacted"):
            raise GatewayError("invalid model routing task or data classification")
        attempted: set[int] = set()
        initial_calls = budget.calls
        while budget.calls - initial_calls < self.config.max_attempts:
            budget.check(0)
            with self._selection_lock:
                if self.retired:
                    break
                available = self._available(task, data_kind, attempted)
                if not available:
                    break
                route = available[0]
                attempted.add(route.order)
                account = self.accounts[route.gateway.profile.provider]
                route.in_flight += 1
                account.in_flight += 1
            generation = (
                account.quota.auth_generation()
                if isinstance(account.quota, DurableAccountQuota)
                else None
            )
            started = monotonic()
            try:
                result = await route.gateway.complete(
                    messages,
                    output,
                    budget,
                    prompt_version=prompt_version,
                    data_kind=data_kind,
                    seed=seed,
                )
                elapsed_ms = (monotonic() - started) * 1000
                route.latency_ms = (
                    elapsed_ms
                    if route.latency_ms is None
                    else 0.7 * route.latency_ms + 0.3 * elapsed_ms
                )
                route.last_error = None
                return result
            except DailyQuotaExceeded:
                route.last_error = "daily_quota"
                # No call was sent. Try a smaller route or different account.
            except QuotaExceeded:
                # The local profile/account limit is hard; do not hammer its peers.
                account.cooldown_until = max(
                    account.cooldown_until,
                    monotonic() + self.config.rate_limit_cooldown_seconds,
                )
                route.last_error = "account_quota"
            except ContextBudgetExceeded:
                route.last_error = "context_capacity"
            except RetryableGatewayError as exc:
                route.last_error = str(exc)
                if str(exc) == "provider_http_429":
                    wait = max(
                        self.config.rate_limit_cooldown_seconds, exc.wait_seconds
                    )
                    account.cooldown_until = max(
                        account.cooldown_until, monotonic() + wait
                    )
                    if isinstance(account.quota, DurableAccountQuota):
                        account.quota.set_cooldown(wait)
                elif (
                    str(exc) == "provider_timeout_or_network"
                    or str(exc).startswith("provider_http_5")
                    or str(exc) == "provider_http_408"
                ):
                    wait = max(self.config.transient_cooldown_seconds, exc.wait_seconds)
                    account.cooldown_until = max(
                        account.cooldown_until, monotonic() + wait
                    )
                    if isinstance(account.quota, DurableAccountQuota):
                        account.quota.set_cooldown(wait)
                else:
                    route.cooldown_until = monotonic() + max(
                        self.config.transient_cooldown_seconds, exc.wait_seconds
                    )
            except GatewayError as exc:
                route.last_error = str(exc)
                if str(exc) in (
                    "provider_http_401",
                    "provider_http_402",
                    "provider_http_403",
                ):
                    account.disabled = True
                    account.disabled_reason = str(exc)
                    if isinstance(account.quota, DurableAccountQuota):
                        account.quota.disable(str(exc), generation=generation)
                elif str(exc) in (
                    "provider_http_404",
                    "provider_http_400",
                    "provider_http_422",
                    "provider_returned_unapproved_model",
                ):
                    route.disabled = True
                elif str(exc) in (
                    "provider_dns_failed",
                    "configured model credential is unavailable",
                ):
                    wait = float(self.config.transient_cooldown_seconds)
                    account.cooldown_until = max(
                        account.cooldown_until, monotonic() + wait
                    )
                    if isinstance(account.quota, DurableAccountQuota):
                        account.quota.set_cooldown(wait)
                elif str(exc) == "provider_completion_incomplete":
                    route.cooldown_until = (
                        monotonic() + self.config.transient_cooldown_seconds
                    )
                else:
                    # Explicit security, cost, invalid-input and data-policy errors
                    # are terminal; do not resend evidence elsewhere.
                    if str(exc) == "provider_reported_nonzero_cost":
                        account.disabled = True
                        account.disabled_reason = str(exc)
                        if isinstance(account.quota, DurableAccountQuota):
                            account.quota.disable(str(exc), generation=generation)
                    raise
            finally:
                with self._selection_lock:
                    route.in_flight -= 1
                    account.in_flight -= 1
        raise PoolUnavailable(
            "no approved free model is available within the routing budget"
        )

    def status(self) -> list[dict[str, object]]:
        """Safe runtime status for future authenticated settings UI; no keys."""

        now = monotonic()
        now_epoch = wall_time()
        result: list[dict[str, object]] = []
        for provider, account in self.accounts.items():
            account_available = account.quota.available()
            durable_snap = (
                account.quota.snapshot()
                if isinstance(account.quota, DurableAccountQuota)
                else None
            )
            disabled = (
                durable_snap.disabled if durable_snap is not None else account.disabled
            )
            durable_cd = (
                max(0, round(durable_snap.cooldown_until - now_epoch))
                if durable_snap is not None
                else 0
            )
            cooldown_seconds = max(0, round(account.cooldown_until - now), durable_cd)
            result.append(
                {
                    "provider": provider.value,
                    "disabled": disabled,
                    "cooldown_seconds": cooldown_seconds,
                    "daily_calls": account.quota.daily_calls,
                    "daily_tokens_reserved": account.quota.daily_tokens,
                    "daily_calls_limit": account.quota.max_daily_calls,
                    "daily_tokens_limit": account.quota.max_daily_tokens,
                    "calls_per_minute_limit": account.quota.calls_per_minute,
                    "in_flight": account.in_flight,
                    "models": [
                        {
                            "model": route.model.model,
                            "tier": route.model.tier,
                            "enabled": route.model.enabled
                            and route.gateway.profile.free_access_confirmed
                            and not route.disabled,
                            "eligible": route.model.enabled
                            and route.gateway.profile.free_access_confirmed
                            and not route.disabled
                            and not disabled
                            and account_available
                            and route.gateway.quota.available()
                            and cooldown_seconds == 0
                            and route.cooldown_until <= now,
                            "latency_ms": round(route.latency_ms)
                            if route.latency_ms is not None
                            else None,
                            "cooldown_seconds": max(
                                0, round(route.cooldown_until - now)
                            ),
                            "last_error": route.last_error,
                        }
                        for route in self.routes
                        if route.gateway.profile.provider == provider
                    ],
                }
            )
        return result
