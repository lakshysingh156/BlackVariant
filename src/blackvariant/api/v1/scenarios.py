"""Scenario storage under /v1/scenarios.

Scenarios and their versions are data only: the API validates YAML into the
scenario schema, stores immutable versions and never executes any part of a
scenario (Python predicate checks run only in the local replay runner).
"""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.audit import record_audit
from blackvariant.api.cursor import (
    INVALID_CURSOR_DETAIL,
    InvalidCursorError,
    decode_cursor,
    encode_cursor,
)
from blackvariant.api.deps import AuthContext, get_session, require_member, require_reader
from blackvariant.api.errors import PROBLEM_TYPE_PREFIX, problem_response
from blackvariant.api.v1.schemas import (
    ScenarioDetail,
    ScenarioFromTraceRequest,
    ScenarioListResponse,
    ScenarioSummary,
    ScenarioValidationIssue,
    ScenarioValidationResponse,
    ScenarioValidationSummary,
    ScenarioVersionDetail,
    ScenarioVersionListResponse,
    ScenarioVersionMeta,
    ScenarioYamlRequest,
)
from blackvariant.db import repositories
from blackvariant.db.models import Scenario, ScenarioVersion
from blackvariant.scenarios import (
    ScenarioBuildError,
    ScenarioParseError,
    dump_scenario_yaml,
    parse_scenario_yaml,
    scenario_from_trace,
)
from blackvariant.schemas.scenario import ScenarioDocument, validation_errors

router = APIRouter(prefix="/v1/scenarios", tags=["scenarios"])

_SCENARIO_BUILD_DETAILS = {
    "invalid_trace": "Trace is not a valid trace document.",
    "no_user_turns": (
        "Trace has no user messages; a scenario needs at least one scripted user turn."
    ),
    "too_many_turns": "Trace has too many user turns; a scenario allows at most 20.",
    "turn_too_long": "A trace user turn exceeds the maximum length of 8000 characters.",
}
_SCENARIO_BUILD_DEFAULT_DETAIL = "The trace could not be turned into a scenario draft."


def _parse_error(request: Request, exc: ScenarioParseError) -> JSONResponse:
    if exc.kind == "too_large":
        return problem_response(
            request,
            status=413,
            title="Scenario Too Large",
            detail=exc.message,
            type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-too-large",
        )
    if exc.kind == "invalid_yaml":
        return problem_response(
            request,
            status=400,
            title="Invalid Scenario YAML",
            detail=exc.message,
            type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-invalid-yaml",
        )
    if exc.kind == "too_deep":
        return problem_response(
            request,
            status=422,
            title="Scenario Validation Failed",
            detail=exc.message,
            type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-too-deep",
        )
    return problem_response(
        request,
        status=422,
        title="Scenario Validation Failed",
        detail=exc.message,
        type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-validation",
        errors=exc.errors,
    )


def _validation_error(request: Request, exc: ValidationError) -> JSONResponse:
    return problem_response(
        request,
        status=422,
        title="Scenario Validation Failed",
        detail="The scenario failed schema validation. See errors for details.",
        type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-validation",
        errors=validation_errors(exc),
    )


def _not_found(request: Request) -> JSONResponse:
    return problem_response(
        request,
        status=404,
        title="Scenario Not Found",
        detail="No scenario with that id exists in this project.",
        type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-not-found",
    )


def _version_not_found(request: Request) -> JSONResponse:
    return problem_response(
        request,
        status=404,
        title="Scenario Version Not Found",
        detail="No version with that number exists for this scenario.",
        type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-version-not-found",
    )


def _version_detail(row: ScenarioVersion) -> ScenarioVersionDetail:
    meta = ScenarioVersionMeta.model_validate(row)
    return ScenarioVersionDetail(
        **meta.model_dump(),
        scenario_id=row.scenario_id,
        yaml=row.yaml,
        scenario=row.payload,
    )


def _detail(row: Scenario, version: ScenarioVersion) -> ScenarioDetail:
    summary = ScenarioSummary.model_validate(row)
    return ScenarioDetail(**summary.model_dump(), version=_version_detail(version))


