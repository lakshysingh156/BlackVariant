"""Unit tests for password, session, secret-box, rate-limit and concurrency primitives."""

import base64
from collections.abc import Iterator

import pytest

from blackvariant.config import decode_encryption_key
from blackvariant.security.passwords import (
    hash_password,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from blackvariant.security.rate_limit import InMemoryConcurrencyLimiter, InMemoryRateLimiter
from blackvariant.security.secrets import SecretBox, SecretBoxError, provider_secret_aad
from blackvariant.security.sessions import (
    constant_time_equals,
    generate_csrf_token,
    generate_session_token,
    hash_session_token,
)


def test_password_hash_and_verify() -> None:
    encoded = hash_password("correct horse battery staple")
    assert encoded.startswith("$argon2id$")
    assert "correct horse battery staple" not in encoded
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("wrong password value", encoded)
    assert not password_needs_rehash(encoded)


def test_password_validation_and_invalid_hash() -> None:
    with pytest.raises(ValueError, match="at least"):
        hash_password("short")
    with pytest.raises(ValueError, match="at most"):
        hash_password("x" * 257)
    assert not verify_password("anything", "not-a-valid-hash")
    assert password_needs_rehash("not-a-valid-hash")
    assert not constant_time_equals("a", "b")


def test_passwords_are_salted() -> None:
    assert hash_password("same password twice") != hash_password("same password twice")


def test_dummy_verification_never_raises() -> None:
    verify_dummy_password("unknown-account-attempt")


def test_session_tokens_are_random_and_hashed() -> None:
    token = generate_session_token()
    assert len(token) >= 43
    assert hash_session_token(token) != token
    assert len(hash_session_token(token)) == 64
    assert token != generate_session_token()
    csrf = generate_csrf_token()
    assert len(csrf) >= 43
    assert constant_time_equals(csrf, csrf)


def test_encryption_key_decoding() -> None:
    raw = bytes(range(32))
    assert decode_encryption_key(base64.urlsafe_b64encode(raw).decode()) == raw
    assert decode_encryption_key(base64.b64encode(raw).decode()) == raw
    with pytest.raises(ValueError, match="32 bytes"):
        decode_encryption_key(base64.b64encode(b"short").decode())
    with pytest.raises(ValueError, match="base64"):
        decode_encryption_key("%%% not base64 %%%")


def test_secret_box_roundtrip_and_context_binding() -> None:
    box = SecretBox(bytes(range(32)))
    aad = provider_secret_aad("project-a", "anthropic")
    encrypted = box.encrypt("sk-ant-secret", aad=aad)
    assert "sk-ant-secret" not in encrypted.ciphertext
    assert box.decrypt(nonce=encrypted.nonce, ciphertext=encrypted.ciphertext, aad=aad) == (
        "sk-ant-secret"
    )
    other = box.encrypt("sk-ant-secret", aad=aad)
    assert other.nonce != encrypted.nonce
    assert other.ciphertext != encrypted.ciphertext

    with pytest.raises(SecretBoxError):
        box.decrypt(
            nonce=encrypted.nonce,
            ciphertext=encrypted.ciphertext,
            aad=provider_secret_aad("project-b", "anthropic"),
        )
    with pytest.raises(SecretBoxError):
        SecretBox(b"k" * 32).decrypt(
            nonce=encrypted.nonce, ciphertext=encrypted.ciphertext, aad=aad
        )
    tampered = base64.b64encode(
        bytes([base64.b64decode(encrypted.ciphertext)[0] ^ 1])
        + base64.b64decode(encrypted.ciphertext)[1:]
    ).decode()
    with pytest.raises(SecretBoxError):
        box.decrypt(nonce=encrypted.nonce, ciphertext=tampered, aad=aad)
    with pytest.raises(SecretBoxError):
        box.decrypt(nonce="not-base64", ciphertext=encrypted.ciphertext, aad=aad)


def test_secret_box_input_limits() -> None:
    box = SecretBox(b"k" * 32)
    with pytest.raises(ValueError, match="empty"):
        box.encrypt("", aad=b"a")
    with pytest.raises(ValueError, match="at most"):
        box.encrypt("x" * 4097, aad=b"a")
    with pytest.raises(ValueError, match="32 bytes"):
        SecretBox(b"short")


@pytest.mark.asyncio
async def test_in_memory_rate_limiter_fixed_window() -> None:
    now = 100.0

    def clock() -> float:
        return now

    limiter = InMemoryRateLimiter(clock)
    first = await limiter.hit(key="login:ip", limit=2, window_seconds=60)
    second = await limiter.hit(key="login:ip", limit=2, window_seconds=60)
    blocked = await limiter.hit(key="login:ip", limit=2, window_seconds=60)
    assert first.allowed
    assert first.remaining == 1
    assert second.allowed
    assert second.remaining == 0
    assert not blocked.allowed
    assert blocked.retry_after_seconds >= 1

    now = 161.0
    reset = await limiter.hit(key="login:ip", limit=2, window_seconds=60)
    assert reset.allowed
    assert reset.remaining == 1
    other = await limiter.hit(key="login:other", limit=2, window_seconds=60)
    assert other.allowed
    assert other.remaining == 1


@pytest.mark.asyncio
async def test_in_memory_concurrency_limiter_leases() -> None:
    now = 10.0

    def clock() -> float:
        return now

    limiter = InMemoryConcurrencyLimiter(clock)
    assert await limiter.acquire(key="runs", limit=1, lease_seconds=30, member="a")
    assert not await limiter.acquire(key="runs", limit=1, lease_seconds=30, member="b")
    await limiter.release(key="runs", member="a")
    assert await limiter.acquire(key="runs", limit=1, lease_seconds=30, member="b")

    now = 41.0
    assert await limiter.acquire(key="runs", limit=1, lease_seconds=30, member="c")


def test_provider_secret_aad_is_stable() -> None:
    values: Iterator[bytes] = iter([provider_secret_aad("p", "openai")])
    assert next(values) == b"bv:provider-secret:v1:p:openai"
