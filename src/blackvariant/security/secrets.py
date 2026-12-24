"""AES-256-GCM encryption for provider credentials at rest.

Ciphertexts are bound to their tenant and provider through associated data, so a
row copied to another project or provider fails authentication on decrypt.
"""

import base64
import binascii
import secrets
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_BYTES = 32
NONCE_BYTES = 12
PROVIDER_SECRET_PLAINTEXT_MAX = 4096


class SecretBoxError(Exception):
    """Ciphertext could not be decrypted with the configured key and context."""


@dataclass(frozen=True)
class EncryptedSecret:
    nonce: str
    ciphertext: str


def provider_secret_aad(project_id: object, provider: str) -> bytes:
    return f"bv:provider-secret:v1:{project_id}:{provider}".encode()


class SecretBox:
    def __init__(self, key: bytes) -> None:
        if len(key) != KEY_BYTES:
            raise ValueError(f"Encryption key must be exactly {KEY_BYTES} bytes.")
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: str, *, aad: bytes) -> EncryptedSecret:
        encoded = plaintext.encode("utf-8")
        if not encoded:
            raise ValueError("Secret must not be empty.")
        if len(encoded) > PROVIDER_SECRET_PLAINTEXT_MAX:
            raise ValueError(f"Secret must be at most {PROVIDER_SECRET_PLAINTEXT_MAX} bytes.")
        nonce = secrets.token_bytes(NONCE_BYTES)
        ciphertext = self._aead.encrypt(nonce, encoded, aad)
        return EncryptedSecret(
            nonce=base64.b64encode(nonce).decode("ascii"),
            ciphertext=base64.b64encode(ciphertext).decode("ascii"),
        )

    def decrypt(self, *, nonce: str, ciphertext: str, aad: bytes) -> str:
        try:
            nonce_bytes = base64.b64decode(nonce, validate=True)
            ciphertext_bytes = base64.b64decode(ciphertext, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SecretBoxError("Stored secret is not valid base64.") from exc
        if len(nonce_bytes) != NONCE_BYTES:
            raise SecretBoxError("Stored secret has an invalid nonce length.")
        try:
            plaintext = self._aead.decrypt(nonce_bytes, ciphertext_bytes, aad)
        except InvalidTag as exc:
            raise SecretBoxError("Stored secret failed authentication.") from exc
        return plaintext.decode("utf-8")
