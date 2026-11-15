"""Field-level encryption for `nric` (README "Field encryption (nric)").

AES-256-GCM, stored as `v1:<keyid>:<base64 nonce+ciphertext>`. Without
DATA_ENCRYPTION_KEY set, writing `nric` is refused (422) — matches the Go
behaviour exactly, so storing sensitive identifiers is opt-in per
deployment.
"""

import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

from .apperr import ValidationFailed

_VERSION = "v1"


def _key() -> bytes:
    raw = settings.DATA_ENCRYPTION_KEY
    if not raw:
        raise ValidationFailed(
            "nric cannot be stored: DATA_ENCRYPTION_KEY is not configured",
            fields={"nric": "encryption_not_configured"},
        )
    key = base64.b64decode(raw)
    if len(key) != 32:
        raise ValueError("DATA_ENCRYPTION_KEY must decode to 32 bytes (AES-256)")
    return key


def _key_id(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:8]


def encrypt_nric(plaintext: str) -> str:
    key = _key()
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode(), None)
    payload = base64.b64encode(nonce + ciphertext).decode()
    return f"{_VERSION}:{_key_id(key)}:{payload}"


def decrypt_nric(stored: str) -> str:
    _version, _key_id_str, payload = stored.split(":", 2)
    raw = base64.b64decode(payload)
    nonce, ciphertext = raw[:12], raw[12:]
    return AESGCM(_key()).decrypt(nonce, ciphertext, None).decode()


def mask_nric(stored: str | None) -> str | None:
    """Last 3 characters only — never the full value (README)."""
    if not stored:
        return None
    plain = decrypt_nric(stored)
    return f"***{plain[-3:]}" if len(plain) >= 3 else "***"
