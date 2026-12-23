"""Shared FastAPI dependencies: DB session and API key authentication."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.db import repositories
from blackvariant.security.keys import API_KEY_PREFIX


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


@dataclass(frozen=True)
class AuthContext:
    project_id: uuid.UUID
    api_key_id: uuid.UUID


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def require_api_key(
    request: Request, session: AsyncSession = Depends(get_session)
) -> AuthContext:
    """Authenticate an API key from ``Authorization: Bearer bv_...``."""
    header = request.headers.get("authorization")
    if header is None:
        raise _unauthorized("Missing Authorization header. Use: Authorization: Bearer <api key>.")
    scheme, _, token = header.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token.startswith(API_KEY_PREFIX):
        raise _unauthorized("Invalid Authorization header. Use: Authorization: Bearer <api key>.")
    key = await repositories.authenticate_api_key(session, token)
    if key is None:
        raise _unauthorized("Invalid or revoked API key.")
    return AuthContext(project_id=key.project_id, api_key_id=key.id)
