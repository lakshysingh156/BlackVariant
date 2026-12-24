"""Trace upload and retrieval under /v1/traces."""

import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.audit import record_audit
from blackvariant.api.cursor import (
    INVALID_CURSOR_DETAIL,
    InvalidCursorError,
    decode_cursor,
    encode_cursor,
)
from blackvariant.api.deps import AuthContext, get_session, require_member, require_viewer
from blackvariant.api.errors import PROBLEM_TYPE_PREFIX, problem_response
from blackvariant.api.middleware import BodyTooLargeError, read_body_limited
from blackvariant.api.v1.schemas import TraceDetail, TraceListResponse, TraceSummary
from blackvariant.db import repositories
from blackvariant.db.models import Trace
from blackvariant.db.repositories import IdempotencyConflictError
from blackvariant.schemas.trace import (
    MAX_TRACE_BYTES,
    TraceCreate,
    TraceParseError,
    parse_trace,
)

router = APIRouter(prefix="/v1/traces", tags=["traces"])

_IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _detail(row: Trace) -> TraceDetail:
    summary = TraceSummary.model_validate(row)
    return TraceDetail(**summary.model_dump(), trace=row.payload)


@router.post(
    "",
    status_code=201,
    response_model=TraceDetail,
    summary="Upload a recorded trace",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": TraceCreate.model_json_schema()}},
        }
    },
)
async def upload_trace(
    request: Request,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    auth: AuthContext = Depends(require_member),
    session: AsyncSession = Depends(get_session),
) -> TraceDetail | JSONResponse:
    if not _IDEMPOTENCY_KEY_PATTERN.match(idempotency_key):
        return problem_response(
            request,
            status=400,
            title="Invalid Idempotency-Key",
            detail="Idempotency-Key must be 1-128 characters of [A-Za-z0-9._:-].",
            type_uri=f"{PROBLEM_TYPE_PREFIX}invalid-idempotency-key",
        )

    content_length = request.headers.get("content-length")
    if (
        content_length is not None
        and content_length.isdigit()
        and int(content_length) > MAX_TRACE_BYTES
    ):
        return problem_response(
            request,
            status=413,
            title="Trace Too Large",
            detail=f"The trace exceeds the maximum size of {MAX_TRACE_BYTES} bytes.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}trace-too-large",
        )

    try:
        raw = await read_body_limited(request, MAX_TRACE_BYTES)
    except BodyTooLargeError:
        return problem_response(
            request,
            status=413,
            title="Trace Too Large",
            detail=f"The trace exceeds the maximum size of {MAX_TRACE_BYTES} bytes.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}trace-too-large",
        )
    try:
        trace = parse_trace(raw)
    except TraceParseError as exc:
        if exc.kind == "too_large":
            return problem_response(
                request,
                status=413,
                title="Trace Too Large",
                detail=exc.message,
                type_uri=f"{PROBLEM_TYPE_PREFIX}trace-too-large",
            )
        if exc.kind == "invalid_json":
            return problem_response(
                request,
                status=400,
                title="Invalid Trace Payload",
                detail=exc.message,
                type_uri=f"{PROBLEM_TYPE_PREFIX}trace-invalid-json",
            )
        if exc.kind == "too_deep":
            return problem_response(
                request,
                status=422,
                title="Trace Validation Failed",
                detail=exc.message,
                type_uri=f"{PROBLEM_TYPE_PREFIX}trace-too-deep",
            )
        return problem_response(
            request,
            status=422,
            title="Trace Validation Failed",
            detail=exc.message,
            type_uri=f"{PROBLEM_TYPE_PREFIX}trace-validation",
            errors=exc.errors,
        )

    try:
        stored = await repositories.store_trace_idempotent(
            session,
            project_id=auth.project_id,
            idempotency_key=idempotency_key,
            raw_body=raw,
            trace=trace,
        )
    except IdempotencyConflictError:
        return problem_response(
            request,
            status=409,
            title="Idempotency Conflict",
            detail="This Idempotency-Key was already used with a different request body.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}idempotency-conflict",
        )

    if stored.created:
        response.status_code = 201
        await record_audit(
            session,
            request,
            auth,
            "trace.uploaded",
            target_type="trace",
            target_id=str(stored.trace.id),
            metadata={"step_count": stored.trace.step_count},
        )
    else:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return _detail(stored.trace)


@router.get("", response_model=TraceListResponse, summary="List traces in the project")
async def list_traces(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=512),
    agent: str | None = Query(default=None, max_length=100),
    status: Literal["ok", "error"] | None = Query(default=None),
    order: Literal["newest", "oldest"] = Query(default="newest"),
    auth: AuthContext = Depends(require_viewer),
    session: AsyncSession = Depends(get_session),
) -> TraceListResponse | JSONResponse:
    decoded: tuple[Any, uuid.UUID] | None = None
    if cursor is not None:
        try:
            decoded = decode_cursor(cursor)
        except InvalidCursorError:
            return problem_response(
                request,
                status=400,
                title="Invalid Cursor",
                detail=INVALID_CURSOR_DETAIL,
                type_uri=f"{PROBLEM_TYPE_PREFIX}invalid-cursor",
            )

    rows = await repositories.list_traces(
        session,
        project_id=auth.project_id,
        limit=limit,
        cursor=decoded,
        agent_name=agent,
        status=status,
        newest_first=order == "newest",
    )
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return TraceListResponse(
        items=[TraceSummary.model_validate(row) for row in page],
        next_cursor=next_cursor,
    )


@router.get("/{trace_id}", response_model=TraceDetail, summary="Get one trace")
async def get_trace(
    request: Request,
    trace_id: uuid.UUID,
    auth: AuthContext = Depends(require_viewer),
    session: AsyncSession = Depends(get_session),
) -> TraceDetail | JSONResponse:
    row = await repositories.get_trace(session, project_id=auth.project_id, trace_id=trace_id)
    if row is None:
        return problem_response(
            request,
            status=404,
            title="Trace Not Found",
            detail="No trace with that id exists in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}trace-not-found",
        )
    return _detail(row)