def _validation_summary(scenario: ScenarioDocument) -> ScenarioValidationSummary:
    read_tools = sorted(name for name, kind in scenario.tools.items() if kind == "read")
    write_tools = sorted(name for name, kind in scenario.tools.items() if kind == "write")
    return ScenarioValidationSummary(
        name=scenario.name,
        description=scenario.description,
        tags=list(scenario.tags),
        user_turns=len(scenario.user_turns),
        checks=len(scenario.checks),
        recorded_calls=len(scenario.recorded_calls),
        read_tools=read_tools,
        write_tools=write_tools,
    )


def _validation_response(exc: ScenarioParseError) -> ScenarioValidationResponse:
    errors = (
        [ScenarioValidationIssue(**error) for error in exc.errors]
        if exc.errors
        else [ScenarioValidationIssue(location="", message=exc.message, type=exc.kind)]
    )
    return ScenarioValidationResponse(
        valid=False, kind=exc.kind, message=exc.message, errors=errors
    )


async def _latest_version(session: AsyncSession, row: Scenario) -> ScenarioVersion | None:
    return await repositories.get_scenario_version(
        session,
        project_id=row.project_id,
        scenario_id=row.id,
        version=row.latest_version,
    )


@router.post("", status_code=201, response_model=ScenarioDetail, summary="Create a scenario")
async def create_scenario(
    request: Request,
    payload: ScenarioYamlRequest,
    auth: AuthContext = Depends(require_member),
    session: AsyncSession = Depends(get_session),
) -> ScenarioDetail | JSONResponse:
    try:
        scenario = parse_scenario_yaml(payload.yaml.encode("utf-8"))
    except ScenarioParseError as exc:
        return _parse_error(request, exc)
    stored = await repositories.create_scenario(
        session,
        project_id=auth.project_id,
        scenario=scenario,
        yaml_text=dump_scenario_yaml(scenario),
    )
    await record_audit(
        session,
        request,
        auth,
        "scenario.created",
        target_type="scenario",
        target_id=str(stored.scenario.id),
        metadata={"version": stored.version.version},
    )
    return _detail(stored.scenario, stored.version)


@router.post(
    "/from-trace",
    status_code=201,
    response_model=ScenarioDetail,
    summary="Create a scenario draft from a recorded trace",
)
async def create_scenario_from_trace(
    request: Request,
    payload: ScenarioFromTraceRequest,
    auth: AuthContext = Depends(require_member),
    session: AsyncSession = Depends(get_session),
) -> ScenarioDetail | JSONResponse:
    trace = await repositories.get_trace(
        session, project_id=auth.project_id, trace_id=payload.trace_id
    )
    if trace is None:
        return problem_response(
            request,
            status=404,
            title="Trace Not Found",
            detail="No trace with that id exists in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}trace-not-found",
        )
    try:
        scenario = scenario_from_trace(
            trace.payload,
            name=payload.name,
            description=payload.description,
            tags=payload.tags,
            initial_state=payload.initial_state,
            tools=payload.tools,
            checks=payload.checks,
        )
    except ScenarioBuildError as exc:
        return problem_response(
            request,
            status=422,
            title="Scenario Build Failed",
            detail=_SCENARIO_BUILD_DETAILS.get(exc.code, _SCENARIO_BUILD_DEFAULT_DETAIL),
            type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-build-failed",
        )
    except ValidationError as exc:
        return _validation_error(request, exc)
    stored = await repositories.create_scenario(
        session,
        project_id=auth.project_id,
        scenario=scenario,
        yaml_text=dump_scenario_yaml(scenario),
        source_trace_id=trace.id,
    )
    await record_audit(
        session,
        request,
        auth,
        "scenario.created",
        target_type="scenario",
        target_id=str(stored.scenario.id),
        metadata={"version": stored.version.version, "source_trace_id": str(trace.id)},
    )
    return _detail(stored.scenario, stored.version)


