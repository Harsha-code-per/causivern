"""Offline provider, policy, retry and structured-output regression tests."""

import asyncio
import json

import httpx
import pytest
from causivern_agent.budget import BudgetExceeded, RunBudget
from causivern_agent.fixture_gateway import FixtureGateway
from causivern_agent.model_config import (
    DEFAULT_ENDPOINTS,
    DEFAULT_KEYS,
    ModelProfile,
    Provider,
)
from causivern_agent.model_gateway import GatewayError, Message, ModelGateway
from pydantic import BaseModel, ConfigDict, ValidationError


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: str


def profile(provider=Provider.GROQ, **changes):
    config = {
        "provider": provider,
        "model": "test/model:free" if provider == Provider.OPENROUTER else "test/model",
        "free_access_confirmed": True,
        "context_tokens": 16_000,
        "max_output_tokens": 128,
        "calls_per_minute": 10,
        "daily_calls": 20,
        "daily_tokens": 200_000,
    }
    return ModelProfile.model_validate(config | changes)


def response(model="test/model", content='{"summary":"synthetic result"}', **changes):
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 5},
        }
        | changes,
    )


def run(gateway, budget=None, data_kind="synthetic", message="Synthetic incident"):
    return asyncio.run(
        gateway.complete(
            [Message(role="user", content=message)],
            Result,
            budget or RunBudget(4, 100_000, 10),
            prompt_version="v1",
            data_kind=data_kind,
        )
    )


@pytest.mark.parametrize("provider", list(DEFAULT_ENDPOINTS))
def test_provider_request_and_auth_isolation(monkeypatch, provider):
    settings = profile(provider, response_mode="json_object")
    for name in DEFAULT_KEYS.values():
        monkeypatch.setenv(name, name + "_synthetic")

    def handler(request):
        assert str(request.url) == DEFAULT_ENDPOINTS[provider] + "/chat/completions"
        assert (
            request.headers["authorization"]
            == f"Bearer {DEFAULT_KEYS[provider]}_synthetic"
        )
        payload = json.loads(request.content)
        assert payload["model"] == settings.model
        assert payload["response_format"] == {"type": "json_object"}
        if provider == Provider.OPENROUTER:
            assert payload["provider"] == {
                "allow_fallbacks": False,
                "max_price": {"prompt": 0, "completion": 0},
            }
        assert "GROQ_API_KEY_synthetic" not in request.content.decode()
        assert "test@example.com" not in request.content.decode()
        return response(settings.model)

    gateway = ModelGateway(settings, transport=httpx.MockTransport(handler))
    result = run(gateway, message="GROQ_API_KEY_synthetic and test@example.com")
    assert result.value.summary == "synthetic result"
    assert result.usage.model == settings.model
    assert result.usage.input_tokens == 30


@pytest.mark.parametrize(
    "change",
    [
        {"base_url": "https://unapproved.example/v1"},
        {
            "base_url": "http://169.254.169.254/v1",
            "approved_custom_endpoints": ["http://169.254.169.254/v1"],
        },
        {
            "base_url": "https://127.0.0.1/v1",
            "approved_custom_endpoints": ["https://127.0.0.1/v1"],
        },
        {
            "base_url": "https://example.com/v1?key=bad",
            "approved_custom_endpoints": ["https://example.com/v1?key=bad"],
        },
        {"key_env": "NVIDIA_API_KEY"},
        {"max_output_tokens": 16_000},
    ],
)
def test_invalid_profiles(change):
    with pytest.raises(ValidationError):
        profile(**change)


def test_custom_endpoint_uses_dedicated_key(monkeypatch):
    settings = profile(
        Provider.COMPATIBLE,
        base_url="https://models.example/v1",
        approved_custom_endpoints=["https://models.example/v1"],
        key_env="CUSTOM_MODEL_KEY",
    )
    monkeypatch.setenv("CUSTOM_MODEL_KEY", "custom")

    def handler(request):
        assert request.headers["authorization"] == "Bearer custom"
        assert str(request.url) == "https://models.example/v1/chat/completions"
        return response()

    assert run(
        ModelGateway(settings, transport=httpx.MockTransport(handler))
    ).value.summary


def test_openrouter_paid_model_denied():
    with pytest.raises(ValidationError, match=":free"):
        profile(Provider.OPENROUTER, model="test/paid")


@pytest.mark.parametrize(
    "change,kind,error",
    [
        ({"free_access_confirmed": False}, "synthetic", "free access"),
        ({}, "redacted", "not approved"),
    ],
)
def test_blocked_before_call(monkeypatch, change, kind, error):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-api-key-not-in-output")

    def handler(request):
        pytest.fail("unexpected outbound request")

    gateway = ModelGateway(profile(**change), transport=httpx.MockTransport(handler))
    with pytest.raises(GatewayError, match=error):
        run(gateway, data_kind=kind)


@pytest.mark.parametrize("first", [429, 503, "invalid", "malformed"])
def test_bounded_retry(monkeypatch, first):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-api-key-not-in-output")
    hits = 0

    def handler(request):
        nonlocal hits
        hits += 1
        if hits == 1:
            if isinstance(first, int):
                return httpx.Response(first)
            if first == "invalid":
                return response(content='{"unexpected":true}')
            return httpx.Response(200, content=b"not json")
        return response()

    budget = RunBudget(2, 100_000, 5)
    result = run(
        ModelGateway(profile(), transport=httpx.MockTransport(handler)), budget
    )
    assert result.usage.model_calls == 2
    assert result.usage.input_tokens is None
    assert hits == budget.calls == 2


