from fastapi import APIRouter

from blackvariant.api.v1.auth import router as auth_router
from blackvariant.api.v1.keys import router as keys_router
from blackvariant.api.v1.project import router as project_router
from blackvariant.api.v1.runs import router as runs_router
from blackvariant.api.v1.scenarios import router as scenarios_router
from blackvariant.api.v1.traces import router as traces_router
from blackvariant.api.v1.trends import router as trends_router

v1_router = APIRouter()
v1_router.include_router(auth_router)
v1_router.include_router(project_router)
v1_router.include_router(traces_router)
v1_router.include_router(keys_router)
v1_router.include_router(scenarios_router)
v1_router.include_router(runs_router)
v1_router.include_router(trends_router)
