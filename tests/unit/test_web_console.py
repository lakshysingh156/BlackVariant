"""Same-origin static console serving for single-container deployments."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from blackvariant.api.app import create_app
from blackvariant.config import Settings

TEST_DATABASE_URL = "postgresql://blackvariant:blackvariant@127.0.0.1:1/blackvariant"
TEST_REDIS_URL = "redis://127.0.0.1:1/0"


def _settings(web_dir: Path | None) -> Settings:
    return Settings(
        environment="test",
        log_level="warning",
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        web_dir=str(web_dir) if web_dir is not None else None,
    )


@pytest.fixture
def web_dir(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    assets = root / "assets"
    assets.mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (root / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    (assets / "app-abc123.js").write_text("console.log('app');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("do not serve", encoding="utf-8")
    return root


@pytest.fixture
def console_client(web_dir: Path) -> Iterator[TestClient]:
    with TestClient(create_app(_settings(web_dir))) as client:
        yield client


def test_requires_index_html(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match=r"BV_WEB_DIR must contain index\.html"):
        create_app(_settings(tmp_path))


def test_root_serves_index_with_console_csp(console_client: TestClient) -> None:
    response = console_client.get("/")

    assert response.status_code == 200
    assert response.text == "<!doctype html><div id=root></div>"
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["content-security-policy"].startswith("default-src 'self';")
    assert response.headers["x-content-type-options"] == "nosniff"


def test_client_side_route_falls_back_to_index(console_client: TestClient) -> None:
    response = console_client.get("/runs/01a2a6db-d778-711c-9159-75de6b9a2a24")

    assert response.status_code == 200
    assert response.text == "<!doctype html><div id=root></div>"
    assert response.headers["content-security-policy"].startswith("default-src 'self';")


def test_hashed_assets_are_immutable_and_root_files_are_no_cache(
    console_client: TestClient,
) -> None:
    asset = console_client.get("/assets/app-abc123.js")
    assert asset.status_code == 200
    assert asset.text == "console.log('app');"
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"

    icon = console_client.get("/favicon.svg")
    assert icon.status_code == 200
    assert icon.headers["cache-control"] == "no-cache"


def test_missing_asset_returns_problem_json(console_client: TestClient) -> None:
    response = console_client.get("/assets/missing-xyz.js")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["content-security-policy"].startswith("default-src 'none';")


def test_unknown_api_route_stays_a_problem_document(console_client: TestClient) -> None:
    response = console_client.get("/v1/does-not-exist")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["title"] == "Not Found"
    assert response.headers["content-security-policy"].startswith("default-src 'none';")


def test_health_endpoints_keep_api_csp(console_client: TestClient) -> None:
    response = console_client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["content-security-policy"].startswith("default-src 'none';")


def test_path_traversal_never_serves_files_outside_web_dir(console_client: TestClient) -> None:
    response = console_client.get("/%2e%2e/secret.txt")

    assert response.status_code in {200, 404}
    assert "do not serve" not in response.text


def test_without_web_dir_unknown_routes_stay_api_404(client: TestClient) -> None:
    response = client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["content-security-policy"].startswith("default-src 'none';")
