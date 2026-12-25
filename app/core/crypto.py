"""Encryption at rest (HIPAA 164.312(a)(2)(iv)): call recordings, knowledge files and stored
secrets (Twilio / Google tokens, two-step sign-in secrets) are encrypted with AES-256-GCM.

The key is DATA_ENCRYPTION_KEY in .env: 32 random bytes, URL-safe base64. Make one with
    python -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
Keep a copy somewhere safe and apart from the backups: without it the encrypted data cannot be
read, by anyone.

    blob = encrypt_bytes(settings, data)      # files: b"KDENC1" + nonce + ciphertext
    data = decrypt_bytes(settings, blob)      # files written before encryption pass through
    text = encrypt_text(settings, "secret")   # database values: "enc:v1:<base64>"
    plain = decrypt_text(settings, text)      # values saved before encryption pass through

Without a key nothing is encrypted (local development); the admin health page says so.
GCM also detects tampering: a changed file or value fails to decrypt (CryptoError).
"""

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings

FILE_MAGIC = b"KDENC1"
TEXT_PREFIX = "enc:v1:"
NONCE_BYTES = 12


class CryptoError(Exception):
    """A value is encrypted but the key is missing or wrong, or the data was changed."""


def _key(settings: Settings) -> bytes | None:
    raw = settings.data_encryption_key.get_secret_value().strip()
    if not raw:
        return None
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except ValueError as exc:
        raise CryptoError("DATA_ENCRYPTION_KEY is not valid base64") from exc
    if len(key) != 32:
        raise CryptoError("DATA_ENCRYPTION_KEY must be 32 bytes (44 base64 characters)")
    return key


def enabled(settings: Settings) -> bool:
    return _key(settings) is not None


def _seal(key: bytes, data: bytes, context: bytes) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, data, context)


def _open(key: bytes, blob: bytes, context: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], context)
    except Exception as exc:  # InvalidTag: wrong key or changed data
        raise CryptoError("cannot decrypt: wrong key or the data was changed") from exc


def encrypt_bytes(settings: Settings, data: bytes, context: str = "") -> bytes:
    """context: e.g. the storage key, so a file cannot be swapped for another one unnoticed."""
    key = _key(settings)
    if key is None:
        return data
    return FILE_MAGIC + _seal(key, data, context.encode())


def decrypt_bytes(settings: Settings, blob: bytes, context: str = "") -> bytes:
    if not blob.startswith(FILE_MAGIC):
        return blob  # written before encryption was switched on
    key = _key(settings)
    if key is None:
        raise CryptoError("this file is encrypted: set DATA_ENCRYPTION_KEY")
    return _open(key, blob[len(FILE_MAGIC) :], context.encode())


def is_encrypted_text(value: str | None) -> bool:
    return bool(value) and str(value).startswith(TEXT_PREFIX)


def encrypt_text(settings: Settings, value: str) -> str:
    key = _key(settings)
    if key is None or not value or is_encrypted_text(value):
        return value
    blob = _seal(key, value.encode(), b"text")
    return TEXT_PREFIX + base64.urlsafe_b64encode(blob).decode()


def decrypt_text(settings: Settings, value: str | None) -> str:
    if not value or not is_encrypted_text(value):
        return value or ""
    key = _key(settings)
    if key is None:
        raise CryptoError("this value is encrypted: set DATA_ENCRYPTION_KEY")
    blob = base64.urlsafe_b64decode(value[len(TEXT_PREFIX) :])
    return _open(key, blob, b"text").decode()
