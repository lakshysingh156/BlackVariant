"""Run upload and retrieval under /v1/runs."""

import re
import uuid
from datetime import datetime
from typing import Any, Literal, cast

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
from blackvariant.api.deps import AuthContext, get_session, require_member, require_reader
from blackvariant.api.errors import PROBLEM_TYPE_PREFIX, ApiProblem, problem_response
from blackvariant.api.middleware import BodyTooLargeError, read_body_limited
from blackvariant.api.v1.schemas import (
    CandidateOut,
    RunDetail,
    RunItemDetailOut,
    RunListResponse,
    RunScenarioComparison,
    RunSummary,
    VerdictOut,
)
from blackvariant.compare.verdict import Verdict as VerdictKind
from blackvariant.db import repositories
from blackvariant.db.models import Run, RunItem
from blackvariant.db.models import Verdict as VerdictRow
from blackvariant.db.repositories import (
    IdempotencyConflictError,
    RunPolicyError,
    RunScenarioEvidence,
    RunScenarioReferenceError,
)
from blackvariant.logging import get_logger
from blackvariant.reporting import ScenarioCsvRow, render_csv_rows
from blackvariant.schemas.run import MAX_RUN_BYTES, RunCreate, RunParseError, parse_run
from blackvariant.security.rate_limit import ConcurrencyLimiter, SecurityStoreUnavailable

logger = get_logger(__name__)
router = APIRouter(prefix="/v1/runs", tags=["runs"])

_IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _summary(row: Run) -> RunSummary:
    return RunSummary(
        id=row.id,
        project_id=row.project_id,
        name=row.name,
        verdict=cast("VerdictKind", row.verdict),
        blocks_release=row.verdict == "regression",
        scenario_count=row.scenario_count,
        repeats=row.repeats,
        pass_count=row.pass_count,
        regression_count=row.regression_count,
        flaky_count=row.flaky_count,
        improved_count=row.improved_count,
        candidate=CandidateOut(
            name=row.candidate.name,
            description=row.candidate.description,
            metadata=dict(row.candidate.meta),
        ),
        metadata=dict(row.meta),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _detail(row: Run, verdicts: list[VerdictRow]) -> RunDetail:
    return RunDetail(
        **_summary(row).model_dump(),
        verdicts=[VerdictOut.model_validate(verdict) for verdict in verdicts],
    )


def _item_detail(item: RunItem, steps: list[dict[str, Any]]) -> RunItemDetailOut:
    return RunItemDetailOut.model_validate(
        {
            "repeat_index": item.repeat_index,
            "status": item.status,
            "passed": item.passed,
            "error": item.error,
            "final_answer": item.final_answer,
            "step_count": item.step_count,
            "check_count": item.check_count,
            "cost_usd": float(item.cost_usd) if item.cost_usd is not None else None,
            "latency_ms": item.latency_ms,
            "checks": item.checks,
            "flags": item.flags,
            "steps": steps,
        }
    )


def _comparison(row: Run, evidence: RunScenarioEvidence) -> RunScenarioComparison:
    baseline: list[RunItemDetailOut] = []
    candidate: list[RunItemDetailOut] = []
    for item in evidence.items:
        detail = _item_detail(item, evidence.steps_by_item.get(item.id, []))
        if item.variant == "baseline":
            baseline.append(detail)
        elif item.variant == "candidate":
            candidate.append(detail)
    return RunScenarioComparison(
        run=_summary(row),
        verdict=VerdictOut.model_validate(evidence.verdict),
        baseline=baseline,
        candidate=candidate,
    )


@router.post(
    "",
    status_code=201,
    response_model=RunDetail,
    summary="Upload a run result",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": RunCreate.model_json_schema()}},
        }
    },
)
async def upload_run(
    request: Request,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    auth: AuthContext = Depends(require_member),
    session: AsyncSession = Depends(get_session),
) -> RunDetail | JSONResponse:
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
        and int(content_length) > MAX_RUN_BYTES
    ):
        return problem_response(
            request,
            status=413,
            title="Run Too Large",
            detail=f"The run exceeds the maximum size of {MAX_RUN_BYTES} bytes.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}run-too-large",
        )

    try:
        raw = await read_body_limited(request, MAX_RUN_BYTES)
    except BodyTooLargeError:
        return problem_response(
            request,
            status=413,
            title="Run Too Large",
            detail=f"The run exceeds the maximum size of {MAX_RUN_BYTES} bytes.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}run-too-large",
        )
    try:
        run = parse_run(raw)
    except RunParseError as exc:
        if exc.kind == "too_large":
            return problem_response(
                request,
                status=413,
                title="Run Too Large",
                detail=exc.message,
                type_uri=f"{PROBLEM_TYPE_PREFIX}run-too-large",
            )
        if exc.kind == "invalid_json":
            return problem_response(
                request,
                status=400,
                title="Invalid Run Payload",
                detail=exc.message,
                type_uri=f"{PROBLEM_TYPE_PREFIX}run-invalid-json",
            )
        if exc.kind == "too_deep":
            return problem_response(
                request,
                status=422,
                title="Run Validation Failed",
                detail=exc.message,
                type_uri=f"{PROBLEM_TYPE_PREFIX}run-too-deep",
            )
        return problem_response(
            request,
            status=422,
            title="Run Validation Failed",
            detail=exc.message,
            type_uri=f"{PROBLEM_TYPE_PREFIX}run-validation",
            errors=exc.errors,
        )

    settings = request.app.state.settings
    project = await repositories.get_project(session, auth.project_id)
    if project is None:
        raise ApiProblem(
            status=404,
            title="Project Not Found",
            detail="The authenticated project no longer exists.",
            type_slug="project-not-found",
        )
    limiter: ConcurrencyLimiter = request.app.state.concurrency_limiter
    concurrency_limit = project.max_concurrent_runs or settings.max_concurrent_runs
    lease_member = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    lease_key = f"runs:{auth.project_id}"
    try:
        acquired = await limiter.acquire(
            key=lease_key, limit=concurrency_limit, lease_seconds=60, member=lease_member
        )
    except SecurityStoreUnavailable as exc:
        raise ApiProblem(
            status=503,
            title="Run Gate Unavailable",
            detail="Run admission controls are temporarily unavailable. Try again shortly.",
            type_slug="security-store-unavailable",
        ) from exc
    if not acquired:
        raise ApiProblem(
            status=429,
            title="Too Many Concurrent Runs",
            detail=(
                f"This project already has {concurrency_limit} run upload(s) in progress. "
                "Retry shortly."
            ),
            type_slug="run-concurrency-limit",
            headers={"Retry-After": "1"},
        )

    try:
        try:
            stored = await repositories.store_run_idempotent(
                session,
                project_id=auth.project_id,
                idempotency_key=idempotency_key,
                raw_body=raw,
                run=run,
            )
        except IdempotencyConflictError:
            return problem_response(
                request,
                status=409,
                title="Idempotency Conflict",
                detail="This Idempotency-Key was already used with a different request.",
                type_uri=f"{PROBLEM_TYPE_PREFIX}idempotency-conflict",
            )
        except RunScenarioReferenceError:
            return problem_response(
                request,
                status=422,
                title="Run Scenario Not Found",
                detail=(
                    "The run references a scenario or version that is not "
                    "available in this project."
                ),
                type_uri=f"{PROBLEM_TYPE_PREFIX}run-scenario-not-found",
            )
        except RunPolicyError as exc:
            if exc.code == "kill_switch":
                raise ApiProblem(
                    status=403,
                    title="Run Uploads Disabled",
                    detail=exc.detail,
                    type_slug="kill-switch-enabled",
                ) from exc
            raise ApiProblem(
                status=402,
                title="Spend Limit Exceeded",
                detail=exc.detail,
                type_slug=exc.code,
            ) from exc
    finally:
        try:
            await limiter.release(key=lease_key, member=lease_member)
        except SecurityStoreUnavailable:
            logger.warning("runs.concurrency_release_failed", key=lease_key)

    row = await repositories.get_run(session, project_id=auth.project_id, run_id=stored.run.id)
    if row is None:
        raise RuntimeError("Stored run could not be reloaded.")
    verdicts = await repositories.list_run_verdicts(
        session, project_id=auth.project_id, run_id=row.id
    )

    if stored.created:
        response.status_code = 201
        await record_audit(
            session,
            request,
            auth,
            "run.uploaded",
            target_type="run",
            target_id=str(row.id),
            metadata={
                "verdict": row.verdict,
                "scenario_count": row.scenario_count,
                "regression_count": row.regression_count,
            },
        )
    else:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return _detail(row, verdicts)


