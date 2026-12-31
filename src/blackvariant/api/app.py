"""FastAPI application factory.

The server never executes user agent code. Agent code runs only in the user's own
process (laptop or CI), which uploads traces and results here. See ADR 0002.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from redis.asyncio import Redis

from blackvariant import __version__
from blackvariant.api.errors import register_error_handlers
from blackvariant.api.health import router as health_router
from blackvariant.api.middleware import RequestBodyLimitMiddleware, RequestContextMiddleware
from blackvariant.api.v1 import v1_router
from blackvariant.api.web import register_web_console
from blackvariant.config import Settings, get_settings
from blackvariant.db import security_repositories
from blackvariant.db.session import create_engine, create_session_factory
from blackvariant.logging import configure_logging, get_logger
from blackvariant.security.rate_limit import RedisConcurrencyLimiter, RedisRateLimiter

logger = get_logger(__name__)

_STARTUP_MIGRATION_ATTEMPTS = 12
_STARTUP_MIGRATION_RETRY_SECONDS = 5
_STARTUP_COMMAND_TIMEOUT_SECONDS = 60


async def _run_retention_purge(app: FastAPI, settings: Settings) -> None:
    try:
        async with app.state.session_factory() as session:
            report = await security_repositories.purge_expired_data(
                session,
                default_retention_days=settings.default_retention_days,
                audit_retention_days=settings.audit_retention_days,
            )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.error("retention.purge_failed", error_type=type(exc).__name__)
        return
    logger.info(
        "retention.purge_completed",
        projects_scanned=report.projects_scanned,
        traces_deleted=report.traces_deleted,
        runs_deleted=report.runs_deleted,
        idempotency_keys_deleted=report.idempotency_keys_deleted,
        audit_events_deleted=report.audit_events_deleted,
        sessions_deleted=report.sessions_deleted,
    )


async def _retention_loop(app: FastAPI, settings: Settings, interval_seconds: int) -> None:
    while True:
        await _run_retention_purge(app, settings)
        await asyncio.sleep(interval_seconds)


async def _run_startup_command(
    command: list[str],
    *,
    stdin: bytes | None = None,
) -> bool:
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
    except OSError as exc:
        logger.error(
            "app.startup_command_unavailable",
            command=command[0],
            error_type=type(exc).__name__,
        )
        return False
    try:
        output, _ = await asyncio.wait_for(
            process.communicate(stdin), timeout=_STARTUP_COMMAND_TIMEOUT_SECONDS
        )
    except TimeoutError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.communicate()
        logger.error(
            "app.startup_command_timed_out",
            command=command[0],
            timeout_seconds=_STARTUP_COMMAND_TIMEOUT_SECONDS,
        )
        return False
    except asyncio.CancelledError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.communicate()
        raise
    if process.returncode != 0:
        logger.error(
            "app.startup_command_failed",
            command=command[0],
            returncode=process.returncode,
            output=output.decode("utf-8", errors="replace")[-4000:],
        )
        return False
    if output:
        logger.info(
            "app.startup_command_completed",
            command=command[0],
            output=output.decode("utf-8", errors="replace")[-4000:],
        )
    return True


async def _run_startup_migrations(app: FastAPI) -> None:
    commands: list[tuple[list[str], bytes | None]] = [(["alembic", "upgrade", "head"], None)]
    demo_password = os.environ.get("BV_DEMO_PASSWORD", "")
    if demo_password:
        commands.append(
            (
                [
                    "bv",
                    "demo",
                    "seed",
                    "--email",
                    os.environ.get("BV_DEMO_EMAIL", "viewer@blackvariant.dev"),
                    "--slug",
                    "blackvariant",
                    "--role",
                    os.environ.get("BV_DEMO_ROLE", "viewer"),
                    "--password-stdin",
                ],
                demo_password.encode(),
            )
        )

    for attempt in range(1, _STARTUP_MIGRATION_ATTEMPTS + 1):
        complete = True
        for command, stdin in commands:
            if not await _run_startup_command(command, stdin=stdin):
                complete = False
                break
        if complete:
            app.state.startup_ready = True
            logger.info("app.startup_tasks_completed")
            return
        if attempt < _STARTUP_MIGRATION_ATTEMPTS:
            logger.warning(
                "app.startup_tasks_retrying",
                attempt=attempt,
                attempts=_STARTUP_MIGRATION_ATTEMPTS,
                delay_seconds=_STARTUP_MIGRATION_RETRY_SECONDS,
            )
            await asyncio.sleep(_STARTUP_MIGRATION_RETRY_SECONDS)
    logger.error("app.startup_tasks_exhausted", attempts=_STARTUP_MIGRATION_ATTEMPTS)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    configure_logging(level=resolved.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(resolved.database_url)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        redis_client = Redis.from_url(resolved.redis_url, decode_responses=False)
        app.state.redis = redis_client
        app.state.rate_limiter = RedisRateLimiter(redis_client)
        app.state.concurrency_limiter = RedisConcurrencyLimiter(redis_client)
        app.state.startup_ready = not resolved.run_migrations_on_startup
        logger.info("app.started", environment=resolved.environment, version=__version__)
        retention_task: asyncio.Task[None] | None = None
        startup_task: asyncio.Task[None] | None = None
        if resolved.run_migrations_on_startup:
            startup_task = asyncio.create_task(
                _run_startup_migrations(app),
                name="startup-migrations",
            )
        if resolved.retention_interval_seconds > 0:
            retention_task = asyncio.create_task(
                _retention_loop(app, resolved, resolved.retention_interval_seconds),
                name="retention-scheduler",
            )
            logger.info(
                "retention.scheduler_started",
                interval_seconds=resolved.retention_interval_seconds,
            )
        try:
            yield
        finally:
            if startup_task is not None:
                startup_task.cancel()
                with suppress(asyncio.CancelledError):
                    await startup_task
            if retention_task is not None:
                retention_task.cancel()
                with suppress(asyncio.CancelledError):
                    await retention_task
            await redis_client.aclose()
            await engine.dispose()
            logger.info("app.stopped")

    app = FastAPI(
        title="Blackvariant API",
        version=__version__,
        docs_url="/v1/docs",
        openapi_url="/v1/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.add_middleware(RequestBodyLimitMiddleware)
    # Compression runs inside the request-context middleware so security
    # headers, CSP and RFC 7807 problem documents are attached after it.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
    if resolved.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(resolved.cors_origins),
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "X-BV-Project-ID",
                "X-CSRF-Token",
                "X-Request-ID",
            ],
            expose_headers=[
                "X-Request-ID",
                "Retry-After",
                "Idempotent-Replayed",
                "Content-Disposition",
            ],
            max_age=600,
        )
    app.add_middleware(RequestContextMiddleware, serve_console=resolved.web_dir is not None)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(v1_router)
    if resolved.web_dir is not None:
        register_web_console(app, resolved.web_dir)
    return app