def test_timeout_and_budget(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-api-key-not-in-output")

    async def handler(request):
        await asyncio.sleep(0.05)
        return response()

    gateway = ModelGateway(
        profile(timeout_seconds=0.01, retry_limit=0),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(GatewayError, match="timeout"):
        run(gateway)
    with pytest.raises(BudgetExceeded):
        run(gateway, RunBudget(1, 1, 1))


def test_quota_and_retry_after(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-api-key-not-in-output")
    hits = 0

    def handler(request):
        nonlocal hits
        hits += 1
        return httpx.Response(429, headers={"Retry-After": "60"})

    gateway = ModelGateway(
        profile(daily_calls=1), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(GatewayError, match="429"):
        run(gateway)
    with pytest.raises(BudgetExceeded, match="quota"):
        run(gateway)
    assert hits == 1


@pytest.mark.parametrize(
    "result,error",
    [
        (httpx.Response(302, headers={"Location": "https://evil.example/v1"}), "302"),
        (response("other/model"), "unapproved_model"),
        (response(content='{"summary":"synthetic@example.com"}'), "sensitive_data"),
        (response(usage={"cost": 0.01}), "nonzero_cost"),
    ],
)
def test_reject_unsafe_results(monkeypatch, result, error):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-api-key-not-in-output")
    hits = 0

    def handler(request):
        nonlocal hits
        hits += 1
        return result

    with pytest.raises(GatewayError, match=error):
        run(ModelGateway(profile(), transport=httpx.MockTransport(handler)))
    assert hits == 1


def test_fixture_no_credentials(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    gateway = FixtureGateway(['{"summary":"synthetic result"}'])
    result = run(gateway)
    assert result.usage.provider == "fixture"
    assert result.usage.input_tokens == 0
    with pytest.raises(GatewayError, match="exhausted"):
        run(gateway)


def test_failed_attempt_usage_recorded(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    budget = RunBudget(2, 100_000, 5)
    gateway = ModelGateway(
        profile(retry_limit=0),
        transport=httpx.MockTransport(lambda request: httpx.Response(503)),
    )
    with pytest.raises(GatewayError, match="503"):
        run(gateway, budget)
    assert budget.calls == 1
    assert sum(entry.model_calls for entry in budget.usage) == 1
    assert budget.usage[0].input_tokens is None


def test_schema_mode_and_returned_model_alias(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    settings = profile(
        response_mode="json_schema", allowed_returned_models=["test/model-v1"]
    )

    def handler(request):
        data = json.loads(request.content)
        assert (
            data["response_format"]["json_schema"]["schema"]
            == Result.model_json_schema()
        )
        return response("test/model-v1")

    completion = run(ModelGateway(settings, transport=httpx.MockTransport(handler)))
    assert completion.usage.model == "test/model-v1"


def test_missing_key_and_no_credentials_on_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    gateway = ModelGateway(
        profile(),
        transport=httpx.MockTransport(
            lambda request: pytest.fail("unexpected outbound request")
        ),
    )
    with pytest.raises(GatewayError, match="credential is unavailable"):
        run(gateway)


def test_daily_and_incident_call_limit(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    gateway = ModelGateway(
        profile(), transport=httpx.MockTransport(lambda request: response())
    )
    budget = RunBudget(1, 100_000, 10)
    assert run(gateway, budget).value.summary
    with pytest.raises(BudgetExceeded, match="budget exhausted"):
        run(gateway, budget)
    assert sum(entry.model_calls for entry in budget.usage) == 1


def test_custom_endpoint_dns_rejects_private_address(monkeypatch):
    import socket

    settings = profile(
        Provider.COMPATIBLE,
        base_url="https://models.example/v1",
        approved_custom_endpoints=["https://models.example/v1"],
        key_env="CUSTOM_MODEL_KEY",
    )
    monkeypatch.setenv("CUSTOM_MODEL_KEY", "test-dedicated-key")

    async def fake_getaddrinfo(self, host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(GatewayError, match="nonpublic_address"):
        run(ModelGateway(settings))


def test_reported_cost_is_unknown_unless_explicit(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    gateway = ModelGateway(
        profile(), transport=httpx.MockTransport(lambda request: response())
    )
    assert run(gateway).usage.cost_microusd is None
    gateway = ModelGateway(
        profile(),
        transport=httpx.MockTransport(lambda request: response(usage={"cost": 0})),
    )
    assert run(gateway).usage.cost_microusd == 0


def test_profile_is_revalidated_on_gateway_creation():
    unsafe = profile().model_copy(update={"base_url": "https://unapproved.example/v1"})
    with pytest.raises(ValidationError, match="allowlisted"):
        ModelGateway(unsafe)


@pytest.mark.parametrize(
    ("reported", "error"),
    [
        ({"cost": 0.01}, "nonzero_cost"),
        ({"completion_tokens": 200}, "output limit"),
        ({"prompt_tokens": 200_000}, "reservation"),
    ],
)
def test_reported_policy_violation_stops_before_malformed_output_retry(
    monkeypatch, reported, error
):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return response(content="invalid output", usage=reported)

    budget = RunBudget(4, 100_000, 10)
    with pytest.raises((GatewayError, BudgetExceeded), match=error):
        run(ModelGateway(profile(), transport=httpx.MockTransport(handler)), budget)
    assert calls == 1
    assert budget.usage[0].model_calls == 1
