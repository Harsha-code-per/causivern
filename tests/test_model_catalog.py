"""Authenticated, read-only discovery contracts."""

import asyncio

import httpx
import pytest
from causivern_agent.model_catalog import CatalogError, discover_models
from causivern_agent.model_config import Provider


def test_openrouter_zero_catalog_price():
    def handler(request):
        assert request.method == "GET"
        assert request.headers["authorization"] == "Bearer synthetic-key"
        assert "synthetic-key" not in str(request.url)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "test/free:free",
                        "context_length": 8192,
                        "pricing": {"prompt": "0", "completion": "0"},
                    },
                    {
                        "id": "test/paid",
                        "pricing": {"prompt": "0.1", "completion": "0"},
                    },
                ]
            },
        )

    rows = asyncio.run(
        discover_models(
            Provider.OPENROUTER, "synthetic-key", transport=httpx.MockTransport(handler)
        )
    )
    assert rows[0].zero_list_price is True
    assert rows[1].zero_list_price is False


def test_gemini_header_and_pagination():
    seen = []

    def handler(request):
        assert request.headers["x-goog-api-key"] == "synthetic-key"
        assert "synthetic-key" not in str(request.url)
        seen.append(request.url.params.get("pageToken"))
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/gemini-test-" + str(len(seen)),
                        "supportedGenerationMethods": ["generateContent"],
                        "inputTokenLimit": 1000,
                    },
                    {
                        "name": "models/embed",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ],
                **({"nextPageToken": "next"} if len(seen) == 1 else {}),
            },
        )

    rows = asyncio.run(
        discover_models(
            Provider.GEMINI, "synthetic-key", transport=httpx.MockTransport(handler)
        )
    )
    assert seen == [None, "next"]
    assert [row.id for row in rows] == ["gemini-test-1", "gemini-test-2"]


def test_catalog_error_does_not_expose_response():
    with pytest.raises(CatalogError, match="catalog_http_403") as error:
        asyncio.run(
            discover_models(
                Provider.GROQ,
                "synthetic-key",
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(403, text="synthetic-key")
                ),
            )
        )
    assert "synthetic-key" not in str(error.value)
