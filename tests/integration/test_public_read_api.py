"""Anonymous visitors cannot access project data."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_project_reads_require_authentication_and_public_context_is_removed(
    client_factory: Callable[..., TestClient],
) -> None:
    client = client_factory()

    for path in ("/v1/runs", "/v1/scenarios", "/v1/trends"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.headers["content-type"].startswith("application/problem+json")

    assert client.get("/v1/auth/public").status_code == 404
    assert client.get("/v1/auth/providers").json() == {
        "google": False,
        "github": False,
        "signup_enabled": False,
    }
