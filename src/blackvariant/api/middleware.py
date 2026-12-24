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

from blackvariant.api.errors import PROBLEM_TYPE_PREFIX, problem_response
from blackvariant.logging import get_logger

logger = get_logger(__name__)

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
MAX_REQUEST_BODY_BYTES = 4 * 1024 * 1024

_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
)

_API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
_CONSOLE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
_DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
    "style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
)


class BodyTooLargeError(Exception):
    """Raised by ``read_body_limited`` when a streamed body crosses its cap."""


async def read_body_limited(request: Request, limit: int) -> bytes:
    """Read a request body chunk by chunk, stopping as soon as it exceeds ``limit``."""
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise BodyTooLargeError
        body.extend(chunk)
    return bytes(body)


class _GlobalBodyLimitExceeded(Exception):
    pass


class RequestBodyLimitMiddleware:
    """Reject oversized request bodies even when Content-Length is absent or wrong."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.max_bytes:
            await self._reject(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _GlobalBodyLimitExceeded
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _GlobalBodyLimitExceeded:
            await self._reject(scope, receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = problem_response(
            Request(scope),
            status=413,
            title="Request Too Large",
            detail=(f"The request body exceeds the maximum size of {self.max_bytes} bytes."),
            type_uri=f"{PROBLEM_TYPE_PREFIX}request-too-large",
        )
        await response(scope, receive, send)


def _is_api_path(path: str) -> bool:
    return path == "/v1" or path.startswith("/v1/") or path in ("/healthz", "/readyz")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, serve_console: bool = False) -> None:
        self.app = app
        self.serve_console = serve_console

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
        path = scope.get("path", "")
        is_docs = path.startswith("/v1/docs")
        if is_docs:
            csp = _DOCS_CSP
        elif self.serve_console and not _is_api_path(path):
            csp = _CONSOLE_CSP
        else:
            csp = _API_CSP

        async def send_with_context(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_started = True
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id
                for name, value in _SECURITY_HEADERS:
                    response_headers.setdefault(name, value)
                content_type = response_headers.get("content-type", "")
                response_headers.setdefault(
                    "Content-Security-Policy",
                    _API_CSP if content_type.startswith("application/problem+json") else csp,
                )
                if path.startswith("/v1/") and not is_docs:
                    response_headers.setdefault("Cache-Control", "no-store")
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
