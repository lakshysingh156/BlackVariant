"""Google and GitHub OAuth authorization-code flows."""

import base64
import hashlib
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlencode

import httpx

from blackvariant.config import Settings

OAuthProvider = Literal["google", "github"]

_AUTHORIZATION_ENDPOINTS = {
    "google": "https://accounts.google.com/o/oauth2/v2/auth",
    "github": "https://github.com/login/oauth/authorize",
}
_TOKEN_ENDPOINTS = {
    "google": "https://oauth2.googleapis.com/token",
    "github": "https://github.com/login/oauth/access_token",
}
_USERINFO_ENDPOINTS = {
    "google": "https://openidconnect.googleapis.com/v1/userinfo",
    "github": "https://api.github.com/user",
}
_MAX_PROVIDER_TOKEN_LENGTH = 8192


@dataclass(frozen=True)
class OAuthCredentials:
    client_id: str
    client_secret: str
    redirect_uri: str


@dataclass(frozen=True)
class OAuthProfile:
    subject: str
    email: str
    name: str | None = None


class OAuthProviderError(Exception):
    """The configured identity provider could not verify an authorization response."""


def provider_credentials(settings: Settings, provider: OAuthProvider) -> OAuthCredentials | None:
    client_id = getattr(settings, f"{provider}_oauth_client_id")
    client_secret = getattr(settings, f"{provider}_oauth_client_secret")
    redirect_uri = getattr(settings, f"{provider}_oauth_redirect_uri")
    if client_id is None or client_secret is None or redirect_uri is None:
        return None
    return OAuthCredentials(
        client_id=client_id,
        client_secret=client_secret.get_secret_value(),
        redirect_uri=redirect_uri,
    )


def authorization_url(
    provider: OAuthProvider,
    *,
    credentials: OAuthCredentials,
    state: str,
    code_challenge: str,
) -> str:
    scopes = {
        "google": "openid email profile",
        "github": "read:user user:email",
    }
    query = urlencode(
        {
            "client_id": credentials.client_id,
            "redirect_uri": credentials.redirect_uri,
            "response_type": "code",
            "scope": scopes[provider],
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{_AUTHORIZATION_ENDPOINTS[provider]}?{query}"


def create_code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


async def fetch_verified_profile(
    provider: OAuthProvider,
    *,
    code: str,
    code_verifier: str,
    credentials: OAuthCredentials,
) -> OAuthProfile:
    token_payload = {
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "code": code,
        "code_verifier": code_verifier,
        "grant_type": "authorization_code",
        "redirect_uri": credentials.redirect_uri,
    }
    timeout = httpx.Timeout(10.0, connect=3.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            if provider == "google":
                token_response = await client.post(_TOKEN_ENDPOINTS[provider], data=token_payload)
            else:
                token_response = await client.post(
                    _TOKEN_ENDPOINTS[provider],
                    json=token_payload,
                    headers={"Accept": "application/json"},
                )
            token_response.raise_for_status()
            token_body = token_response.json()
            access_token = token_body.get("access_token") if isinstance(token_body, dict) else None
            if (
                not isinstance(access_token, str)
                or not access_token
                or len(access_token) > _MAX_PROVIDER_TOKEN_LENGTH
                or any(ord(char) < 32 or ord(char) == 127 for char in access_token)
            ):
                raise OAuthProviderError

            headers = {"Authorization": f"Bearer {access_token}"}
            if provider == "github":
                headers["Accept"] = "application/vnd.github+json"
                headers["X-GitHub-Api-Version"] = "2022-11-28"
            profile_response = await client.get(
                _USERINFO_ENDPOINTS[provider],
                headers=headers,
            )
            profile_response.raise_for_status()
            profile_body = profile_response.json()
            if not isinstance(profile_body, dict):
                raise OAuthProviderError

            if provider == "google":
                subject = profile_body.get("sub")
                email = profile_body.get("email")
                name = profile_body.get("name")
                verified = profile_body.get("email_verified") is True
            else:
                subject_value = profile_body.get("id")
                subject = str(subject_value) if isinstance(subject_value, int) else None
                name = profile_body.get("name") or profile_body.get("login")
                email_response = await client.get(
                    "https://api.github.com/user/emails",
                    headers=headers,
                    params={"per_page": 100},
                )
                email_response.raise_for_status()
                email_body = email_response.json()
                if not isinstance(email_body, list):
                    raise OAuthProviderError
                primary = next(
                    (
                        item
                        for item in email_body
                        if isinstance(item, dict)
                        and item.get("primary") is True
                        and item.get("verified") is True
                    ),
                    None,
                )
                email = primary.get("email") if primary is not None else None
                verified = primary is not None

    except OAuthProviderError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise OAuthProviderError from exc

    if (
        not verified
        or not isinstance(subject, str)
        or not subject
        or len(subject) > 255
        or not isinstance(email, str)
        or not email
        or len(email) > 320
        or email.count("@") != 1
        or any(char.isspace() or ord(char) < 32 for char in email)
    ):
        raise OAuthProviderError
    return OAuthProfile(
        subject=subject,
        email=email.strip().lower(),
        name=name.strip()[:100] if isinstance(name, str) and name.strip() else None,
    )


__all__ = [
    "OAuthCredentials",
    "OAuthProfile",
    "OAuthProvider",
    "OAuthProviderError",
    "authorization_url",
    "create_code_challenge",
    "fetch_verified_profile",
    "provider_credentials",
]
