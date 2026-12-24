import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from blackvariant.security.oauth import (
    OAuthCredentials,
    OAuthProviderError,
    authorization_url,
    create_code_challenge,
    fetch_verified_profile,
)


def test_authorization_url_includes_state_and_pkce() -> None:
    credentials = OAuthCredentials(
        client_id="client id",
        client_secret="secret",
        redirect_uri="https://console.example.com/v1/auth/oauth/google/callback",
    )

    url = authorization_url(
        "google",
        credentials=credentials,
        state="random-state",
        code_challenge="challenge",
    )
    parsed = urlparse(url)
    query = parse_qs(parsed.query)

    assert parsed.netloc == "accounts.google.com"
    assert query["client_id"] == ["client id"]
    assert query["redirect_uri"] == [credentials.redirect_uri]
    assert query["state"] == ["random-state"]
    assert query["code_challenge"] == ["challenge"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"] == ["openid email profile"]


def test_code_challenge_is_base64url_sha256() -> None:
    verifier = "an-example-pkce-verifier"
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    assert create_code_challenge(verifier) == expected.rstrip(b"=").decode()


@pytest.mark.asyncio
async def test_google_profile_requires_verified_email(monkeypatch: pytest.MonkeyPatch) -> None:
    original_client = httpx.AsyncClient

    def mock_client(**kwargs: object) -> httpx.AsyncClient:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth2.googleapis.com":
                return httpx.Response(200, json={"access_token": "provider-token"})
            return httpx.Response(
                200,
                json={
                    "sub": "google-subject",
                    "email": "owner@example.com",
                    "email_verified": False,
                },
            )

        return original_client(transport=httpx.MockTransport(respond), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)
    with pytest.raises(OAuthProviderError):
        await fetch_verified_profile(
            "google",
            code="provider-code",
            code_verifier="verifier",
            credentials=OAuthCredentials("client", "secret", "https://example.com/callback"),
        )


@pytest.mark.asyncio
async def test_github_profile_uses_verified_primary_email(monkeypatch: pytest.MonkeyPatch) -> None:
    original_client = httpx.AsyncClient

    def mock_client(**kwargs: object) -> httpx.AsyncClient:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/login/oauth/access_token":
                return httpx.Response(200, json={"access_token": "provider-token"})
            if request.url.path == "/user":
                return httpx.Response(200, json={"id": 12345})
            return httpx.Response(
                200,
                json=[
                    {"email": "other@example.com", "primary": False, "verified": True},
                    {"email": "Owner@Example.com", "primary": True, "verified": True},
                ],
            )

        return original_client(transport=httpx.MockTransport(respond), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)
    profile = await fetch_verified_profile(
        "github",
        code="provider-code",
        code_verifier="verifier",
        credentials=OAuthCredentials("client", "secret", "https://example.com/callback"),
    )

    assert profile.subject == "12345"
    assert profile.email == "owner@example.com"
