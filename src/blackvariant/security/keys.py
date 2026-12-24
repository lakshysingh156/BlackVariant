"""API key generation and hashing.

Keys are 256 bits of randomness rendered as ``bv_<urlsafe>``. Only a SHA-256
digest is stored; the plaintext is shown once at creation time. A slow KDF is
unnecessary here because the secret is high-entropy (256 random bits), unlike
a low-entropy user password; SHA-256 is the appropriate preimage-resistant
hash for uniformly random bearer tokens.
"""

import hashlib
import secrets
from dataclasses import dataclass

KEY_PREFIX = "bv_"
_DISPLAY_PREFIX_LENGTH = 12


@dataclass(frozen=True)
class GeneratedApiKey:
    plaintext: str
    prefix: str
    key_hash: str


def hash_api_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def generate_api_key() -> GeneratedApiKey:
    plaintext = KEY_PREFIX + secrets.token_urlsafe(32)
    return GeneratedApiKey(
        plaintext=plaintext,
        prefix=plaintext[:_DISPLAY_PREFIX_LENGTH],
        key_hash=hash_api_key(plaintext),
    )
