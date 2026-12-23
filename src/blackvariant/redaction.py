"""Redaction for untrusted text that may reach logs.

Two layers: whole values whose key looks sensitive are replaced outright, and every
remaining string is scrubbed for common credential shapes (bearer tokens, provider
API keys, credentials embedded in connection URLs).
"""

import re
from collections.abc import Mapping
from typing import Any

REDACTED = "[REDACTED]"

_SENSITIVE_KEY_PARTS = (
    "authorization",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "token",
    "cookie",
    "credential",
)

_SUBSTITUTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Scheme://user:password@host (or scheme://:password@host) -> keep scheme and host.
    (
        re.compile(r"\b((?:postgres(?:ql)?|redis|rediss|amqp|https?)://)[^/\s:@]*:[^/\s@]+@"),
        r"\1" + REDACTED + "@",
    ),
    # Authorization header values ("Bearer <token>" / "Basic <token>").
    (re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}"), REDACTED),
    # Provider-style secret keys.
    (re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{16,}"), REDACTED),
    (re.compile(r"\bbv_[A-Za-z0-9_-]{16,}"), REDACTED),
    # key=value / key: value pairs for common secret names in free text.
    (
        re.compile(r"(?i)\b(password|passwd|secret|token|api_key|apikey)(\s*[:=]\s*)[^\s,;\"']+"),
        r"\1\2" + REDACTED,
    ),
)


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(part in normalized for part in _SENSITIVE_KEY_PARTS)


def redact_text(text: str) -> str:
    for pattern, replacement in _SUBSTITUTIONS:
        text = pattern.sub(replacement, text)
    return text


def redact_value(value: Any, *, key: str | None = None) -> Any:
    """Return a redacted copy of ``value``. The input is never mutated."""
    if key is not None and _is_sensitive_key(key):
        return REDACTED
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {str(k): redact_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    return value
