"""Encryption at rest: recordings and files on disk, stored secrets and two-step secrets in the
database are unreadable without DATA_ENCRYPTION_KEY; the app still reads them, and data saved
before the key was set keeps working."""

import base64
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.business import integrations
from app.core import crypto
from app.core.config import Settings
from app.db.models import IntegrationSetting, User
from app.services import auth as auth_service
from app.services import storage

KEY = base64.urlsafe_b64encode(os.urandom(32)).decode()


def _settings(tmp: Path | None = None, key: str = KEY) -> Settings:
    extra: dict[str, Any] = {"storage_dir": str(tmp)} if tmp else {}
    return Settings(
        _env_file=None,
        auth_secret=SecretStr("t" * 48),
        data_encryption_key=SecretStr(key),
        **extra,
    )  # type: ignore[arg-type]


def test_bytes_and_text_round_trip() -> None:
    s = _settings()
    blob = crypto.encrypt_bytes(s, b"RIFF caller audio", context="t1/recordings/a.wav")
    assert blob.startswith(crypto.FILE_MAGIC) and b"caller audio" not in blob
    assert crypto.decrypt_bytes(s, blob, context="t1/recordings/a.wav") == b"RIFF caller audio"
    # Bound to its storage key: a file moved under another name does not open.
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_bytes(s, blob, context="t2/recordings/a.wav")
    text = crypto.encrypt_text(s, "twilio-token-123")
    assert text.startswith("enc:v1:") and "twilio" not in text
    assert crypto.decrypt_text(s, text) == "twilio-token-123"
    assert crypto.encrypt_text(s, text) == text  # never twice


def test_wrong_key_or_changed_data_fails() -> None:
    s = _settings()
    blob = bytearray(crypto.encrypt_bytes(s, b"secret"))
    blob[-1] ^= 1
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_bytes(s, bytes(blob))
    other = _settings(key=base64.urlsafe_b64encode(os.urandom(32)).decode())
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_text(other, crypto.encrypt_text(s, "x"))
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt_text(_settings(key=""), crypto.encrypt_text(s, "x"))  # key removed
    with pytest.raises(crypto.CryptoError):
        crypto.enabled(_settings(key="too-short"))


def test_without_a_key_nothing_changes() -> None:
    s = _settings(key="")
    assert not crypto.enabled(s)
    assert crypto.encrypt_bytes(s, b"abc") == b"abc"
    assert crypto.encrypt_text(s, "abc") == "abc"
    assert crypto.decrypt_text(s, "abc") == "abc"


def test_files_are_encrypted_on_disk(tmp_path: Path) -> None:
    plain = _settings(tmp_path, key="")
    storage.put(plain, "t1/recordings/old.wav", b"RIFF old call")  # before the key
    s = _settings(tmp_path)
    storage.put(s, "t1/recordings/new.wav", b"RIFF new call")
    raw = (tmp_path / "t1/recordings/new.wav").read_bytes()
    assert b"new call" not in raw
    assert storage.get(s, "t1/recordings/new.wav") == b"RIFF new call"
    assert storage.get(s, "t1/recordings/old.wav") == b"RIFF old call"  # still readable
    assert storage.encrypt_existing(s) == 1 and storage.encrypt_existing(s) == 0
    assert b"old call" not in (tmp_path / "t1/recordings/old.wav").read_bytes()
    assert storage.get(s, "t1/recordings/old.wav") == b"RIFF old call"
    assert storage.get(s, "t1/recordings/missing.wav") is None


async def test_media_link_decrypts_and_seeks(tmp_path: Path) -> None:
    import httpx

    from app.core.config import get_settings
    from app.main import app

    s = _settings(tmp_path)
    storage.put(s, "t1/recordings/c.wav", b"0123456789")
    app.dependency_overrides[get_settings] = lambda: s
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            url = storage.signed_url(s, "t1/recordings/c.wav")
            r = await c.get(url)
            assert r.status_code == 200 and r.content == b"0123456789"
            assert r.headers["accept-ranges"] == "bytes"
            r = await c.get(url, headers={"Range": "bytes=2-5"})
            assert r.status_code == 206 and r.content == b"2345"
            assert r.headers["content-range"] == "bytes 2-5/10"
            assert (await c.get(url, headers={"Range": "bytes=-3"})).content == b"789"
            assert (await c.get(url, headers={"Range": "bytes=50-"})).status_code == 416
    finally:
        app.dependency_overrides.clear()


async def test_stored_secrets_are_encrypted(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    s = _settings()
    monkeypatch.setattr(integrations, "get_settings", lambda: s)
    integrations._cache = None
    try:
        await integrations.save(
            session_factory, {"twilio_auth_token": "tok-abcdef123", "twilio_account_sid": "AC1"}
        )
        async with session_factory() as db:
            rows = {r.key: r.value for r in (await db.scalars(select(IntegrationSetting))).all()}
        assert rows["twilio_auth_token"].startswith("enc:v1:")  # the token
        assert rows["twilio_account_sid"] == "AC1"  # not a secret
        values = await integrations.load(session_factory, fresh=True)
        assert values["twilio_auth_token"] == "tok-abcdef123"
    finally:
        integrations._cache = None


def test_two_step_secrets_are_encrypted() -> None:
    s = _settings()
    stored = auth_service.store_totp(s, "JBSWY3DPEHPK3PXP", pending=True)
    assert stored.startswith("pending:enc:v1:") and "JBSWY3" not in stored
    user = User(email="x@y.dev", totp_secret=stored)
    assert auth_service.totp_secret(s, user) == "JBSWY3DPEHPK3PXP"
    assert not user.two_factor  # still pending
    user.totp_secret = auth_service.store_totp(s, "JBSWY3DPEHPK3PXP", pending=False)
    assert user.two_factor and auth_service.totp_secret(s, user) == "JBSWY3DPEHPK3PXP"
    # A secret saved before encryption still works.
    assert auth_service.totp_secret(s, User(email="o@y.dev", totp_secret="JBSWY3DP")) == "JBSWY3DP"
