"""Pure ASGI middleware for request ids, access logs and baseline security headers.

Written as raw ASGI (not BaseHTTPMiddleware) so streamed responses such as
Server-Sent Events pass through without buffering. Unhandled exceptions are
turned into RFC 7807 responses here rather than in an app-level handler:
Starlette's outermost error middleware would otherwise answer the request
before our middleware could attach headers or log the outcome.
"""

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from blackvariant.api.errors import problem_response
from blackvariant.logging import get_logger

logger = get_logger(__name__)

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
)


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = Headers(scope=scope).get("x-request-id", "")
        request_id = supplied if _REQUEST_ID_PATTERN.fullmatch(supplied) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id

        status_code = 500
        response_started = False
        started = time.perf_counter()

        async def send_with_context(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_started = True
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id
                for name, value in _SECURITY_HEADERS:
                    response_headers.setdefault(name, value)
            await send(message)

        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            try:
                await self.app(scope, receive, send_with_context)
            except Exception as exc:
                logger.error(
                    "request.unhandled_exception",
                    method=scope["method"],
                    path=scope["path"],
                    exc_info=(type(exc), exc, exc.__traceback__),
                )
                if response_started:
                    raise
                failure = problem_response(
                    Request(scope),
                    status=500,
                    title="Internal Server Error",
                    detail=(
                        "An unexpected error occurred. "
                        "Reference the request id when reporting this."
                    ),
                )
                await failure(scope, receive, send_with_context)
        finally:
            logger.info(
                "request.completed",
                method=scope["method"],
                path=scope["path"],
                status=status_code,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            structlog.contextvars.unbind_contextvars("request_id")
