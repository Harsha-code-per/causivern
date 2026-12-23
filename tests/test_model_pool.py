"""Free-only routing, account quota sharing and failover tests."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from causivern_agent.budget import BudgetExceeded, RunBudget
from causivern_agent.model_config import ModelProfile, Provider
from causivern_agent.model_gateway import GatewayError, Message, ModelGateway
from causivern_agent.model_pool import (
    ModelPool,
    PoolAccount,
    PoolConfig,
    PoolModel,
    PoolUnavailable,
)
from pydantic import BaseModel, ValidationError


class Output(BaseModel):
    summary: str


def account(
    provider: Provider, models: tuple[PoolModel, ...], **changes
) -> PoolAccount:
    settings = {
        "provider": provider,
        "models": models,
        "free_access_confirmed": True,
        "calls_per_minute": 5,
        "daily_calls": 10,
        "daily_tokens": 100_000,
    }
    return PoolAccount.model_validate(settings | changes)


def model(name: str, tier="fast", latency=100, **changes):
    return PoolModel.model_validate(
        {
            "model": name,
            "tier": tier,
            "initial_latency_ms": latency,
            "context_tokens": 16_000,
            "max_output_tokens": 128,
        }
        | changes
    )


def response(profile: ModelProfile, **changes):
    return httpx.Response(
        200,
        json={
            "model": profile.model,
            "choices": [
                {"finish_reason": "stop", "message": {"content": '{"summary":"ok"}'}}
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 4, "cost": 0},
        }
        | changes,
    )


def call(pool, budget=None, task="fast", data_kind="synthetic"):
    return asyncio.run(
        pool.complete(
            [Message(role="user", content="fictional test")],
            Output,
            budget or RunBudget(6, 100_000, 5),
            prompt_version="test-v1",
            data_kind=data_kind,
            task=task,
        )
    )


def test_429_fails_over_to_other_account_and_cools_all_models():
    accounts = (
        account(Provider.GROQ, (model("g1"), model("g2", latency=110))),
        account(Provider.GEMINI, (model("m1", latency=200),)),
    )
    seen = []

    def transport(profile):
        def handler(request):
            seen.append(profile.model)
            if profile.provider == Provider.GROQ:
                return httpx.Response(429, headers={"Retry-After": "120"})
            return response(profile)

        return httpx.MockTransport(handler)

    pool = ModelPool(
        PoolConfig(accounts=accounts),
        transport_factory=transport,
        credential_resolver=lambda profile: "test-key-" + profile.provider.value,
    )
    budget = RunBudget(6, 100_000, 5)
    result = call(pool, budget)
    assert result.usage.provider == "gemini"
    assert seen == ["g1", "m1"]
    assert [record.model for record in budget.usage] == seen
    assert budget.calls == 2
    assert pool.status()[0]["cooldown_seconds"] >= 118
    assert call(pool).usage.model == "m1"
    assert seen == ["g1", "m1", "m1"]


def test_shared_account_limit_across_models_and_tasks():
    accounts = (
        account(
            Provider.GROQ, (model("fast"), model("deep", tier="deep")), daily_calls=1
        ),
        account(Provider.GEMINI, (model("other", tier="deep", latency=200),)),
    )
    seen = []

    def transport(profile):
        def handler(request):
            seen.append(profile.model)
            return response(profile)

        return httpx.MockTransport(handler)

    pool = ModelPool(
        PoolConfig(accounts=accounts),
        transport_factory=transport,
        credential_resolver=lambda _: "test-key",
    )
    assert call(pool, task="fast").usage.model == "fast"
    budget = RunBudget(3, 100_000, 5)
    assert call(pool, budget, task="deep").usage.model == "other"
    assert seen == ["fast", "other"]
    assert pool.status()[0]["daily_calls"] == 1
    assert budget.calls == 1


def test_task_tier_and_measured_candidates_are_preferred():
    accounts = (
        account(
            Provider.GROQ,
            (
                model("quick", latency=300),
                model("deep", tier="deep", latency=600),
                model("unknown", latency=None),
            ),
        ),
        account(Provider.GEMINI, (model("faster", latency=100),)),
    )
    pool = ModelPool(
        PoolConfig(accounts=accounts),
        transport_factory=lambda p: httpx.MockTransport(lambda r: response(p)),
        credential_resolver=lambda _: "test-key",
    )
    assert call(pool, task="deep").usage.model == "deep"
    assert call(pool, task="fast").usage.model == "faster"


@pytest.mark.parametrize("status", [408, 500, 503])
def test_transient_provider_failure_uses_other_account(status):
    seen = []

    def transport(profile):
        def handler(request):
            seen.append(profile.model)
            return (
                httpx.Response(status)
                if profile.provider == Provider.GROQ
                else response(profile)
            )

        return httpx.MockTransport(handler)

    pool = ModelPool(
        PoolConfig(
            accounts=(
                account(Provider.GROQ, (model("g1"), model("g2"))),
                account(Provider.GEMINI, (model("m1", latency=200),)),
            )
        ),
        transport_factory=transport,
        credential_resolver=lambda _: "test-key",
    )
    assert call(pool).usage.model == "m1"
    assert seen == ["g1", "m1"]


def test_nonzero_cost_stops_pool_and_no_resend():
    seen = []

    def transport(profile):
        def handler(request):
            seen.append(profile.model)
            return (
                response(profile, usage={"cost": 0.1})
                if profile.provider == Provider.GROQ
                else response(profile)
            )

        return httpx.MockTransport(handler)

    pool = ModelPool(
        PoolConfig(
            accounts=(
                account(Provider.GROQ, (model("g1"),)),
                account(Provider.GEMINI, (model("m1", latency=200),)),
            )
        ),
        transport_factory=transport,
        credential_resolver=lambda _: "test-key",
    )
    with pytest.raises(GatewayError, match="nonzero_cost"):
        call(pool)
    assert seen == ["g1"]
    assert pool.status()[0]["disabled"] is True


def test_unconfirmed_or_unapproved_provider_never_called():
    accounts = (
        account(
            Provider.GROQ, (model("free-unconfirmed"),), free_access_confirmed=False
        ),
        account(Provider.GEMINI, (model("data-unapproved"),)),
    )
    pool = ModelPool(
        PoolConfig(accounts=accounts),
        transport_factory=lambda _: httpx.MockTransport(
            lambda _: pytest.fail("unapproved request")
        ),
        credential_resolver=lambda _: "test-key",
    )
    with pytest.raises(PoolUnavailable):
        call(pool, data_kind="redacted")


def test_global_budget_and_max_attempts():
    accounts = (
        account(Provider.GROQ, (model("g1"),)),
        account(Provider.GEMINI, (model("m1"),)),
    )
    pool = ModelPool(
        PoolConfig(accounts=accounts, max_attempts=1),
        transport_factory=lambda _: httpx.MockTransport(lambda r: httpx.Response(429)),
        credential_resolver=lambda _: "test-key",
    )
    budget = RunBudget(3, 100_000, 5)
    with pytest.raises(PoolUnavailable):
        call(pool, budget)
    assert budget.calls == 1


def test_paid_openrouter_config_invalid():
    with pytest.raises(ValidationError, match=":free"):
        account(Provider.OPENROUTER, (model("paid/model"),))


def test_byok_resolver_and_status_never_expose_key():
    settings = account(Provider.GROQ, (model("g1"),))

    def transport(profile):
        def handler(request):
            assert request.headers["authorization"] == "Bearer workspace-key"
            assert "workspace-key" not in request.content.decode()
            return response(profile)

        return httpx.MockTransport(handler)

    pool = ModelPool(
        PoolConfig(accounts=(settings,)),
        transport_factory=transport,
        credential_resolver=lambda _: "workspace-key",
    )
    assert call(pool).value.summary == "ok"
    assert "workspace-key" not in json.dumps(pool.status())


def test_context_budget_skips_large_route_without_spending_attempt():
    pool = ModelPool(
        PoolConfig(
            accounts=(
                account(Provider.GROQ, (model("large", max_output_tokens=4096),)),
                account(Provider.GEMINI, (model("small", latency=200),)),
            ),
            max_attempts=1,
        ),
        transport_factory=lambda p: httpx.MockTransport(lambda r: response(p)),
        credential_resolver=lambda _: "test-key",
    )
    budget = RunBudget(2, 1500, 5)
    assert call(pool, budget).usage.model == "small"
    assert budget.calls == 1
    budget.calls = budget.max_calls
    with pytest.raises(BudgetExceeded):
        call(pool, budget)


def test_status_refreshes_exhausted_daily_quota():
    pool = ModelPool(
        PoolConfig(accounts=(account(Provider.GROQ, (model("g1"),), daily_calls=1),)),
        transport_factory=lambda p: httpx.MockTransport(lambda r: response(p)),
        credential_resolver=lambda _: "test-key",
    )
    call(pool)
    assert not pool.status()[0]["models"][0]["eligible"]
    quota = pool.accounts[Provider.GROQ].quota
    quota.day = datetime.now(UTC).date() - timedelta(days=1)
    pool.routes[0].gateway.quota.day = quota.day
    assert pool.status()[0]["daily_calls"] == 0
    assert pool.status()[0]["models"][0]["eligible"]


def test_custom_endpoint_needs_independent_approval():
    endpoint = "https://custom.example/v1"
    settings = account(
        Provider.COMPATIBLE,
        (model("custom"),),
        base_url=endpoint,
        approved_custom_endpoints=(endpoint,),
        key_env="CUSTOM_KEY",
    )
    with pytest.raises(ValueError, match="trusted server approval"):
        ModelPool(PoolConfig(accounts=(settings,)), credential_resolver=lambda _: "key")
    ModelPool(
        PoolConfig(accounts=(settings,)),
        credential_resolver=lambda _: "key",
        trusted_custom_endpoints=(endpoint,),
    )
    with pytest.raises(ValidationError, match="OpenRouter endpoints"):
        account(
            Provider.COMPATIBLE,
            (model("paid"),),
            base_url="https://openrouter.ai/api/v1",
            approved_custom_endpoints=("https://openrouter.ai/api/v1",),
            key_env="CUSTOM_KEY",
        )


@pytest.mark.parametrize(
    "error, fallback",
    [
        ("provider_dns_failed", True),
        ("provider_dns_unsafe_address", False),
        ("provider_refused_or_requested_tool", False),
    ],
)
def test_preflight_failure_policy(monkeypatch, error, fallback):
    original = ModelGateway.complete

    async def complete(self, *args, **kwargs):
        if self.profile.provider == Provider.GROQ:
            raise GatewayError(error)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(ModelGateway, "complete", complete)
    pool = ModelPool(
        PoolConfig(
            accounts=(
                account(Provider.GROQ, (model("g1"),)),
                account(Provider.GEMINI, (model("m1", latency=200),)),
            )
        ),
        transport_factory=lambda p: httpx.MockTransport(lambda r: response(p)),
        credential_resolver=lambda _: "test-key",
    )
    if fallback:
        assert call(pool).usage.model == "m1"
    else:
        with pytest.raises(GatewayError, match=error):
            call(pool)


def test_unicode_openrouter_host_cannot_bypass_free_guard():
    endpoint = "https://openrouter。ai/api/v1"
    with pytest.raises(ValidationError, match="OpenRouter endpoints"):
        account(
            Provider.COMPATIBLE,
            (model("paid"),),
            base_url=endpoint,
            approved_custom_endpoints=(endpoint,),
            key_env="CUSTOM_KEY",
        )


def test_resolver_failure_recovers_after_cooldown():
    failed = True

    def resolver(profile):
        if profile.provider == Provider.GROQ and failed:
            raise OSError("private vault details")
        return "test-key"

    pool = ModelPool(
        PoolConfig(
            accounts=(
                account(Provider.GROQ, (model("g1"),)),
                account(Provider.GEMINI, (model("m1", latency=200),)),
            )
        ),
        transport_factory=lambda p: httpx.MockTransport(lambda r: response(p)),
        credential_resolver=resolver,
    )
    assert call(pool).usage.model == "m1"
    assert not pool.status()[0]["disabled"]
    assert pool.status()[0]["cooldown_seconds"] > 0
    failed = False
    pool.accounts[Provider.GROQ].cooldown_until = 0
    assert call(pool).usage.model == "g1"


def test_pool_waits_for_a_short_cooldown_only_when_configured(monkeypatch):
    calls = []
    slept = []

    def transport(profile):
        def handler(request):
            calls.append(profile.model)
            return (
                httpx.Response(429, headers={"Retry-After": "0"})
                if len(calls) == 1
                else response(profile)
            )

        return httpx.MockTransport(handler)

    async def sleep(seconds):
        slept.append(seconds)
        for state in pool.accounts.values():
            state.cooldown_until = 0

    def build(**changes):
        return ModelPool(
            PoolConfig(
                accounts=(account(Provider.GROQ, (model("g1"),)),),
                rate_limit_cooldown_seconds=2,
                **changes,
            ),
            transport_factory=transport,
            credential_resolver=lambda profile: "test-key-groq",
        )

    monkeypatch.setattr("causivern_agent.model_pool.asyncio.sleep", sleep)
    pool = build()
    with pytest.raises(PoolUnavailable):
        call(pool)
    assert slept == []
    calls.clear()
    pool = build(max_wait_seconds=10)
    assert call(pool, RunBudget(6, 100_000, 30)).usage.model == "g1"
    assert calls == ["g1", "g1"] and len(slept) == 1


def test_oversized_request_moves_to_another_route_without_disabling_it():
    def transport(profile):
        return httpx.MockTransport(
            lambda request: (
                httpx.Response(413)
                if profile.provider == Provider.GROQ
                else response(profile)
            )
        )

    pool = ModelPool(
        PoolConfig(
            accounts=(
                account(Provider.GROQ, (model("g1"),)),
                account(Provider.GEMINI, (model("m1", latency=200),)),
            )
        ),
        transport_factory=transport,
        credential_resolver=lambda profile: "test-key-" + profile.provider.value,
    )
    assert call(pool).usage.model == "m1"
    assert not any(route.disabled for route in pool.routes)


def test_429_rests_only_one_model_when_limits_are_per_model(monkeypatch):
    seen = []
    now = [1_000.0]
    monkeypatch.setattr("causivern_agent.model_pool.monotonic", lambda: now[0])

    def transport(profile):
        def handler(request):
            seen.append(profile.model)
            return httpx.Response(429) if profile.model == "g1" else response(profile)

        return httpx.MockTransport(handler)

    pool = ModelPool(
        PoolConfig(
            accounts=(
                account(
                    Provider.GROQ,
                    (model("g1"), model("g2", latency=110)),
                    limits_per_model=True,
                ),
            )
        ),
        transport_factory=transport,
        credential_resolver=lambda profile: "test-key-groq",
    )
    assert call(pool).usage.model == "g2"
    assert call(pool).usage.model == "g2"
    assert seen == ["g1", "g2", "g2"]
    # Rested, not switched off: the model may be used once its cooldown is over.
    limited = pool.routes[0]
    assert not limited.disabled
    wait = limited.cooldown_until - now[0]
    assert 0 < wait <= pool.config.rate_limit_cooldown_seconds
