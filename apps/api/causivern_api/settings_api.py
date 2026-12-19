"""Authenticated FastAPI router for write-only BYOK model provider settings.

Mount this router on the authenticated Run API once #13 lands. Callers never
supply workspace_id directly; it comes exclusively from the injected auth
dependency. Responses set Cache-Control: no-store and never return credentials.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from causivern_agent.byok import (
    ByokError,
    ByokSettingsService,
    CredentialMetadata,
    ProviderSettings,
    ProviderStatusView,
)
from causivern_agent.model_catalog import CatalogModel
from causivern_agent.model_config import Provider
from causivern_agent.model_pool import PoolModel
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

WorkspaceAuth = Callable[..., str]


class PutCredentialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    api_key: Annotated[str, Field(min_length=1, max_length=2048)]


class BindEnvRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    env_var: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,127}$")]


class UpdateProviderConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    base_url: str | None = None
    free_access_confirmed: bool = False
    external_redacted_data_approved: bool = False
    calls_per_minute: Annotated[int, Field(gt=0)] = 5
    daily_calls: Annotated[int, Field(gt=0)] = 20
    daily_tokens: Annotated[int, Field(gt=0)] = 100_000
    models: Annotated[tuple[PoolModel, ...], Field(min_length=1, max_length=20)]


class DeleteCredentialResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    deleted: bool
    provider: Provider


class DiscoveryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Provider
    models: tuple[CatalogModel, ...]


_ERROR_STATUS: dict[str, int] = {
    "invalid_workspace": 403,
    "provider_not_approved": 403,
    "provider_busy": 409,
    "catalog_invalid_page_token": 502,
    "catalog_pagination_limit": 502,
    "invalid_credential": 422,
    "invalid_provider_config": 422,
    "env_reference_not_allowed": 403,
    "custom_endpoint_not_trusted": 403,
    "free_access_not_confirmed": 403,
    "credential_not_found": 404,
    "discovery_unavailable": 400,
    "credential_store_corrupt": 500,
    "credential_store_unsafe_path": 500,
    "catalog_provider_or_credential_unavailable": 404,
    "catalog_request_failed": 502,
    "catalog_invalid_response": 502,
    "catalog_response_too_large": 502,
    "catalog_compressed_response": 502,
}


def _http_error(exc: ByokError) -> HTTPException:
    code = str(exc)
    if code.startswith("catalog_http_"):
        return HTTPException(
            status_code=502,
            detail={"error": "catalog_upstream_error"},
            headers={"Cache-Control": "no-store"},
        )
    status = _ERROR_STATUS.get(code, 400)
    return HTTPException(
        status_code=status,
        detail={"error": code},
        headers={"Cache-Control": "no-store"},
    )


def install_safe_validation_handler(app: FastAPI) -> None:
    """Strip submitted input values from 422 errors so credentials never echo."""

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": "invalid request"},
            headers={"Cache-Control": "no-store"},
        )


def create_settings_router(
    service: ByokSettingsService,
    require_workspace: WorkspaceAuth,
) -> APIRouter:
    router = APIRouter(prefix="/settings/providers", tags=["provider-settings"])

    @router.get("", response_model=list[ProviderStatusView])
    def list_providers(
        response: Response,
        workspace_id: str = Depends(require_workspace),
    ) -> list[ProviderStatusView]:
        response.headers["Cache-Control"] = "no-store"
        try:
            return service.list_providers(workspace_id)
        except ByokError as exc:
            raise _http_error(exc) from None

    @router.put("/{provider}/credential", response_model=CredentialMetadata)
    def put_credential(
        provider: Provider,
        body: PutCredentialRequest,
        response: Response,
        workspace_id: str = Depends(require_workspace),
    ) -> CredentialMetadata:
        response.headers["Cache-Control"] = "no-store"
        try:
            return service.put_credential(workspace_id, provider, body.api_key)
        except ByokError as exc:
            raise _http_error(exc) from None

    @router.put("/{provider}/env-reference", response_model=CredentialMetadata)
    def bind_env_reference(
        provider: Provider,
        body: BindEnvRequest,
        response: Response,
        workspace_id: str = Depends(require_workspace),
    ) -> CredentialMetadata:
        response.headers["Cache-Control"] = "no-store"
        try:
            return service.bind_env_reference(workspace_id, provider, body.env_var)
        except ByokError as exc:
            raise _http_error(exc) from None

    @router.delete("/{provider}/credential", response_model=DeleteCredentialResponse)
    def delete_credential(
        provider: Provider,
        response: Response,
        workspace_id: str = Depends(require_workspace),
    ) -> DeleteCredentialResponse:
        response.headers["Cache-Control"] = "no-store"
        try:
            deleted = service.delete_credential(workspace_id, provider)
            return DeleteCredentialResponse(deleted=deleted, provider=provider)
        except ByokError as exc:
            raise _http_error(exc) from None

    @router.put("/{provider}/config", response_model=ProviderStatusView)
    def configure_provider(
        provider: Provider,
        body: UpdateProviderConfigRequest,
        response: Response,
        workspace_id: str = Depends(require_workspace),
    ) -> ProviderStatusView:
        response.headers["Cache-Control"] = "no-store"
        try:
            settings = ProviderSettings(
                provider=provider,
                base_url=body.base_url,
                free_access_confirmed=body.free_access_confirmed,
                external_redacted_data_approved=body.external_redacted_data_approved,
                calls_per_minute=body.calls_per_minute,
                daily_calls=body.daily_calls,
                daily_tokens=body.daily_tokens,
                models=body.models,
            )
            return service.configure_provider(workspace_id, settings)
        except ByokError as exc:
            raise _http_error(exc) from None

    @router.post("/{provider}/discover", response_model=DiscoveryResponse)
    async def discover_provider_models(
        provider: Provider,
        response: Response,
        workspace_id: str = Depends(require_workspace),
        free_access_confirmed: bool = False,
    ) -> DiscoveryResponse:
        response.headers["Cache-Control"] = "no-store"
        try:
            models = await service.discover_provider_models(
                workspace_id, provider, free_access_confirmed=free_access_confirmed
            )
            return DiscoveryResponse(provider=provider, models=models)
        except ByokError as exc:
            raise _http_error(exc) from None

    return router
