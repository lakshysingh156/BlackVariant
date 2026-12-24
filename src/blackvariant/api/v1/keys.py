"""API key listing and revocation under /v1/api-keys. Key creation is CLI-only in M1."""

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.audit import record_audit
from blackvariant.api.deps import AuthContext, get_session, require_member, require_viewer
from blackvariant.api.errors import PROBLEM_TYPE_PREFIX, problem_response
from blackvariant.api.v1.schemas import ApiKeyListResponse, ApiKeyOut
from blackvariant.db import repositories

router = APIRouter(prefix="/v1/api-keys", tags=["api-keys"])


@router.get("", response_model=ApiKeyListResponse, summary="List API keys for the project")
async def list_keys(
    auth: AuthContext = Depends(require_viewer),
    session: AsyncSession = Depends(get_session),
) -> ApiKeyListResponse:
    keys = await repositories.list_api_keys(session, project_id=auth.project_id)
    return ApiKeyListResponse(items=[ApiKeyOut.model_validate(key) for key in keys])


@router.delete("/{key_id}", response_model=ApiKeyOut, summary="Revoke an API key")
async def revoke_key(
    request: Request,
    key_id: uuid.UUID,
    auth: AuthContext = Depends(require_member),
    session: AsyncSession = Depends(get_session),
) -> ApiKeyOut | JSONResponse:
    key = await repositories.revoke_api_key(session, project_id=auth.project_id, key_id=key_id)
    if key is None:
        return problem_response(
            request,
            status=404,
            title="API Key Not Found",
            detail="No API key with that id exists in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}api-key-not-found",
        )
    await record_audit(
        session,
        request,
        auth,
        "api_key.revoked",
        target_type="api_key",
        target_id=str(key.id),
        metadata={"key_prefix": key.key_prefix, "name": key.name},
    )
    return ApiKeyOut.model_validate(key)