@router.post(
    "/validate",
    response_model=ScenarioValidationResponse,
    summary="Validate scenario YAML without saving it",
)
async def validate_scenario(
    payload: ScenarioYamlRequest,
    _auth: AuthContext = Depends(require_member),
) -> ScenarioValidationResponse:
    """Report schema validity and a compact summary; nothing is stored or executed."""
    try:
        scenario = parse_scenario_yaml(payload.yaml.encode("utf-8"))
    except ScenarioParseError as exc:
        return _validation_response(exc)
    return ScenarioValidationResponse(
        valid=True,
        kind="ok",
        summary=_validation_summary(scenario),
    )


@router.get("", response_model=ScenarioListResponse, summary="List scenarios in the project")
async def list_scenarios(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=512),
    tag: str | None = Query(default=None, min_length=1, max_length=40),
    order: Literal["newest", "oldest"] = Query(default="newest"),
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> ScenarioListResponse | JSONResponse:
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
    rows = await repositories.list_scenarios(
        session,
        project_id=auth.project_id,
        limit=limit,
        cursor=decoded,
        tag=tag,
        newest_first=order == "newest",
    )
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return ScenarioListResponse(
        items=[ScenarioSummary.model_validate(row) for row in page],
        next_cursor=next_cursor,
    )


@router.get("/{scenario_id}", response_model=ScenarioDetail, summary="Get a scenario")
async def get_scenario(
    request: Request,
    scenario_id: uuid.UUID,
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> ScenarioDetail | JSONResponse:
    row = await repositories.get_scenario(
        session, project_id=auth.project_id, scenario_id=scenario_id
    )
    if row is None:
        return _not_found(request)
    version = await _latest_version(session, row)
    if version is None:
        return _not_found(request)
    return _detail(row, version)


@router.post(
    "/{scenario_id}/versions",
    status_code=201,
    response_model=ScenarioVersionDetail,
    summary="Add an immutable scenario version",
)
async def add_scenario_version(
    request: Request,
    payload: ScenarioYamlRequest,
    scenario_id: uuid.UUID,
    auth: AuthContext = Depends(require_member),
    session: AsyncSession = Depends(get_session),
) -> ScenarioVersionDetail | JSONResponse:
    existing = await repositories.get_scenario(
        session, project_id=auth.project_id, scenario_id=scenario_id
    )
    if existing is None:
        return _not_found(request)
    try:
        scenario = parse_scenario_yaml(payload.yaml.encode("utf-8"))
    except ScenarioParseError as exc:
        return _parse_error(request, exc)
    stored = await repositories.add_scenario_version(
        session,
        project_id=auth.project_id,
        scenario_id=scenario_id,
        scenario=scenario,
        yaml_text=dump_scenario_yaml(scenario),
    )
    if stored is None:
        return _not_found(request)
    await record_audit(
        session,
        request,
        auth,
        "scenario.version_added",
        target_type="scenario",
        target_id=str(scenario_id),
        metadata={"version": stored.version.version},
    )
    return _version_detail(stored.version)


@router.get(
    "/{scenario_id}/versions",
    response_model=ScenarioVersionListResponse,
    summary="List scenario versions",
)
async def list_scenario_versions(
    request: Request,
    scenario_id: uuid.UUID,
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> ScenarioVersionListResponse | JSONResponse:
    existing = await repositories.get_scenario(
        session, project_id=auth.project_id, scenario_id=scenario_id
    )
    if existing is None:
        return _not_found(request)
    rows = await repositories.list_scenario_versions(
        session, project_id=auth.project_id, scenario_id=scenario_id
    )
    return ScenarioVersionListResponse(
        items=[ScenarioVersionMeta.model_validate(row) for row in rows]
    )


@router.get(
    "/{scenario_id}/versions/{version}",
    response_model=ScenarioVersionDetail,
    summary="Get one immutable scenario version",
)
async def get_scenario_version(
    request: Request,
    scenario_id: uuid.UUID,
    version: int = Path(ge=1),
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> ScenarioVersionDetail | JSONResponse:
    existing = await repositories.get_scenario(
        session, project_id=auth.project_id, scenario_id=scenario_id
    )
    if existing is None:
        return _not_found(request)
    row = await repositories.get_scenario_version(
        session, project_id=auth.project_id, scenario_id=scenario_id, version=version
    )
    if row is None:
        return _version_not_found(request)
    return _version_detail(row)
