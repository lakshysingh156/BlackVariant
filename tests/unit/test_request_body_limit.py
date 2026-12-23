"""Request body caps: global ASGI guard plus the exact endpoint streaming helper."""

import json
from typing import Any

from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from blackvariant.api.middleware import (
    MAX_REQUEST_BODY_BYTES,
    BodyTooLargeError,
    RequestBodyLimitMiddleware,
    RequestContextMiddleware,
    read_body_limited,
)


async def _read_all(scope: Scope, receive: Receive, send: Send) -> None:
    raw = await Request(scope, receive).body()
    await JSONResponse({"size": len(raw)})(scope, receive, send)


async def _helper_app(scope: Scope, receive: Receive, send: Send) -> None:
    try:
        raw = await read_body_limited(Request(scope, receive), 5)
    except BodyTooLargeError:
        await JSONResponse({"error": "too-large"}, status_code=413)(scope, receive, send)
        return
    await JSONResponse({"size": len(raw)})(scope, receive, send)


async def _dispatch(
    app: ASGIApp,
    *,
    messages: list[Message],
    headers: list[tuple[bytes, bytes]] | None = None,
    path: str = "/v1/scenarios",
) -> tuple[int, dict[str, str], dict[str, Any]]:
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": headers or [],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
    }
    pending = list(messages)
    sent: list[Message] = []

    async def receive() -> Message:
        if pending:
            return pending.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(message)

    await app(scope, receive, send)

    start = next(message for message in sent if message["type"] == "http.response.start")
    response_headers = {
        key.decode("latin-1").lower(): value.decode("latin-1") for key, value in start["headers"]
    }
    body = b"".join(
        message.get("body", b"") for message in sent if message["type"] == "http.response.body"
    )
    return int(start["status"]), response_headers, json.loads(body)


async def test_declared_content_length_over_limit_is_rejected_without_calling_app() -> None:
    called = False

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal called
        called = True
        await _read_all(scope, receive, send)

    app = RequestContextMiddleware(RequestBodyLimitMiddleware(inner, max_bytes=8))
    status, headers, body = await _dispatch(
        app,
        headers=[
            (b"content-length", b"9"),
            (b"x-request-id", b"req-limit-fast"),
        ],
        messages=[{"type": "http.request", "body": b"123456789", "more_body": False}],
    )

    assert called is False
    assert status == 413
    assert headers["content-type"] == "application/problem+json"
    assert headers["x-request-id"] == "req-limit-fast"
    assert headers["x-content-type-options"] == "nosniff"
    assert body == {
        "type": "urn:blackvariant:problem:request-too-large",
        "title": "Request Too Large",
        "status": 413,
        "detail": "The request body exceeds the maximum size of 8 bytes.",
        "instance": "/v1/scenarios",
        "request_id": "req-limit-fast",
    }


async def test_streamed_body_without_content_length_is_capped_across_chunks() -> None:
    app = RequestBodyLimitMiddleware(_read_all, max_bytes=8)
    status, _, body = await _dispatch(
        app,
        messages=[
            {"type": "http.request", "body": b"1234", "more_body": True},
            {"type": "http.request", "body": b"5678", "more_body": True},
            {"type": "http.request", "body": b"9", "more_body": False},
        ],
    )

    assert status == 413
    assert body["type"] == "urn:blackvariant:problem:request-too-large"
    assert body["detail"] == "The request body exceeds the maximum size of 8 bytes."


async def test_understated_content_length_still_enforces_streamed_total() -> None:
    app = RequestBodyLimitMiddleware(_read_all, max_bytes=8)
    status, _, body = await _dispatch(
        app,
        headers=[(b"content-length", b"4")],
        messages=[
            {"type": "http.request", "body": b"12345", "more_body": True},
            {"type": "http.request", "body": b"6789", "more_body": False},
        ],
    )

    assert status == 413
    assert body["type"] == "urn:blackvariant:problem:request-too-large"


async def test_body_at_or_below_limit_passes_through_untouched() -> None:
    app = RequestBodyLimitMiddleware(_read_all, max_bytes=8)
    status, _, body = await _dispatch(
        app,
        messages=[{"type": "http.request", "body": b"12345678", "more_body": False}],
    )

    assert status == 200
    assert body == {"size": 8}


async def test_read_body_limited_streams_within_limit_and_stops_at_overflow() -> None:
    status, _, body = await _dispatch(
        _helper_app,
        messages=[
            {"type": "http.request", "body": b"abc", "more_body": True},
            {"type": "http.request", "body": b"de", "more_body": False},
        ],
    )
    assert status == 200
    assert body == {"size": 5}

    status, _, body = await _dispatch(
        _helper_app,
        messages=[
            {"type": "http.request", "body": b"abc", "more_body": True},
            {"type": "http.request", "body": b"def", "more_body": False},
        ],
    )
    assert status == 413
    assert body == {"error": "too-large"}


def test_create_app_enforces_global_body_limit_before_routing(client: TestClient) -> None:
    response = client.post(
        "/healthz",
        content=b"x" * (MAX_REQUEST_BODY_BYTES + 1),
        headers={"X-Request-ID": "req-global-limit"},
    )

    assert response.status_code == 413
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["x-request-id"] == "req-global-limit"
    assert response.headers["x-content-type-options"] == "nosniff"
    body = response.json()
    assert body["type"] == "urn:blackvariant:problem:request-too-large"
    assert body["title"] == "Request Too Large"
    assert body["instance"] == "/healthz"
    assert body["request_id"] == "req-global-limit"
