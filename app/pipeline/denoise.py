"""Noise suppression for the caller's audio (RNNoise), before voice detection and speech-to-text.

Traffic, fans, TV and crowd noise on a phone line start false turns, cut the agent off and add
wrong words to the transcript. RNNoise is a small neural filter made for live calls: about 1%
of one CPU core per call and 10 ms of delay, no GPU.

RNNoise works on 48 kHz audio in 10 ms frames, so the 8 kHz phone audio is resampled up,
cleaned and resampled back down. A little of the original sound is mixed back in (NOISE_KEEP):
a fully silenced background can swallow quiet speech, which costs more than faint noise.

The library comes from the pyrnnoise wheel (installed without its heavy extras, see the
Dockerfile). Only its compiled library is used, through ctypes. If it is missing or fails, the
audio passes through unchanged: noise suppression can never break a call.
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import platform
import time
from typing import Any

import numpy as np
import structlog
from livekit import rtc

log = structlog.get_logger(__name__)

RN_RATE = 48_000
RN_FRAME = 480  # samples per RNNoise frame (10 ms at 48 kHz)
# Safety limit: all calls share one process, so if cleaning costs more than this share of the
# audio's own duration (CPU time / audio time) the filter turns itself off for that call and the
# audio passes through as before. The cost is judged per WINDOW seconds of audio and only a run
# of OVER_WINDOWS slow windows switches it off: the first seconds of a call (connecting, the
# greeting, voice detection starting) make every thread slower for a moment, and one early
# sample of that switched the filter off on every call on the new server. It counts the CPU time
# of the calling thread, not wall time, so waiting for other threads (GIL) is not counted either.
# The cost per call depends on how busy the server is: audio arrives every 20 ms and on a quiet
# VM the CPU idles in between, so each 10 ms frame starts with cold caches. Measured on the L4
# server (CPU per second of audio): 1 call 0.27-0.35, 4 calls 0.16 each, 10 calls 0.08 each,
# no pauses 0.07. A limit of 0.15 switched it off on every single call while the server was
# idle; 0.5 still catches a broken or runaway filter.
MAX_LOAD = 0.5
WINDOW = 4.0
OVER_WINDOWS = 2

_lib: Any = None
_lib_tried = False


def _library() -> Any:
    """The RNNoise library, loaded once; None when it is not installed."""
    global _lib, _lib_tried
    if _lib_tried:
        return _lib
    _lib_tried = True
    try:
        spec = importlib.util.find_spec("pyrnnoise")  # does not import it (its extras are absent)
        if spec is None or not spec.submodule_search_locations:
            raise OSError("pyrnnoise is not installed")
        name = {"Windows": "rnnoise.dll", "Darwin": "librnnoise.dylib"}.get(
            platform.system(), "librnnoise.so"
        )
        lib = ctypes.CDLL(os.path.join(spec.submodule_search_locations[0], name))
        lib.rnnoise_create.argtypes = [ctypes.c_void_p]
        lib.rnnoise_create.restype = ctypes.c_void_p
        lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
        lib.rnnoise_process_frame.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)
        ]  # fmt: skip
        lib.rnnoise_process_frame.restype = ctypes.c_float
        if lib.rnnoise_get_frame_size() != RN_FRAME:
            raise OSError("unexpected RNNoise frame size")
        _lib = lib
    except Exception as exc:
        log.warning("noise_suppression_unavailable", error=f"{type(exc).__name__}: {exc}"[:200])
    return _lib


class Denoiser:
    """Cleans one call's audio. push() takes 16-bit mono PCM at `rate` and returns cleaned PCM
    of the same format (slightly delayed: what comes out lags what goes in by ~10-20 ms)."""

    def __init__(self, rate: int, keep: float = 0.15) -> None:
        self.rate = rate
        self.keep = min(max(keep, 0.0), 1.0)
        self._lib = _library()
        self._state: int | None = self._lib.rnnoise_create(None) if self._lib else None
        if self._state is None:
            return
        self._up = rtc.AudioResampler(rate, RN_RATE, quality=rtc.AudioResamplerQuality.QUICK)
        self._down = rtc.AudioResampler(RN_RATE, rate, quality=rtc.AudioResamplerQuality.QUICK)
        self._pending = np.zeros(0, dtype=np.float32)  # 48 kHz samples waiting for a full frame
        self._frame = (ctypes.c_float * RN_FRAME)()
        self._cpu = 0.0  # seconds spent cleaning
        self._audio = 0.0  # seconds of audio cleaned
        self._win_cpu = 0.0  # the same two for the current window
        self._win_audio = 0.0
        self._slow = 0  # slow windows in a row
        self.peak = 0.0  # highest window load seen

    @property
    def active(self) -> bool:
        return self._state is not None

    def push(self, pcm: bytes) -> bytes:
        if self._state is None or not pcm:
            return pcm
        started = time.thread_time()
        try:
            out = self._clean(pcm)
        except Exception as exc:  # never lose the caller's audio over this
            log.warning("noise_suppression_failed", error=type(exc).__name__)
            self.close()
            return pcm
        cpu, audio = time.thread_time() - started, len(pcm) / 2 / self.rate
        self._cpu += cpu
        self._audio += audio
        self._win_cpu += cpu
        self._win_audio += audio
        if self._win_audio >= WINDOW:
            load = self._win_cpu / self._win_audio
            self.peak = max(self.peak, load)
            self._slow = self._slow + 1 if load > MAX_LOAD else 0
            self._win_cpu = self._win_audio = 0.0
            if self._slow >= OVER_WINDOWS:
                log.warning("noise_suppression_too_slow", load=round(load, 3))
                self.close()  # from the next chunk on, the audio passes through unchanged
        return out

    @property
    def load(self) -> float:
        """CPU time spent per second of audio (0.01 = 1% of one core)."""
        return self._cpu / self._audio if self._audio else 0.0

    def _clean(self, pcm: bytes) -> bytes:
        frame = rtc.AudioFrame(
            data=pcm, sample_rate=self.rate, num_channels=1, samples_per_channel=len(pcm) // 2
        )
        up = [np.frombuffer(f.data, dtype=np.int16) for f in self._up.push(frame)]
        if up:
            self._pending = np.concatenate([self._pending, *up]).astype(np.float32)
        whole = len(self._pending) // RN_FRAME * RN_FRAME
        if not whole:
            return b""
        out = np.empty(whole, dtype=np.float32)
        buf = np.frombuffer(self._frame, dtype=np.float32)  # shares memory with self._frame
        for i in range(0, whole, RN_FRAME):
            raw = self._pending[i : i + RN_FRAME]
            buf[:] = raw
            self._lib.rnnoise_process_frame(self._state, self._frame, self._frame)
            out[i : i + RN_FRAME] = buf * (1.0 - self.keep) + raw * self.keep
        self._pending = self._pending[whole:]
        cleaned = np.clip(out, -32768, 32767).astype(np.int16).tobytes()
        down = rtc.AudioFrame(
            data=cleaned, sample_rate=RN_RATE, num_channels=1, samples_per_channel=whole
        )
        return b"".join(bytes(f.data) for f in self._down.push(down))

    def close(self) -> None:
        if self._state is not None and self._lib is not None:
            self._lib.rnnoise_destroy(self._state)
        self._state = None
