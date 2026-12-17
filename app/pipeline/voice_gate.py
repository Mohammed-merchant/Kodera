"""Turns down voices in the background, so only the caller starts turns and reaches speech-to-text.

Noise suppression (denoise.py) removes noise but keeps speech, any speech: people talking near
the caller, a TV, a ward. Voice detection then starts turns on them and Whisper writes them down,
or invents "Thank you." / "Bye bye." from them. The caller talks straight into the phone, so
their voice is much louder than the voices around them (typically 15-25 dB).

The gate learns the caller's speaking level during the call and turns down every 10 ms block
that is more than margin_db quieter than it. The level is a high percentile of the recent blocks
near it, so one loud bang or cough does not raise it (and silence the caller after it), and the
background never lowers it (only audio near the caller's level is remembered). It stays open
for HOLD seconds after audio near the caller's level, so the soft ends of the caller's own words
are kept, and the volume changes smoothly within each block (no clicks).

Until the caller has spoken clearly, nothing is turned down.
"""

from __future__ import annotations

import numpy as np
import structlog

log = structlog.get_logger(__name__)

BLOCK_SECONDS = 0.01
CLOSED_DB = -30.0  # how much quieter the background becomes
HOLD = 0.25  # seconds the gate stays open after audio near the caller's level
HISTORY = 500  # blocks remembered (5 s of the caller's audio)
PERCENTILE = 80
START_DB = -38.0  # dBFS: the caller level is set once a block this loud is heard


class VoiceGate:
    """Cleans one call's audio: push() takes 16-bit mono PCM and returns the same amount."""

    def __init__(self, rate: int, margin_db: float = 15.0) -> None:
        self.rate = rate
        self.margin_db = margin_db
        self._block = max(1, int(rate * BLOCK_SECONDS))
        self._history = np.zeros(HISTORY, dtype=np.float32)  # ring of recent near blocks, dB
        self._filled = 0
        self._next = 0
        self._closed = 10 ** (CLOSED_DB / 20)
        self.level: float | None = None  # the caller's speaking level, dBFS
        self._hold = 0  # blocks left before the gate may close
        self._gain = 1.0  # gain at the end of the previous block
        self._blocks = 0
        self._turned_down = 0  # blocks turned down, for the end-of-call log

    def push(self, pcm: bytes) -> bytes:
        if not pcm:
            return pcm
        x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        out = np.empty_like(x)
        hold_blocks = int(HOLD / BLOCK_SECONDS)
        for start in range(0, len(x), self._block):
            block = x[start : start + self._block]
            rms = float(np.sqrt(np.mean(block * block))) if len(block) else 0.0
            db = 20 * np.log10(rms / 32768 + 1e-9)
            self._track(db)
            near = self.level is None or db >= self.level - self.margin_db
            if near:
                self._hold = hold_blocks
            elif self._hold:
                self._hold -= 1
            target = 1.0 if near or self._hold else self._closed
            self._blocks += 1
            self._turned_down += target < 1.0
            # Smooth change across the block: no click when the gate opens or closes.
            ramp = np.linspace(self._gain, target, len(block), endpoint=False, dtype=np.float32)
            out[start : start + len(block)] = block * ramp
            self._gain = target
        return np.clip(out, -32768, 32767).astype(np.int16).tobytes()

    def _track(self, db: float) -> None:
        if self.level is None and db < START_DB:
            return
        if self.level is not None and db < self.level - self.margin_db:
            return  # the background: never part of the caller's level
        self._history[self._next] = db
        self._next = (self._next + 1) % HISTORY
        self._filled = min(self._filled + 1, HISTORY)
        self.level = float(np.percentile(self._history[: self._filled], PERCENTILE))

    @property
    def turned_down(self) -> float:
        """Share of the call's audio that was turned down (0-1)."""
        return self._turned_down / self._blocks if self._blocks else 0.0
