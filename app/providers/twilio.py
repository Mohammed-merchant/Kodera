"""Twilio provider helpers: Media Streams audio.

Twilio Media Streams (twilio.com/docs/voice/media-streams/websocket-messages):
- JSON events connected, start, media, mark, dtmf, stop with camelCase fields
  (start.callSid, start.streamSid, start.customParameters, media.track, media.payload).
- Audio both ways is 8 kHz mono G.711 mu-law, base64 encoded, any length.
- We send {"event": "media", "streamSid": ..., "media": {"payload": ...}} and
  {"event": "clear", "streamSid": ...} to stop what is still queued.

The voice pipeline works in 16-bit PCM, so audio is converted at the edge of the socket.
"""

import base64
import binascii

import numpy as np

_BIAS = 0x84


def _build_decode_table() -> np.ndarray:
    u = ~np.arange(256, dtype=np.int32) & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    sample = (((mantissa << 3) + _BIAS) << exponent) - _BIAS
    return np.where(sign != 0, -sample, sample).astype("<i2")


def _build_encode_table() -> np.ndarray:
    # The classic 14-bit G.711 encoder (Sun g711.c, the one CPython's audioop used).
    s = np.arange(-32768, 32768, dtype=np.int32) >> 2
    mask = np.where(s < 0, 0x7F, 0xFF)
    mag = np.minimum(np.abs(s), 8159) + 0x21
    seg_end = np.array([0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF, 0x1FFF])
    seg = np.searchsorted(seg_end, mag)
    uval = (np.minimum(seg, 7) << 4) | ((mag >> (np.minimum(seg, 7) + 1)) & 0x0F)
    uval = np.where(seg >= 8, 0x7F, uval)
    return ((uval ^ mask) & 0xFF).astype(np.uint8)


_DECODE = _build_decode_table()  # mu-law byte -> int16
_ENCODE = _build_encode_table()  # int16 + 32768 -> mu-law byte


def ulaw_to_pcm(data: bytes) -> bytes:
    """mu-law bytes -> 16-bit little-endian PCM (twice as long)."""
    return _DECODE[np.frombuffer(data, dtype=np.uint8)].tobytes()


def pcm_to_ulaw(pcm: bytes) -> bytes:
    """16-bit little-endian PCM -> mu-law bytes (half as long). An odd last byte is dropped."""
    usable = len(pcm) - len(pcm) % 2
    samples = np.frombuffer(pcm[:usable], dtype="<i2").astype(np.int32) + 32768
    return _ENCODE[samples].tobytes()


def decode_audio(payload: str) -> bytes | None:
    """A media payload as 16-bit PCM, or None if it is not valid base64."""
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None
    return ulaw_to_pcm(raw) if raw else None


def encode_audio(pcm: bytes) -> str:
    return base64.b64encode(pcm_to_ulaw(pcm)).decode()
