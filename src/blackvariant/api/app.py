"""FastAPI application factory.

The server never executes user agent code. Agent code runs only in the user's own
process (laptop or CI), which uploads traces and results here. See ADR 0002.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from blackvariant import __version__
from blackvariant.api.errors import register_error_handlers
from blackvariant.api.health import router as health_router
from blackvariant.api.middleware import RequestBodyLimitMiddleware, RequestContextMiddleware
from blackvariant.api.v1 import v1_router
from blackvariant.api.web import register_web_console
from blackvariant.config import Settings, get_settings
from blackvariant.db.session import create_engine, create_session_factory
from blackvariant.logging import configure_logging, get_logger
from blackvariant.security.rate_limit import RedisConcurrencyLimiter, RedisRateLimiter

logger = get_logger(__name__)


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
        logger.info("app.started", environment=resolved.environment, version=__version__)
        try:
            yield
        finally:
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
