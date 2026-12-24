"""Scenario verdict trends under /v1/trends and /v1/scenarios/{id}/trends.

Trends are read-only projections over stored verdicts, runs and candidates.
Every query is project-scoped through the owning run.
"""

import uuid
from datetime import datetime
from typing import cast

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.api.cursor import (
    INVALID_CURSOR_DETAIL,
    InvalidCursorError,
    decode_cursor,
    encode_cursor,
)
from blackvariant.api.deps import AuthContext, get_session, require_reader
from blackvariant.api.errors import PROBLEM_TYPE_PREFIX, problem_response
from blackvariant.api.v1.schemas import (
    ScenarioSummary,
    ScenarioTrendsResponse,
    ScenarioTrendSummary,
    TrendListResponse,
    TrendPointOut,
    VerdictTotals,
)
from blackvariant.compare.verdict import Verdict as VerdictKind
from blackvariant.db import repositories
from blackvariant.db.repositories import TrendPointRow, TrendScenarioBundle

router = APIRouter(prefix="/v1", tags=["trends"])


def _totals(counts: dict[str, int]) -> VerdictTotals:
    return VerdictTotals(
        pass_count=counts["pass"],
        regression_count=counts["regression"],
        flaky_count=counts["flaky"],
        improved_count=counts["improved"],
    )


def _point(point: TrendPointRow) -> TrendPointOut:
    return TrendPointOut(
        verdict_id=point.verdict_id,
        run_id=point.run_id,
        run_name=point.run_name,
        candidate_name=point.candidate_name,
        scenario_id=point.scenario_id,
        scenario_name=point.scenario_name,
        scenario_version=point.scenario_version,
        verdict=cast("VerdictKind", point.verdict),
        blocks_release=point.verdict == "regression",
        quarantined=point.verdict == "flaky",
        repeats=point.repeats,
        baseline_passed=point.baseline_passed,
        candidate_passed=point.candidate_passed,
        baseline_pass_rate=point.baseline_pass_rate,
        candidate_pass_rate=point.candidate_pass_rate,
        flakiness_score=point.flakiness_score,
        noise_margin=point.noise_margin,
        reason=point.reason,
        created_at=point.created_at,
    )


def _invalid_cursor(request: Request) -> JSONResponse:
    return problem_response(
        request,
        status=400,
        title="Invalid Cursor",
        detail=INVALID_CURSOR_DETAIL,
        type_uri=f"{PROBLEM_TYPE_PREFIX}invalid-cursor",
    )


def _decode(
    request: Request, cursor: str | None
) -> tuple[tuple[datetime, uuid.UUID] | None, JSONResponse | None]:
    if cursor is None:
        return None, None
    try:
        return decode_cursor(cursor), None
    except InvalidCursorError:
        return None, _invalid_cursor(request)


def _summary(bundle: TrendScenarioBundle) -> ScenarioTrendSummary:
    return ScenarioTrendSummary(
        scenario=ScenarioSummary.model_validate(bundle.scenario),
        latest_at=bundle.latest_at,
        total=bundle.total,
        totals=_totals(bundle.totals),
        latest=_point(bundle.recent[0]),
        recent=[_point(point) for point in bundle.recent],
    )


@router.get(
    "/trends",
    response_model=TrendListResponse,
    summary="List scenario verdict trends in the project",
)
async def list_trends(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=512),
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> TrendListResponse | JSONResponse:
    decoded, error = _decode(request, cursor)
    if error is not None:
        return error
    bundles = await repositories.list_trend_summaries(
        session,
        project_id=auth.project_id,
        limit=limit,
        cursor=decoded,
    )
    page = bundles[:limit]
    next_cursor = (
        encode_cursor(page[-1].latest_at, page[-1].scenario.id) if len(bundles) > limit else None
    )
    return TrendListResponse(items=[_summary(bundle) for bundle in page], next_cursor=next_cursor)


@router.get(
    "/scenarios/{scenario_id}/trends",
    response_model=ScenarioTrendsResponse,
    summary="Get verdict history and totals for one scenario",
)
async def get_scenario_trends(
    request: Request,
    scenario_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=512),
    auth: AuthContext = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> ScenarioTrendsResponse | JSONResponse:
    scenario = await repositories.get_scenario(
        session, project_id=auth.project_id, scenario_id=scenario_id
    )
    if scenario is None:
        return problem_response(
            request,
            status=404,
            title="Scenario Not Found",
            detail="No scenario with that id exists in this project.",
            type_uri=f"{PROBLEM_TYPE_PREFIX}scenario-not-found",
        )
    decoded, error = _decode(request, cursor)
    if error is not None:
        return error
    points = await repositories.list_scenario_trend_points(
        session,
        project_id=auth.project_id,
        scenario_id=scenario_id,
        limit=limit,
        cursor=decoded,
    )
    page = points[:limit]
    next_cursor = (
        encode_cursor(page[-1].created_at, page[-1].verdict_id) if len(points) > limit else None
    )
    counts = await repositories.count_scenario_verdicts(
        session, project_id=auth.project_id, scenario_id=scenario_id
    )
    return ScenarioTrendsResponse(
        scenario=ScenarioSummary.model_validate(scenario),
        totals=_totals(counts),
        total=sum(counts.values()),
        items=[_point(point) for point in page],
        next_cursor=next_cursor,
    )
