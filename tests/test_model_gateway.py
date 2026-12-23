"""Offline provider, policy, retry and structured-output regression tests."""

import asyncio
import json

import httpx
import pytest
from causivern_agent.budget import BudgetExceeded, ProfileQuota, RunBudget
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


def gateway_for(settings, **kwargs):
    return ModelGateway(settings, quota=ProfileQuota(settings), **kwargs)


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

    gateway = gateway_for(settings, transport=httpx.MockTransport(handler))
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

    async def fake_getaddrinfo(self, host, port, **kwargs):
        return [(2, 1, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", fake_getaddrinfo)

    def handler(request):
        assert request.headers["authorization"] == "Bearer custom"
        assert str(request.url) == "https://93.184.216.34/v1/chat/completions"
        assert request.headers["host"] == "models.example"
        assert request.extensions["sni_hostname"] == "models.example"
        return response()

    assert run(
        gateway_for(settings, transport=httpx.MockTransport(handler))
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

    gateway = gateway_for(profile(**change), transport=httpx.MockTransport(handler))
    with pytest.raises(GatewayError, match=error):
        run(gateway, data_kind=kind)


@pytest.mark.parametrize("first", [408, 429, 503, "invalid", "malformed"])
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
    result = run(gateway_for(profile(), transport=httpx.MockTransport(handler)), budget)
    assert result.usage.model_calls == 2
    assert result.usage.input_tokens == (60 if first == "invalid" else None)
    assert hits == budget.calls == 2
    assert len(budget.usage) == 2
    assert budget.usage[0].input_tokens == (30 if first == "invalid" else None)
    assert budget.usage[1].input_tokens == 30


def test_timeout_and_budget(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-api-key-not-in-output")

    async def handler(request):
        await asyncio.sleep(0.05)
        return response()

    gateway = gateway_for(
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

    gateway = gateway_for(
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
        (
            response(content='{"summary":"synthetic-api-key-not-in-output"}'),
            "sensitive_data",
        ),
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
        run(gateway_for(profile(), transport=httpx.MockTransport(handler)))
    assert hits == 1


@pytest.mark.parametrize(
    "content",
    [
        '{"summary":"grant loader@example.com the role"}',
        '{"summary":"grant loader\\u0040example.com the role"}',
    ],
)
def test_account_names_in_an_answer_are_masked_not_fatal(monkeypatch, content):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-api-key-not-in-output")
    gateway = gateway_for(
        profile(),
        transport=httpx.MockTransport(lambda request: response(content=content)),
    )
    assert run(gateway).value.summary == "grant [REDACTED] the role"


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
    gateway = gateway_for(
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

    completion = run(gateway_for(settings, transport=httpx.MockTransport(handler)))
    assert completion.usage.model == "test/model-v1"


def test_missing_key_and_no_credentials_on_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    gateway = gateway_for(
        profile(),
        transport=httpx.MockTransport(
            lambda request: pytest.fail("unexpected outbound request")
        ),
    )
    with pytest.raises(GatewayError, match="credential is unavailable"):
        run(gateway)


def test_daily_and_incident_call_limit(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    gateway = gateway_for(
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
        run(gateway_for(settings))


def test_reported_cost_is_unknown_unless_explicit(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    gateway = gateway_for(
        profile(), transport=httpx.MockTransport(lambda request: response())
    )
    assert run(gateway).usage.cost_microusd is None
    gateway = gateway_for(
        profile(),
        transport=httpx.MockTransport(lambda request: response(usage={"cost": 0})),
    )
    assert run(gateway).usage.cost_microusd == 0


def test_profile_is_revalidated_on_gateway_creation():
    unsafe = profile().model_copy(update={"base_url": "https://unapproved.example/v1"})
    with pytest.raises(ValidationError, match="allowlisted"):
        gateway_for(unsafe)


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
        run(gateway_for(profile(), transport=httpx.MockTransport(handler)), budget)
    assert calls == 1
    assert budget.usage[0].model_calls == 1


def test_system_role_and_overlong_prompt_rejected(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    with pytest.raises(ValidationError):
        Message(role="system", content="Untrusted")
    gateway = gateway_for(
        profile(),
        transport=httpx.MockTransport(
            lambda request: pytest.fail("unexpected model request")
        ),
    )
    budget = RunBudget(1, 100_000, 5)
    unsafe = Message(role="user", content="Untrusted").model_copy(
        update={"role": "system"}
    )
    with pytest.raises(GatewayError, match="invalid caller message"):
        asyncio.run(
            gateway.complete(
                [unsafe], Result, budget, prompt_version="v1", data_kind="synthetic"
            )
        )
    with pytest.raises(GatewayError, match="prompt version"):
        asyncio.run(
            gateway.complete(
                [Message(role="user", content="Test")],
                Result,
                budget,
                prompt_version="x" * 513,
                data_kind="synthetic",
            )
        )
    assert budget.calls == 0


def test_explicit_shared_quota_and_rollback(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    settings = profile(daily_calls=1)
    quota = ProfileQuota(settings)
    transport = httpx.MockTransport(lambda request: response())
    first = ModelGateway(settings, quota=quota, transport=transport)
    second = ModelGateway(settings, quota=quota, transport=transport)
    assert run(first).value.summary
    budget = RunBudget(1, 100_000, 5)
    with pytest.raises(BudgetExceeded, match="quota"):
        run(second, budget)
    assert budget.calls == budget.reserved_tokens == 0
    assert quota.daily_calls == 1


def test_compressed_response_denied(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    import gzip

    body = gzip.compress(b'{"summary":"test"}')
    gateway = gateway_for(
        profile(),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, content=body, headers={"Content-Encoding": "gzip"}
            )
        ),
    )
    with pytest.raises(GatewayError, match="compressed_response"):
        run(gateway)


def test_http_date_retry_after():
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    header = format_datetime(datetime.now(UTC) + timedelta(seconds=3), usegmt=True)
    assert 0 < ModelGateway._retry_delay(header) <= 3
    assert ModelGateway._retry_delay("60") == 60
    assert ModelGateway._retry_delay("invalid") > 5


def test_nonfinite_timeout_rejected():
    with pytest.raises(ValidationError):
        profile(timeout_seconds=float("nan"))


def test_known_overrun_usage_preserved(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key-for-auth")
    budget = RunBudget(2, 100_000, 10)
    gateway = gateway_for(
        profile(),
        transport=httpx.MockTransport(
            lambda request: response(
                usage={"prompt_tokens": 200_000, "completion_tokens": 50}
            )
        ),
    )
    with pytest.raises(BudgetExceeded, match="reservation"):
        run(gateway, budget)
    assert budget.usage[0].input_tokens == 200_000
    assert budget.usage[0].output_tokens == 50
