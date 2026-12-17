"""Fixed-window rate limits shared by every app process (Redis). If Redis is down, a per-process
memory window takes over, so sign-in keeps working and is still limited."""

import contextlib
import time
from typing import Any

from app.core.logging import get_logger

log = get_logger(__name__)
_memory: dict[str, tuple[float, int]] = {}
MAX_KEYS = 20_000


async def hit(redis: Any, key: str, limit: int, window_seconds: int) -> bool:
    """Count one attempt. Returns True if the caller is still under the limit."""
    count = await _incr(redis, f"rl:{key}", window_seconds)
    return count <= limit


async def peek(redis: Any, key: str, limit: int) -> bool:
    """True if `key` has not reached the limit (does not count an attempt)."""
    try:
        raw = await redis.get(f"rl:{key}")
        return int(raw or 0) < limit
    except Exception:
        start, count = _memory.get(f"rl:{key}", (0.0, 0))
        return count < limit


async def clear(redis: Any, key: str) -> None:
    _memory.pop(f"rl:{key}", None)
    with contextlib.suppress(Exception):
        await redis.delete(f"rl:{key}")


async def _incr(redis: Any, key: str, window: int) -> int:
    try:
        pipe = redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, window, nx=True)
        count, _ = await pipe.execute()
        return int(count)
    except Exception:
        now = time.monotonic()
        if len(_memory) > MAX_KEYS:
            _memory.clear()
        start, count = _memory.get(key, (now, 0))
        if now - start >= window:
            start, count = now, 0
        _memory[key] = (start, count + 1)
        return count + 1
