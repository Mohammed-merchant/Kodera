"""File storage for call recordings and knowledge files, with short-lived signed links.

Files live under STORAGE_DIR on the server's disk (a Docker volume in production). The browser
never gets a permanent link: signed_url() gives /api/v1/media/<key>?exp=..&sig=.. valid for 15
minutes, checked with an HMAC of the server's AUTH_SECRET. An S3/R2 backend can replace this
module later without changing callers.
"""

import hashlib
import hmac
import re
import time
from pathlib import Path

from app.core import crypto
from app.core.config import Settings
from app.core.tokens import signing_key

KEY_RE = re.compile(r"^[a-z0-9_-]+(/[A-Za-z0-9_.-]+)+$")
TTL_SECONDS = 15 * 60


def _root(settings: Settings) -> Path:
    return Path(settings.storage_dir).resolve()


def path_for(settings: Settings, key: str) -> Path:
    if not KEY_RE.match(key) or ".." in key:
        raise ValueError("bad storage key")
    path = (_root(settings) / key).resolve()
    if _root(settings) not in path.parents:
        raise ValueError("bad storage key")
    return path


def put(settings: Settings, key: str, data: bytes) -> int:
    """Write a file, encrypted when DATA_ENCRYPTION_KEY is set (bound to its key)."""
    path = path_for(settings, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(crypto.encrypt_bytes(settings, data, context=key))
    tmp.replace(path)
    return len(data)


def get(settings: Settings, key: str) -> bytes | None:
    """The file's content (decrypted), or None when it does not exist."""
    try:
        path = path_for(settings, key)
    except ValueError:
        return None
    if not path.is_file():
        return None
    return crypto.decrypt_bytes(settings, path.read_bytes(), context=key)


def encrypt_existing(settings: Settings) -> int:
    """Encrypt files written before the key was set. Returns how many were encrypted."""
    root = _root(settings)
    if not crypto.enabled(settings) or not root.is_dir():
        return 0
    done = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix == ".tmp":
            continue
        key = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        if raw.startswith(crypto.FILE_MAGIC) or not KEY_RE.match(key):
            continue
        put(settings, key, raw)
        done += 1
    return done


def delete(settings: Settings, key: str) -> None:
    try:
        path_for(settings, key).unlink(missing_ok=True)
    except ValueError:
        return


def exists(settings: Settings, key: str) -> bool:
    try:
        return path_for(settings, key).is_file()
    except ValueError:
        return False


def _sig(settings: Settings, key: str, exp: int) -> str:
    return hmac.new(
        signing_key(settings).encode(), f"{key}|{exp}".encode(), hashlib.sha256
    ).hexdigest()[:32]


def signed_url(settings: Settings, key: str, ttl: int = TTL_SECONDS) -> str:
    exp = int(time.time()) + ttl
    return f"/api/v1/media/{key}?exp={exp}&sig={_sig(settings, key, exp)}"


def verify(settings: Settings, key: str, exp: int, sig: str) -> bool:
    return exp >= time.time() and hmac.compare_digest(_sig(settings, key, exp), sig)
