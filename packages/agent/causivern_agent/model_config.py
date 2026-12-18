"""Trusted server-side configuration for free model providers."""

import os
from enum import StrEnum
from ipaddress import ip_address
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Provider(StrEnum):
    NVIDIA = "nvidia"
    AMD = "amd"
    GROQ = "groq"
    GEMINI = "gemini"
    OPENROUTER = "openrouter"
    COMPATIBLE = "compatible"


DEFAULT_ENDPOINTS = {
    Provider.NVIDIA: "https://integrate.api.nvidia.com/v1",
    Provider.AMD: "https://api.fireworks.ai/inference/v1",
    Provider.GROQ: "https://api.groq.com/openai/v1",
    Provider.GEMINI: "https://generativelanguage.googleapis.com/v1beta/openai",
    Provider.OPENROUTER: "https://openrouter.ai/api/v1",
}
DEFAULT_KEYS = {
    Provider.NVIDIA: "NVIDIA_API_KEY",
    Provider.AMD: "FIREWORKS_API_KEY",
    Provider.GROQ: "GROQ_API_KEY",
    Provider.GEMINI: "GEMINI_API_KEY",
    Provider.OPENROUTER: "OPENROUTER_API_KEY",
}

Positive = Annotated[int, Field(gt=0)]
Name = Annotated[str, Field(min_length=1, max_length=512)]


def validate_endpoint(endpoint: str, *, allow_loopback: bool) -> str:
    """Accept canonical HTTPS URLs, or explicitly approved loopback development."""
    parts = urlsplit(endpoint)
    if (
        not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or "%" in endpoint
        or "\\" in endpoint
        or any(char.isspace() for char in endpoint)
    ):
        raise ValueError("invalid model endpoint")
    try:
        address = ip_address(parts.hostname)
    except ValueError:
        address = None
    if (
        address is not None
        and not address.is_global
        and not (allow_loopback and address.is_loopback)
    ):
        raise ValueError("model endpoint cannot target a non-public address")
    if parts.hostname == "localhost" and not allow_loopback:
        raise ValueError("loopback requires explicit local configuration")
    if parts.scheme != "https" and not (
        parts.scheme == "http"
        and allow_loopback
        and (parts.hostname == "localhost" or (address and address.is_loopback))
    ):
        raise ValueError("model endpoint requires HTTPS")
    if any(segment in (".", "..") for segment in parts.path.split("/")):
        raise ValueError("model endpoint cannot contain path traversal")
    # Access the parsed port to reject malformed or out-of-range ports.
    _ = parts.port
    return endpoint.rstrip("/")


class ModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Provider
    model: Name
    base_url: str | None = None
    key_env: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$")] | None = None
    approved_custom_endpoints: tuple[str, ...] = ()
    allow_loopback: bool = False
    free_access_confirmed: bool = False
    external_redacted_data_approved: bool = False
    response_mode: Literal["prompt_json", "json_object", "json_schema"] = "prompt_json"
    allowed_returned_models: tuple[Name, ...] = ()
    context_tokens: Positive
    max_output_tokens: Positive
    timeout_seconds: Annotated[float, Field(gt=0, le=120, allow_inf_nan=False)] = 30
    retry_limit: Annotated[int, Field(ge=0, le=2)] = 1
    calls_per_minute: Positive
    daily_calls: Positive
    daily_tokens: Positive

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        if self.max_output_tokens >= self.context_tokens:
            raise ValueError("output limit must be smaller than context limit")
        if self.provider == Provider.OPENROUTER and not self.model.endswith(":free"):
            raise ValueError("OpenRouter requires an exact :free model ID")
        # OpenRouter may normalize the returned ID by dropping :free.
        if self.provider == Provider.OPENROUTER and any(
            model not in (self.model, self.model.removesuffix(":free"))
            for model in self.allowed_returned_models
        ):
            raise ValueError(
                "OpenRouter returned alias must refer to the requested free model"
            )
        endpoint = self.base_url or DEFAULT_ENDPOINTS.get(self.provider)
        if not endpoint:
            raise ValueError(
                "compatible provider needs an explicitly configured endpoint"
            )
        normalized = validate_endpoint(endpoint, allow_loopback=self.allow_loopback)
        built_in = DEFAULT_ENDPOINTS.get(self.provider)
        hostname = httpx.URL(normalized).raw_host.decode("ascii").rstrip(".").lower()
        if (
            hostname == "openrouter.ai" or hostname.endswith(".openrouter.ai")
        ) and self.provider != Provider.OPENROUTER:
            raise ValueError(
                "OpenRouter endpoints require the OpenRouter free-only provider"
            )
        approved = {
            validate_endpoint(item, allow_loopback=self.allow_loopback)
            for item in self.approved_custom_endpoints
        }
        if normalized != built_in and normalized not in approved:
            raise ValueError("model endpoint is not allowlisted for this profile")
        if self.key_env in DEFAULT_KEYS.values() and self.key_env != DEFAULT_KEYS.get(
            self.provider
        ):
            raise ValueError(
                "credential environment variable belongs to another provider"
            )
        # A named provider's built-in credential may never be sent to a custom host.
        if normalized != built_in and (
            self.key_env is None or self.key_env in DEFAULT_KEYS.values()
        ):
            raise ValueError(
                "custom endpoint needs a dedicated credential environment variable"
            )
        return self

    @property
    def endpoint(self) -> str:
        return (
            validate_endpoint(
                self.base_url or DEFAULT_ENDPOINTS[self.provider],
                allow_loopback=self.allow_loopback,
            )
            + "/chat/completions"
        )

    def credential(self) -> str:
        if not self.free_access_confirmed:
            raise ValueError("free access must be confirmed before an external call")
        key_name = self.key_env or DEFAULT_KEYS.get(self.provider)
        if not key_name or not (key := os.getenv(key_name)):
            raise ValueError("configured model credential is unavailable")
        return key
