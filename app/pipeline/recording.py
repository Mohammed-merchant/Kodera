"""Call recording: caller on the left channel, agent on the right, both on one clock.

The Exotel socket hands every caller chunk to `caller()` as it arrives, and the audio output
hands every agent chunk to `agent()` with the moment it is scheduled to play. Both are 16-bit
PCM at 8 kHz. Each chunk is written at its own time offset, so the recording lines up with the
transcript's start_ms. Memory is capped; recording never raises into the call.
"""

import array
import io
import time
import wave

RATE = 8000
MAX_SECONDS = 30 * 60


class CallTap:
    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self._left = bytearray()
        self._right = bytearray()
        self.enabled = True

    def _write(self, buf: bytearray, at: float, pcm: bytes) -> None:
        if not self.enabled or not pcm:
            return
        try:
            start = max(0, int((at - self.t0) * RATE)) * 2
            end = start + len(pcm) - len(pcm) % 2
            if end > MAX_SECONDS * RATE * 2:
                self.enabled = False  # too long: stop recording, never the call
                return
            if len(buf) < end:
                buf.extend(bytes(end - len(buf)))
            # Mix rather than overwrite (a late caller chunk can overlap the previous one).
            cur = array.array("h", bytes(buf[start:end]))
            new = array.array("h", pcm[: end - start])
            mixed = (max(-32768, min(32767, a + b)) for a, b in zip(cur, new, strict=True))
            buf[start:end] = array.array("h", mixed).tobytes()
        except Exception:
            self.enabled = False

    def caller(self, pcm: bytes) -> None:
        self._write(self._left, time.monotonic(), pcm)

    def agent(self, pcm: bytes, at: float) -> None:
        self._write(self._right, at, pcm)

    def wav(self) -> tuple[bytes, int]:
        """The stereo WAV and its length in ms (b"" when nothing was heard)."""
        n = max(len(self._left), len(self._right)) // 2
        if not n:
            return b"", 0
        left = array.array("h", bytes(self._left) + bytes(2 * n - len(self._left)))
        right = array.array("h", bytes(self._right) + bytes(2 * n - len(self._right)))
        frames = array.array("h", bytes(4 * n))
        frames[0::2] = left
        frames[1::2] = right
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(frames.tobytes())
        return out.getvalue(), n * 1000 // RATE