@router.get("", response_model=RunListResponse, summary="List runs in the project")
async def list_runs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=512),
    verdict: Literal["pass", "regression", "flaky", "improved"] | None = Query(default=None),
    order: Literal["newest", "oldest"] = Query(default="newest"),
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> RunListResponse | JSONResponse:
    decoded: tuple[datetime, uuid.UUID] | None = None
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

    rows = await repositories.list_runs(
        session,
        project_id=auth.project_id,
        limit=limit,
        cursor=decoded,
        verdict=verdict,
        newest_first=order == "newest",
    )
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return RunListResponse(
        items=[_summary(row) for row in page],
        next_cursor=next_cursor,
    )


@router.get(
    "/{run_id}/scenarios/{scenario_id}",
    response_model=RunScenarioComparison,
    summary="Get baseline and candidate evidence for one scenario in a run",
)
async def get_run_scenario_comparison(
    request: Request,
    run_id: uuid.UUID,
    scenario_id: uuid.UUID,
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> RunScenarioComparison | JSONResponse:
    row = await repositories.get_run(session, project_id=auth.project_id, run_id=run_id)
    if row is None:
        return problem_response(
            request,
            status=404,
            title="Run Not Found",
            detail="No run with that id exists in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}run-not-found",
        )
    evidence = await repositories.get_run_scenario_evidence(
        session,
        project_id=auth.project_id,
        run_id=run_id,
        scenario_id=scenario_id,
    )
    if evidence is None:
        return problem_response(
            request,
            status=404,
            title="Scenario Comparison Not Found",
            detail="This scenario has no stored comparison in the run.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-comparison-not-found",
        )
    return _comparison(row, evidence)


@router.get(
    "/{run_id}/export.csv",
    response_model=None,
    summary="Export one run's verdicts as CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_run_csv(
    request: Request,
    run_id: uuid.UUID,
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> Response:
    row = await repositories.get_run(session, project_id=auth.project_id, run_id=run_id)
    if row is None:
        return problem_response(
            request,
            status=404,
            title="Run Not Found",
            detail="No run with that id exists in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}run-not-found",
        )
    verdicts = await repositories.list_run_verdicts(
        session, project_id=auth.project_id, run_id=row.id
    )
    rows = [
        ScenarioCsvRow(
            run_name=row.name,
            run_id=str(row.id),
            candidate_name=row.candidate.name,
            scenario_id=str(verdict.scenario_id),
            scenario_name=verdict.scenario_name,
            scenario_version=verdict.scenario_version,
            verdict=verdict.verdict,
            blocks_release=verdict.verdict == "regression",
            quarantined=verdict.verdict == "flaky",
            baseline_passed=verdict.baseline_passed,
            baseline_repeats=verdict.repeats,
            baseline_pass_rate=verdict.baseline_pass_rate,
            candidate_passed=verdict.candidate_passed,
            candidate_repeats=verdict.repeats,
            candidate_pass_rate=verdict.candidate_pass_rate,
            flakiness_score=verdict.flakiness_score,
            noise_margin=verdict.noise_margin,
            reason=verdict.reason,
        )
        for verdict in verdicts
    ]
    return Response(
        content=render_csv_rows(rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="blackvariant-run-{row.id}.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{run_id}", response_model=RunDetail, summary="Get one run with verdicts")
async def get_run(
    request: Request,
    run_id: uuid.UUID,
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> RunDetail | JSONResponse:
    row = await repositories.get_run(session, project_id=auth.project_id, run_id=run_id)
    if row is None:
        return problem_response(
            request,
            status=404,
            title="Run Not Found",
            detail="No run with that id exists in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}run-not-found",
        )
    verdicts = await repositories.list_run_verdicts(
        session, project_id=auth.project_id, run_id=row.id
    )
    return _detail(row, verdicts)
