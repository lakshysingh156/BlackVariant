import asyncio
import re
from typing import Annotated

import pytest
from fastapi import FastAPI, Query
from fastapi.testclient import TestClient

HEX_REQUEST_ID = re.compile(r"^[0-9a-f]{32}$")


def test_healthz_answers_ok(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_request_id_is_generated_when_absent(client: TestClient) -> None:
    response = client.get("/healthz")

    request_id = response.headers["x-request-id"]
    assert HEX_REQUEST_ID.match(request_id)


def test_valid_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "ci-run.7f3a_01"})

    assert response.headers["x-request-id"] == "ci-run.7f3a_01"


@pytest.mark.parametrize("bad_id", ["has spaces", "x" * 65, "semi;colon", "slash/es"])
def test_invalid_request_id_is_replaced(client: TestClient, bad_id: str) -> None:
    response = client.get("/healthz", headers={"X-Request-ID": bad_id})

    returned = response.headers["x-request-id"]
    assert returned != bad_id
    assert HEX_REQUEST_ID.match(returned)


def test_baseline_security_headers_are_present(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_unknown_route_returns_problem_document(client: TestClient) -> None:
    response = client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"] == "Not Found"
    assert body["status"] == 404
    assert body["detail"] == "Not Found"
    assert body["instance"] == "/does-not-exist"
    assert body["request_id"] == response.headers["x-request-id"]


def test_wrong_method_returns_problem_document(client: TestClient) -> None:
    response = client.post("/healthz")

    assert response.status_code == 405
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["title"] == "Method Not Allowed"


def test_validation_failure_returns_problem_document_with_fields(app: FastAPI) -> None:
    def echo(count: Annotated[int, Query(ge=1)]) -> dict[str, int]:
        return {"count": count}

    app.get("/_test/echo")(echo)
    with TestClient(app) as client:
        response = client.get("/_test/echo", params={"count": "zero"})

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == "urn:blackvariant:problem:request-validation"
    assert body["title"] == "Request Validation Failed"
    assert body["instance"] == "/_test/echo"
    assert body["errors"] == [
        {"location": "query.count", "message": body["errors"][0]["message"], "type": "int_parsing"}
    ]
    assert body["request_id"] == response.headers["x-request-id"]


def test_unhandled_errors_return_a_generic_problem_document(app: FastAPI) -> None:
    def explode() -> dict[str, str]:
        raise RuntimeError("database password is hunter2")

    app.get("/_test/explode")(explode)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/_test/explode")

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["title"] == "Internal Server Error"
    assert "hunter2" not in response.text
    assert "RuntimeError" not in response.text
    assert body["request_id"] == response.headers["x-request-id"]


def test_readyz_reports_broken_dependencies_without_leaking_credentials(
    client: TestClient,
) -> None:
    response = client.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert set(body["checks"]) == {"postgres", "redis"}
    assert set(body["checks"]["postgres"]) == {"ok", "latency_ms", "error"}
    assert body["checks"]["postgres"]["ok"] is False
    assert body["checks"]["redis"]["ok"] is False
    assert isinstance(body["checks"]["postgres"]["error"], str)
    assert isinstance(body["checks"]["redis"]["error"], str)
    assert "blackvariant:blackvariant" not in response.text
    assert "postgresql://" not in response.text


def test_readyz_waits_for_render_startup_migrations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import blackvariant.api.app as app_module
    from blackvariant.config import Settings

    async def hold_migrations(app: FastAPI) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(app_module, "_run_startup_migrations", hold_migrations)
    settings = Settings(
        environment="test",
        log_level="warning",
        database_url="postgresql://blackvariant:blackvariant@127.0.0.1:1/blackvariant",
        redis_url="redis://127.0.0.1:1/0",
        run_migrations_on_startup=True,
    )
    with TestClient(app_module.create_app(settings)) as startup_client:
        assert startup_client.get("/healthz").status_code == 200
        response = startup_client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["checks"]["startup_migrations"] == {
        "ok": False,
        "latency_ms": 0.0,
        "error": "in_progress",
    }
