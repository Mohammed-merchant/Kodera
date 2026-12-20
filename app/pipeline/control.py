"""Remote control of a live call: the dashboard can end it.

The API publishes "end" on the Redis channel call:<sid>:control; the process that holds the
call's WebSocket listens for the length of the call and ends it like a hang-up.
"""

import contextlib
from collections.abc import Callable
from typing import Any

import structlog

log = structlog.get_logger(__name__)


def channel(call_sid: str) -> str:
    return f"call:{call_sid}:control"


async def listen(redis: Any, call_sid: str, on_end: Callable[[str], None]) -> None:
    """Runs until cancelled (the call ended) or an "end" message arrives."""
    try:
        pubsub = redis.pubsub()
        await pubsub.subscribe(channel(call_sid))
    except Exception:
        log.warning("call_control_unavailable", call_sid=call_sid)  # Redis down: no remote end
        return
    try:
        async for message in pubsub.listen():
            data = message.get("data") if isinstance(message, dict) else None
            if message.get("type") == "message" and (data == b"end" or data == "end"):
                log.info("call_ended_by_admin", call_sid=call_sid)
                on_end("ended by admin")
                return
    except Exception:
        log.warning("call_control_lost", call_sid=call_sid)
    finally:
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel(call_sid))
            await pubsub.aclose()


async def end_call(redis: Any, call_sid: str) -> int:
    """Ask the process holding the call to end it. Returns how many listeners got it."""
    return int(await redis.publish(channel(call_sid), "end"))
