"""Read-only authenticated discovery of model metadata from approved providers."""

import json
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict

from .model_config import DEFAULT_ENDPOINTS, Provider

MAX_CATALOG_BYTES = 4 * 1024 * 1024


class CatalogError(RuntimeError):
    """Safe discovery error without credentials or provider response bodies."""


class CatalogModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str
    context_tokens: int | None = None
    max_output_tokens: int | None = None
    active: bool | None = None
    zero_list_price: bool | None = None
    supported_parameters: tuple[str, ...] = ()


def _positive(value: Any) -> int | None:
    return value if type(value) is int and value > 0 else None


def _zero_price(row: dict[str, Any]) -> bool | None:
    price = row.get("pricing")
    if not isinstance(price, dict):
        return None
    try:
        values = [Decimal(str(price[key])) for key in ("prompt", "completion")]
        return all(value.is_finite() and value == 0 for value in values)
    except (InvalidOperation, KeyError, ValueError):
        return None


async def _get(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    params: dict[str, str] | None = None,
) -> dict:
    try:
        async with client.stream(
            "GET", url, headers=headers, params=params
        ) as response:
            if response.status_code != 200:
                raise CatalogError(f"catalog_http_{response.status_code}")
            if response.headers.get(
                "Content-Encoding", "identity"
            ).lower().strip() not in ("", "identity"):
                raise CatalogError("catalog_compressed_response")
            if response.is_stream_consumed:
                content = response.content
            else:
                chunks = bytearray()
                async for chunk in response.aiter_raw(chunk_size=16_384):
                    if len(chunks) + len(chunk) > MAX_CATALOG_BYTES:
                        raise CatalogError("catalog_response_too_large")
                    chunks.extend(chunk)
                content = bytes(chunks)
            if len(content) > MAX_CATALOG_BYTES:
                raise CatalogError("catalog_response_too_large")
        result = json.loads(content)
        if not isinstance(result, dict):
            raise CatalogError("catalog_invalid_response")
        return result
    except (httpx.HTTPError, ValueError, RecursionError):
        raise CatalogError("catalog_request_failed") from None


async def discover_models(
    provider: Provider,
    credential: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[CatalogModel, ...]:
    """Use built-in endpoints only. Does not make inference calls or infer plan eligibility."""

    if provider not in DEFAULT_ENDPOINTS or not credential.strip():
        raise CatalogError("catalog_provider_or_credential_unavailable")
    headers = {"Accept-Encoding": "identity", "Accept": "application/json"}
    if provider == Provider.GEMINI:
        headers["x-goog-api-key"] = credential
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        params = {"pageSize": "1000"}
    else:
        headers["Authorization"] = f"Bearer {credential}"
        url = DEFAULT_ENDPOINTS[provider] + "/models"
        params = {}
    result: list[CatalogModel] = []
    async with httpx.AsyncClient(
        transport=transport, timeout=25, trust_env=False, follow_redirects=False
    ) as client:
        for _ in range(5):
            data = await _get(client, url, headers, params)
            rows = data.get("models" if provider == Provider.GEMINI else "data")
            if not isinstance(rows, list):
                raise CatalogError("catalog_invalid_response")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                if provider == Provider.GEMINI:
                    # Audio/image variants may still report generateContent;
                    # curated configuration selects the appropriate text models.
                    if "generateContent" not in row.get(
                        "supportedGenerationMethods", []
                    ):
                        continue
                    name = row.get("name")
                    if isinstance(name, str):
                        name = name.removeprefix("models/")
                    context, maximum = (
                        row.get("inputTokenLimit"),
                        row.get("outputTokenLimit"),
                    )
                else:
                    name = row.get("id")
                    context = row.get("context_window") or row.get("context_length")
                    top = row.get("top_provider")
                    maximum = row.get("max_completion_tokens") or (
                        top.get("max_completion_tokens")
                        if isinstance(top, dict)
                        else None
                    )
                if (
                    not isinstance(name, str)
                    or not name
                    or len(name) > 512
                    or credential in name
                ):
                    continue
                flags = row.get("supported_parameters")
                result.append(
                    CatalogModel(
                        id=name,
                        context_tokens=_positive(context),
                        max_output_tokens=_positive(maximum),
                        active=row.get("active")
                        if isinstance(row.get("active"), bool)
                        else None,
                        zero_list_price=_zero_price(row),
                        supported_parameters=tuple(
                            value
                            for value in flags
                            if isinstance(value, str) and credential not in value
                        )
                        if isinstance(flags, list)
                        else (),
                    )
                )
            next_page = (
                data.get("nextPageToken") if provider == Provider.GEMINI else None
            )
            if not next_page:
                return tuple(result)
            if not isinstance(next_page, str):
                raise CatalogError("catalog_invalid_page_token")
            params["pageToken"] = next_page
    raise CatalogError("catalog_pagination_limit")
