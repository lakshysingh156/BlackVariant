"""GitHub PR comment upsert: marker behavior, ownership, pagination and errors."""

from collections.abc import Mapping
from typing import Any

import httpx
import pytest

from blackvariant.reporting.github import (
    COMMENT_MARKER,
    GitHubCommentError,
    upsert_pr_comment,
)


class FakeGitHub:
    def __init__(
        self,
        pages: list[list[dict[str, Any]]] | None = None,
        *,
        get_status: int = 200,
        post_status: int = 201,
        patch_status: int = 200,
        get_payload: Any = None,
        post_payload: Any = None,
        patch_payload: Any = None,
    ) -> None:
        self.pages = pages if pages is not None else [[]]
        self.get_status = get_status
        self.post_status = post_status
        self.patch_status = patch_status
        self.get_payload = get_payload
        self.post_payload = post_payload
        self.patch_payload = patch_payload
        self.calls: list[dict[str, Any]] = []
        self._page = 0

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        self.calls.append({"method": "GET", "url": url, "params": params, "headers": headers})
        if self.get_status >= 400:
            payload = self.get_payload or {"message": "Bad credentials"}
            return httpx.Response(self.get_status, json=payload)
        payload = self.get_payload
        if payload is None:
            payload = self.pages[self._page] if self._page < len(self.pages) else []
            self._page += 1
        return httpx.Response(200, json=payload)

    def post(
        self,
        url: str,
        *,
        json: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> httpx.Response:
        self.calls.append({"method": "POST", "url": url, "json": json, "headers": headers})
        if self.post_status >= 400:
            return httpx.Response(self.post_status, json=self.post_payload or {"message": "no"})
        return httpx.Response(
            self.post_status,
            json=self.post_payload
            or {"id": 99, "html_url": "https://github.com/acme/agent/pull/7#issuecomment-99"},
        )

    def patch(
        self,
        url: str,
        *,
        json: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> httpx.Response:
        self.calls.append({"method": "PATCH", "url": url, "json": json, "headers": headers})
        if self.patch_status >= 400:
            return httpx.Response(self.patch_status, json=self.patch_payload or {"message": "no"})
        return httpx.Response(
            self.patch_status,
            json=self.patch_payload
            or {"id": 42, "html_url": "https://github.com/acme/agent/pull/7#issuecomment-42"},
        )


BASE = "https://api.github.example"


def test_posts_new_comment_with_marker_and_auth_headers() -> None:
    fake = FakeGitHub(
        pages=[
            [
                {"id": 1, "body": "unrelated", "user": {"login": "github-actions[bot]"}},
                {
                    "id": 2,
                    "body": COMMENT_MARKER,
                    "user": {"login": "not-the-bot"},
                },
            ]
        ]
    )
    result = upsert_pr_comment(
        token="ghs_secret_token",
        repository="acme/agent",
        pull_number=7,
        body="## Blackvariant regression report\n\n**Verdict: PASS**",
        api_url=BASE + "/",
        client=fake,
    )
    assert result.updated is False
    assert result.comment_id == 99
    assert result.url == "https://github.com/acme/agent/pull/7#issuecomment-99"
    assert [call["method"] for call in fake.calls] == ["GET", "POST"]
    comments_url = f"{BASE}/repos/acme/agent/issues/7/comments"
    assert fake.calls[0]["url"] == comments_url
    assert fake.calls[0]["params"] == {"per_page": 100, "page": 1}
    assert fake.calls[1]["url"] == comments_url
    body = fake.calls[1]["json"]["body"]
    assert body.startswith("## Blackvariant regression report")
    assert body.count(COMMENT_MARKER) == 1
    assert body.endswith(COMMENT_MARKER)
    assert fake.calls[0]["headers"]["Authorization"] == "Bearer ghs_secret_token"
    assert fake.calls[0]["headers"]["Accept"] == "application/vnd.github+json"
    assert fake.calls[0]["headers"]["X-GitHub-Api-Version"] == "2022-11-28"


def test_updates_existing_bot_comment_with_marker() -> None:
    fake = FakeGitHub(
        pages=[
            [
                {
                    "id": 42,
                    "body": "old report\n\n" + COMMENT_MARKER,
                    "user": {"login": "github-actions[bot]"},
                }
            ]
        ],
        patch_payload={
            "id": 42,
            "html_url": "https://github.com/acme/agent/pull/7#issuecomment-42",
        },
    )
    body = "new report\n\n" + COMMENT_MARKER
    result = upsert_pr_comment(
        token="t",
        repository="acme/agent",
        pull_number=7,
        body=body,
        api_url=BASE,
        client=fake,
    )
    assert result.updated is True
    assert result.comment_id == 42
    assert [call["method"] for call in fake.calls] == ["GET", "PATCH"]
    assert fake.calls[1]["url"] == f"{BASE}/repos/acme/agent/issues/comments/42"
    assert fake.calls[1]["json"] == {"body": body}


def test_marker_comment_by_other_user_is_never_edited() -> None:
    fake = FakeGitHub(
        pages=[
            [
                {
                    "id": 5,
                    "body": "spoof\n" + COMMENT_MARKER,
                    "user": {"login": "attacker"},
                }
            ]
        ]
    )
    result = upsert_pr_comment(
        token="t",
        repository="acme/agent",
        pull_number=7,
        body="report",
        api_url=BASE,
        client=fake,
    )
    assert result.updated is False
    assert [call["method"] for call in fake.calls] == ["GET", "POST"]


def test_finds_marker_across_comment_pages() -> None:
    first_page = [
        {"id": index, "body": f"comment {index}", "user": {"login": "github-actions[bot]"}}
        for index in range(1, 101)
    ]
    second_page = [
        {
            "id": 500,
            "body": COMMENT_MARKER,
            "user": {"login": "custom-bot"},
        }
    ]
    fake = FakeGitHub(
        pages=[first_page, second_page],
        patch_payload={
            "id": 500,
            "html_url": "https://github.com/acme/agent/pull/7#issuecomment-500",
        },
    )
    result = upsert_pr_comment(
        token="t",
        repository="acme/agent",
        pull_number=7,
        body="report",
        api_url=BASE,
        comment_author="custom-bot",
        client=fake,
    )
    assert result.updated is True
    assert [call["method"] for call in fake.calls] == ["GET", "GET", "PATCH"]
    assert fake.calls[1]["params"] == {"per_page": 100, "page": 2}
    assert fake.calls[2]["url"] == f"{BASE}/repos/acme/agent/issues/comments/500"


def test_forbidden_patch_falls_back_to_post() -> None:
    fake = FakeGitHub(
        pages=[
            [
                {
                    "id": 42,
                    "body": COMMENT_MARKER,
                    "user": {"login": "github-actions[bot]"},
                }
            ]
        ],
        patch_status=403,
        patch_payload={"message": "Resource not accessible by integration"},
    )
    result = upsert_pr_comment(
        token="t",
        repository="acme/agent",
        pull_number=7,
        body="report",
        api_url=BASE,
        client=fake,
    )
    assert result.updated is False
    assert [call["method"] for call in fake.calls] == ["GET", "PATCH", "POST"]


def test_http_errors_are_reported_without_token() -> None:
    fake = FakeGitHub(get_status=401)
    with pytest.raises(GitHubCommentError, match="Bad credentials") as excinfo:
        upsert_pr_comment(
            token="ghs_super_secret",
            repository="acme/agent",
            pull_number=7,
            body="report",
            api_url=BASE,
            client=fake,
        )
    assert excinfo.value.status_code == 401
    assert "ghs_super_secret" not in str(excinfo.value)

    post_fail = FakeGitHub(
        post_status=422,
        post_payload={"message": "Validation Failed"},
    )
    with pytest.raises(GitHubCommentError, match="Validation Failed") as post_excinfo:
        upsert_pr_comment(
            token="ghs_super_secret",
            repository="acme/agent",
            pull_number=7,
            body="report",
            api_url=BASE,
            client=post_fail,
        )
    assert post_excinfo.value.status_code == 422


def test_unexpected_responses_raise_comment_error() -> None:
    bad_list = FakeGitHub(get_payload={"unexpected": True})
    with pytest.raises(GitHubCommentError, match="comments response"):
        upsert_pr_comment(
            token="t",
            repository="acme/agent",
            pull_number=7,
            body="report",
            api_url=BASE,
            client=bad_list,
        )
    bad_post = FakeGitHub(post_payload={"html_url": "missing-id"})
    with pytest.raises(GitHubCommentError, match="did not include an id"):
        upsert_pr_comment(
            token="t",
            repository="acme/agent",
            pull_number=7,
            body="report",
            api_url=BASE,
            client=bad_post,
        )


def test_validation_rejects_bad_inputs() -> None:
    common: dict[str, Any] = {
        "token": "t",
        "repository": "acme/agent",
        "pull_number": 7,
        "body": "report",
        "api_url": BASE,
        "client": FakeGitHub(),
    }
    with pytest.raises(ValueError, match="GitHub token"):
        upsert_pr_comment(**{**common, "token": "   "})
    with pytest.raises(ValueError, match="owner/name"):
        upsert_pr_comment(**{**common, "repository": "../escape"})
    with pytest.raises(ValueError, match="owner/name"):
        upsert_pr_comment(**{**common, "repository": "acme/.."})
    with pytest.raises(ValueError, match="at least 1"):
        upsert_pr_comment(**{**common, "pull_number": 0})
    with pytest.raises(ValueError, match="cannot be empty"):
        upsert_pr_comment(**{**common, "body": " \n "})
    with pytest.raises(ValueError, match="character limit"):
        upsert_pr_comment(**{**common, "body": "x" * 70_000})
    with pytest.raises(ValueError, match="comment author"):
        upsert_pr_comment(**{**common, "comment_author": " "})
    with pytest.raises(ValueError, match="http\\(s\\) URL"):
        upsert_pr_comment(**{**common, "api_url": "ftp://api.github.example"})
    with pytest.raises(ValueError, match="must use https"):
        upsert_pr_comment(**{**common, "api_url": "http://api.github.example"})


def test_uses_github_api_url_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_API_URL", "https://ghe.example/api/v3/")
    fake = FakeGitHub()
    upsert_pr_comment(
        token="t",
        repository="acme/agent",
        pull_number=7,
        body="report",
        client=fake,
    )
    assert fake.calls[0]["url"] == "https://ghe.example/api/v3/repos/acme/agent/issues/7/comments"
