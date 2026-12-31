"""Liveness and readiness endpoints.

/healthz answers as long as the process can serve HTTP. /readyz probes Postgres and
Redis on every call and reports which dependency is not answering. Probe errors are
reported by exception class name only, so connection strings never appear in bodies.
"""

import asyncio
import time
from dataclasses import dataclass

import asyncpg
import redis.asyncio as aioredis
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from redis import exceptions as redis_exceptions

from blackvariant.config import Settings

router = APIRouter(tags=["ops"])

PROBE_TIMEOUT_SECONDS = 2.0


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    latency_ms: float
    error: str | None = None


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


async def check_postgres(
    dsn: str, *, timeout_seconds: float = PROBE_TIMEOUT_SECONDS
) -> CheckResult:
    started = time.perf_counter()
    try:
        connection = await asyncpg.connect(
            dsn=dsn, timeout=timeout_seconds, command_timeout=timeout_seconds
        )
        try:
            await connection.fetchval("SELECT 1")
        finally:
            await connection.close()
    # Any failure means "not ready"; only the exception class name is reported.
    except Exception as exc:
        return CheckResult("postgres", False, _elapsed_ms(started), type(exc).__name__)
    return CheckResult("postgres", True, _elapsed_ms(started))


async def check_redis(url: str, *, timeout_seconds: float = PROBE_TIMEOUT_SECONDS) -> CheckResult:
    started = time.perf_counter()
    client = aioredis.from_url(
        url, socket_connect_timeout=timeout_seconds, socket_timeout=timeout_seconds
    )
    try:
        await client.ping()
    except (OSError, TimeoutError, redis_exceptions.RedisError) as exc:
        return CheckResult("redis", False, _elapsed_ms(started), type(exc).__name__)
    finally:
        await client.aclose()
    return CheckResult("redis", True, _elapsed_ms(started))


@router.get("/healthz", summary="Liveness probe")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", summary="Readiness probe")
async def readyz(request: Request) -> JSONResponse:
    settings: Settings = request.app.state.settings
    startup_ready = getattr(request.app.state, "startup_ready", True)
    postgres, redis = await asyncio.gather(
        check_postgres(settings.database_url),
        check_redis(settings.redis_url),
    )
    checks = {
        check.name: {"ok": check.ok, "latency_ms": check.latency_ms, "error": check.error}
        for check in (postgres, redis)
    }
    if settings.run_migrations_on_startup:
        checks["startup_migrations"] = {
            "ok": startup_ready,
            "latency_ms": 0.0,
            "error": None if startup_ready else "in_progress",
        }
    ready = startup_ready and all(check.ok for check in (postgres, redis))
    payload = {
        "status": "ready" if ready else "not_ready",
        "checks": checks,
    }
    return JSONResponse(payload, status_code=200 if ready else 503)
