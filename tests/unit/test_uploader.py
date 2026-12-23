import json
from collections.abc import Callable

import httpx
import pytest

import blackvariant.sdk as bv
from tests.factories import make_trace_payload


def _client(
    handler: Callable[[httpx.Request], httpx.Response],
    captured: list[httpx.Request] | None = None,
) -> httpx.Client:
    def wrapped(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return handler(request)

    return httpx.Client(transport=httpx.MockTransport(wrapped))


def test_upload_sends_auth_and_idempotency_key() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"id": "trace-1", "trace": {}})

    rec = bv.Recorder(agent_name="x")
    with rec.record(name="run") as run:
        pass
    result = rec.finish(run)
    with _client(handler, captured) as client:
        body = bv.upload_trace("http://api.test/", "bv_secret", result, client=client)
    assert body["id"] == "trace-1"
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == "http://api.test/v1/traces"
    assert request.headers["Authorization"] == "Bearer bv_secret"
    assert request.headers["Idempotency-Key"] == result.idempotency_key
    sent = json.loads(request.content)
    assert sent["schema_version"] == 1


def test_upload_accepts_plain_mapping_and_generates_key() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"id": "trace-2"})

    with _client(handler, captured) as client:
        bv.upload_trace("http://api.test", "bv_secret", make_trace_payload(), client=client)
    assert len(captured[0].headers["Idempotency-Key"]) > 10


def test_upload_error_carries_problem_body() -> None:
    problem = {
        "type": "urn:blackvariant:problem:trace-validation",
        "title": "Trace Validation Failed",
        "status": 422,
        "detail": "The trace failed schema validation.",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json=problem)

    with _client(handler) as client, pytest.raises(bv.UploadError) as excinfo:
        bv.upload_trace("http://api.test", "bv_secret", make_trace_payload(), client=client)
    error = excinfo.value
    assert error.status_code == 422
    assert error.problem == problem
    assert "validation" in str(error)


def test_upload_error_without_json_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="bad gateway")

    with _client(handler) as client, pytest.raises(bv.UploadError) as excinfo:
        bv.upload_trace("http://api.test", "bv_secret", make_trace_payload(), client=client)
    assert excinfo.value.status_code == 502
    assert excinfo.value.problem is None
    assert "HTTP 502" in str(excinfo.value)


def test_upload_refuses_skipped_result() -> None:
    skipped = bv.TraceResult(
        sampled=False, trace=None, skipped_reason="not_sampled", idempotency_key="k"
    )
    with pytest.raises(ValueError, match="not_sampled"):
        bv.upload_trace("http://api.test", "bv_secret", skipped)


def test_default_client_survives_bracketed_ipv6_no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    from blackvariant.sdk.uploader import _new_client

    monkeypatch.setenv("NO_PROXY", "[::1],localhost")
    with _new_client(1.0) as client:
        assert client.timeout.connect == 1.0


def test_upload_run_posts_payload_with_auth_and_idempotency_key() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"id": "run-1", "verdict": "pass"})

    payload = {"schema_version": 1, "name": "PR 42", "scenarios": []}
    with _client(handler, captured) as client:
        body = bv.upload_run(
            "http://api.test/",
            "bv_secret",
            payload,
            idempotency_key="run-key-1",
            client=client,
        )
    assert body == {"id": "run-1", "verdict": "pass"}
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == "http://api.test/v1/runs"
    assert request.headers["Authorization"] == "Bearer bv_secret"
    assert request.headers["Idempotency-Key"] == "run-key-1"
    assert json.loads(request.content) == payload


def test_upload_run_generates_key_and_surfaces_problem_errors() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if len(captured) == 1:
            return httpx.Response(201, json={"id": "run-2"})
        return httpx.Response(
            422,
            json={
                "type": "urn:blackvariant:problem:run-validation",
                "title": "Run Validation Failed",
                "status": 422,
                "detail": "The run failed schema validation.",
            },
        )

    with _client(handler) as client:
        bv.upload_run("http://api.test", "bv_secret", {"name": "x"}, client=client)
        assert len(captured[0].headers["Idempotency-Key"]) > 10
        with pytest.raises(bv.UploadError) as excinfo:
            bv.upload_run("http://api.test", "bv_secret", {"name": "x"}, client=client)
    assert excinfo.value.status_code == 422
    assert "validation" in str(excinfo.value)
