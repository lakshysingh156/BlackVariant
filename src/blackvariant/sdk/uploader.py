"""Upload a recorded trace to the Blackvariant API."""

from collections.abc import Mapping
from typing import Any, Protocol

import httpx

from blackvariant.ids import uuid7
from blackvariant.sdk.recorder import TraceResult


class _HttpPoster(Protocol):
    def post(
        self, url: str, *, json: Mapping[str, Any], headers: Mapping[str, str]
    ) -> httpx.Response: ...


class UploadError(Exception):
    def __init__(self, status_code: int, message: str, problem: dict[str, Any] | None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.problem = problem


def _new_client(timeout: float) -> httpx.Client:
    try:
        return httpx.Client(timeout=timeout)
    except httpx.InvalidURL:
        # httpx 0.29 crashes parsing NO_PROXY entries like "[::1]"; upload
        # directly rather than fail because of an unrelated environment value.
        return httpx.Client(timeout=timeout, trust_env=False)


def _post_json(
    url: str,
    api_key: str,
    idempotency_key: str,
    payload: Mapping[str, Any],
    *,
    timeout: float,
    client: _HttpPoster | None,
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Idempotency-Key": idempotency_key,
    }

    def _send(http: _HttpPoster) -> httpx.Response:
        return http.post(url, json=payload, headers=headers)

    if client is not None:
        response = _send(client)
    else:
        with _new_client(timeout) as owned:
            response = _send(owned)

    if response.status_code >= 400:
        problem: dict[str, Any] | None = None
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                problem = parsed
        except ValueError:
            pass
        detail = problem.get("detail") if problem else None
        fallback = f"Upload failed with HTTP {response.status_code}."
        raise UploadError(
            response.status_code,
            detail if isinstance(detail, str) else fallback,
            problem,
        )
    body = response.json()
    if not isinstance(body, dict):
        raise UploadError(response.status_code, "Unexpected response body.", None)
    return body


def upload_trace(
    base_url: str,
    api_key: str,
    result: TraceResult | Mapping[str, Any],
    *,
    idempotency_key: str | None = None,
    timeout: float = 10.0,
    client: _HttpPoster | None = None,
) -> dict[str, Any]:
    """POST a trace to ``/v1/traces`` and return the stored trace. Retries reuse the key."""
    if isinstance(result, TraceResult):
        if result.trace is None:
            raise ValueError(f"Nothing to upload: trace was skipped ({result.skipped_reason}).")
        payload: Mapping[str, Any] = result.trace
        key = idempotency_key or result.idempotency_key
    else:
        payload = result
        key = idempotency_key or str(uuid7())

    url = base_url.rstrip("/") + "/v1/traces"
    return _post_json(url, api_key, key, payload, timeout=timeout, client=client)


def upload_run(
    base_url: str,
    api_key: str,
    run: Mapping[str, Any],
    *,
    idempotency_key: str | None = None,
    timeout: float = 10.0,
    client: _HttpPoster | None = None,
) -> dict[str, Any]:
    """POST a run result to ``/v1/runs`` and return the stored run. Retries reuse the key."""
    key = idempotency_key or str(uuid7())
    url = base_url.rstrip("/") + "/v1/runs"
    return _post_json(url, api_key, key, run, timeout=timeout, client=client)
