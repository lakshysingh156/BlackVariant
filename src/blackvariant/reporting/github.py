"""Create or update the Blackvariant pull-request comment via GitHub's REST API."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from blackvariant.reporting.suite import normalize_http_url

COMMENT_MARKER = "<!-- blackvariant:pr-comment -->"
DEFAULT_COMMENT_AUTHOR = "github-actions[bot]"
DEFAULT_GITHUB_API_URL = "https://api.github.com"
MAX_COMMENT_CHARS = 65_536
_API_VERSION = "2022-11-28"
_PAGE_SIZE = 100
_MAX_PAGES = 20
_REPOSITORY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$")


class GitHubCommentError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class PostedComment:
    comment_id: int
    url: str | None
    updated: bool


class _GitHubHttp(Protocol):
    def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response: ...

    def post(
        self,
        url: str,
        *,
        json: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> httpx.Response: ...

    def patch(
        self,
        url: str,
        *,
        json: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> httpx.Response: ...


def _new_client(timeout: float) -> httpx.Client:
    try:
        return httpx.Client(timeout=timeout)
    except httpx.InvalidURL:
        return httpx.Client(timeout=timeout, trust_env=False)


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": _API_VERSION,
    }


def _response_detail(response: httpx.Response) -> str:
    try:
        parsed = response.json()
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        message = parsed.get("message")
        if isinstance(message, str) and message:
            return message
    return f"HTTP {response.status_code}"


def _http_error(response: httpx.Response) -> GitHubCommentError:
    return GitHubCommentError(
        f"GitHub API request failed ({response.status_code}): {_response_detail(response)}",
        status_code=response.status_code,
    )


def validate_github_api_url(value: str) -> str:
    """Validate and normalize the GitHub REST base URL; the token requires HTTPS."""
    base = normalize_http_url(value)
    parts = urlsplit(base)
    if parts.scheme != "https" and parts.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("must use https so the token is not sent in plaintext.")
    return base


def validate_pr_comment_target(
    *,
    token: str,
    repository: str,
    pull_number: int,
    comment_author: str = DEFAULT_COMMENT_AUTHOR,
) -> tuple[str, str, str]:
    """Validate PR-comment target settings without making a network request."""
    cleaned_token = token.strip()
    if not cleaned_token:
        raise ValueError("GitHub token is required to post a PR comment.")
    if not _REPOSITORY.fullmatch(repository):
        raise ValueError("GitHub repository must look like 'owner/name'.")
    if isinstance(pull_number, bool) or pull_number < 1:
        raise ValueError("Pull request number must be at least 1.")
    if not comment_author.strip():
        raise ValueError("GitHub comment author is required.")
    return cleaned_token, repository, comment_author


def _validate(
    *,
    token: str,
    repository: str,
    pull_number: int,
    body: str,
    comment_author: str,
) -> tuple[str, str, str]:
    cleaned_token, cleaned_repository, cleaned_author = validate_pr_comment_target(
        token=token,
        repository=repository,
        pull_number=pull_number,
        comment_author=comment_author,
    )
    if not body.strip():
        raise ValueError("PR comment body cannot be empty.")
    if len(body) > MAX_COMMENT_CHARS:
        raise ValueError(f"PR comment exceeds GitHub's {MAX_COMMENT_CHARS}-character limit.")
    return cleaned_token, cleaned_repository, cleaned_author


def _find_existing_comment(
    client: _GitHubHttp,
    *,
    comments_url: str,
    headers: Mapping[str, str],
    comment_author: str,
) -> int | None:
    for page in range(1, _MAX_PAGES + 1):
        response = client.get(
            comments_url,
            params={"per_page": _PAGE_SIZE, "page": page},
            headers=headers,
        )
        if response.status_code >= 400:
            raise _http_error(response)
        try:
            comments = response.json()
        except ValueError as exc:
            raise GitHubCommentError("Unexpected GitHub comments response.") from exc
        if not isinstance(comments, list):
            raise GitHubCommentError("Unexpected GitHub comments response.")
        for comment in comments:
            if not isinstance(comment, dict):
                continue
            body = comment.get("body")
            user = comment.get("user")
            login = user.get("login") if isinstance(user, dict) else None
            comment_id = comment.get("id")
            if (
                isinstance(body, str)
                and COMMENT_MARKER in body
                and login == comment_author
                and isinstance(comment_id, int)
                and not isinstance(comment_id, bool)
            ):
                return comment_id
        if len(comments) < _PAGE_SIZE:
            return None
    return None


def _posted_comment(response: httpx.Response, *, updated: bool) -> PostedComment:
    try:
        parsed = response.json()
    except ValueError as exc:
        raise GitHubCommentError("Unexpected GitHub comment response.") from exc
    if not isinstance(parsed, dict):
        raise GitHubCommentError("Unexpected GitHub comment response.")
    comment_id = parsed.get("id")
    if not isinstance(comment_id, int) or isinstance(comment_id, bool):
        raise GitHubCommentError("GitHub comment response did not include an id.")
    url = parsed.get("html_url")
    return PostedComment(
        comment_id=comment_id,
        url=url if isinstance(url, str) and url else None,
        updated=updated,
    )


def _upsert(
    client: _GitHubHttp,
    *,
    token: str,
    repository: str,
    pull_number: int,
    body: str,
    api_url: str,
    comment_author: str,
) -> PostedComment:
    headers = _headers(token)
    comments_url = f"{api_url}/repos/{repository}/issues/{pull_number}/comments"
    existing = _find_existing_comment(
        client,
        comments_url=comments_url,
        headers=headers,
        comment_author=comment_author,
    )
    if existing is not None:
        response = client.patch(
            f"{api_url}/repos/{repository}/issues/comments/{existing}",
            json={"body": body},
            headers=headers,
        )
        if response.status_code < 400:
            return _posted_comment(response, updated=True)
        if response.status_code not in (403, 404):
            raise _http_error(response)
    response = client.post(comments_url, json={"body": body}, headers=headers)
    if response.status_code >= 400:
        raise _http_error(response)
    return _posted_comment(response, updated=False)


def upsert_pr_comment(
    *,
    token: str,
    repository: str,
    pull_number: int,
    body: str,
    api_url: str | None = None,
    comment_author: str = DEFAULT_COMMENT_AUTHOR,
    timeout: float = 10.0,
    client: _GitHubHttp | None = None,
) -> PostedComment:
    """Post or update the Blackvariant PR comment; retries reuse the marker."""
    if not body.strip():
        raise ValueError("PR comment body cannot be empty.")
    cleaned_body = body.rstrip()
    if COMMENT_MARKER not in cleaned_body:
        cleaned_body = f"{cleaned_body}\n\n{COMMENT_MARKER}"
    cleaned_token, cleaned_repository, cleaned_author = _validate(
        token=token,
        repository=repository,
        pull_number=pull_number,
        body=cleaned_body,
        comment_author=comment_author,
    )
    base = validate_github_api_url(
        api_url or os.environ.get("GITHUB_API_URL") or DEFAULT_GITHUB_API_URL
    )
    if client is not None:
        return _upsert(
            client,
            token=cleaned_token,
            repository=cleaned_repository,
            pull_number=pull_number,
            body=cleaned_body,
            api_url=base,
            comment_author=cleaned_author,
        )
    with _new_client(timeout) as owned:
        return _upsert(
            owned,
            token=cleaned_token,
            repository=cleaned_repository,
            pull_number=pull_number,
            body=cleaned_body,
            api_url=base,
            comment_author=cleaned_author,
        )
