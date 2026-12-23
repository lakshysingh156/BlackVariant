from copy import deepcopy
from typing import Any

import pytest

from blackvariant.redaction import REDACTED, redact_text, redact_value

SECRET = "super-secret-value-1234567890"


@pytest.mark.parametrize(
    "key",
    [
        "authorization",
        "Authorization",
        "x-api-key",
        "api_key",
        "apikey",
        "password",
        "db_password",
        "access_token",
        "refresh-token",
        "Cookie",
        "client_secret",
        "credentials",
    ],
)
def test_sensitive_keys_are_replaced_whole(key: str) -> None:
    assert redact_value({"anything": "here"}, key=key) == REDACTED


def test_redacts_nested_structures_without_mutating_the_input() -> None:
    original: dict[str, Any] = {
        "headers": {"Authorization": "Bearer abcdefghijklmnop", "Accept": "application/json"},
        "request": {"body": {"password": SECRET, "username": "ada"}},
        "events": [{"api_key": SECRET}, "plain", 7, None],
    }
    snapshot = deepcopy(original)

    redacted = redact_value(original)

    assert redacted == {
        "headers": {"Authorization": REDACTED, "Accept": "application/json"},
        "request": {"body": {"password": REDACTED, "username": "ada"}},
        "events": [{"api_key": REDACTED}, "plain", 7, None],
    }
    assert original == snapshot


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Bearer abcdefghijklmnop", REDACTED),
        ("auth header: Basic dXNlcjpwYXNzd29yZA==", f"auth header: {REDACTED}"),
        ("key sk-1234567890abcdefghij", f"key {REDACTED}"),
        ("key sk-ant-api03-abcdefghijklmnopqrstuv", f"key {REDACTED}"),
        ("key sk-proj-abcdefghijklmnopqrstuv", f"key {REDACTED}"),
        ("token bv_abcdefghijklmnopqrstuvwx", f"token {REDACTED}"),
        (
            "postgresql://app:hunter2@db.internal:5432/app",
            f"postgresql://{REDACTED}@db.internal:5432/app",
        ),
        ("redis://:hunter2@cache.internal:6379/0", f"redis://{REDACTED}@cache.internal:6379/0"),
        ("login failed: password=hunter2 for ada", f"login failed: password={REDACTED} for ada"),
        ("header token: abc123xyz, next", f"header token: {REDACTED}, next"),
    ],
)
def test_credential_patterns_in_free_text(raw: str, expected: str) -> None:
    assert redact_text(raw) == expected


@pytest.mark.parametrize(
    "benign",
    [
        "order 1024 refunded successfully",
        "https://example.com/orders/1024?view=full",
        "sk-short is not a key shape",
        "Bearer short",
    ],
)
def test_benign_text_is_left_alone(benign: str) -> None:
    assert redact_text(benign) == benign


def test_non_string_leaves_pass_through() -> None:
    assert redact_value(12.5) == 12.5
    assert redact_value(True) is True
    assert redact_value(None) is None
