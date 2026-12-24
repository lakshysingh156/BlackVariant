"""Helper to attach audit events to authenticated request outcomes."""

from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.deps import AuthContext
from blackvariant.db import security_repositories


async def record_audit(
    session: AsyncSession,
    request: Request,
    auth: AuthContext,
    action: str,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    request_id = getattr(request.state, "request_id", None)
    await security_repositories.record_audit_event(
        session,
        project_id=auth.project_id,
        actor_type=auth.actor_type,
        actor_user_id=auth.user_id,
        actor_api_key_id=auth.api_key_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata=metadata,
        request_id=request_id if isinstance(request_id, str) else None,
    )
