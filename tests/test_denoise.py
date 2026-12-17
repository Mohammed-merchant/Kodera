"""Noise suppression on the caller's audio: cleans when RNNoise is there, never breaks a call."""

import time

import numpy as np
import pytest

from app.pipeline import denoise
from app.pipeline.denoise import Denoiser
from app.pipeline.exotel_io import ExotelAudioInput

RATE = 8_000
CHUNK = 160  # 20 ms, as Exotel sends it


def feed(d: Denoiser, audio: np.ndarray) -> np.ndarray:
    out = b"".join(d.push(audio[i : i + CHUNK].tobytes()) for i in range(0, len(audio), CHUNK))
    return np.frombuffer(out, dtype=np.int16).astype(np.float64)


def test_background_noise_is_made_quieter(monkeypatch: pytest.MonkeyPatch) -> None:
    d = Denoiser(RATE)
    if not d.active:
        pytest.skip("RNNoise is not installed here")
    monkeypatch.setattr(denoise, "MAX_LOAD", 10.0)  # a slow test machine must not switch it off
    noise = np.random.default_rng(0).normal(0, 1500, RATE * 3).astype(np.int16)
    out = feed(d, noise)
    assert abs(len(out) - len(noise)) < RATE * 0.05  # same length, give or take ~20 ms
    assert out[RATE:].std() < noise.std() / 3  # at least ~10 dB quieter


def test_missing_library_passes_audio_through(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(denoise, "_library", lambda: None)
    d = Denoiser(RATE)
    pcm = np.arange(CHUNK, dtype=np.int16).tobytes()
    assert not d.active and d.push(pcm) == pcm


def test_too_slow_switches_itself_off(monkeypatch: pytest.MonkeyPatch) -> None:
    d = Denoiser(RATE)
    if not d.active:
        pytest.skip("RNNoise is not installed here")
    monkeypatch.setattr(denoise, "MAX_LOAD", 0.0)  # any cost is "too slow"
    silence = np.zeros(RATE * 3, dtype=np.int16)
    feed(d, silence)
    assert d.active  # judged only on whole windows
    feed(d, np.zeros(RATE * 6, dtype=np.int16))  # two slow windows in a row
    assert not d.active
    pcm = silence[:CHUNK].tobytes()
    assert d.push(pcm) == pcm  # unchanged from now on


def test_waiting_is_not_counted_as_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    """On a busy call the thread waits for others (GIL, requests): that is not filter cost."""
    d = Denoiser(RATE)
    if not d.active:
        pytest.skip("RNNoise is not installed here")
    monkeypatch.setattr(d, "_clean", lambda pcm: (time.sleep(0.01), pcm)[1])  # waits, no CPU
    feed(d, np.zeros(RATE * 3, dtype=np.int16))  # 3 s of audio, ~1.5 s of waiting
    assert d.active


def test_a_slow_start_is_forgiven() -> None:
    """The first seconds of a call are slow for every thread: one slow window is not enough."""
    d = Denoiser(RATE)
    if not d.active:
        pytest.skip("RNNoise is not installed here")
    clean, calls = d._clean, 0

    def slow_at_first(pcm: bytes) -> bytes:
        nonlocal calls
        calls += 1
        if calls <= int(denoise.WINDOW * RATE / CHUNK):  # the whole first window
            end = time.thread_time() + 0.012  # 12 ms of CPU per 20 ms chunk: load 0.6
            while time.thread_time() < end:
                pass
        return clean(pcm)

    d._clean = slow_at_first  # type: ignore[method-assign]
    feed(d, np.zeros(RATE * 12, dtype=np.int16))
    assert d.active and d.peak > denoise.MAX_LOAD


def test_a_failure_passes_audio_through(monkeypatch: pytest.MonkeyPatch) -> None:
    d = Denoiser(RATE)
    if not d.active:
        pytest.skip("RNNoise is not installed here")

    def broken(pcm: bytes) -> bytes:
        raise RuntimeError("boom")

    monkeypatch.setattr(d, "_clean", broken)
    pcm = np.ones(CHUNK, dtype=np.int16).tobytes()
    assert d.push(pcm) == pcm and not d.active


async def test_the_phone_input_uses_the_denoiser() -> None:
    class Halve:
        load = 0.01
        peak = 0.02

        def push(self, pcm: bytes) -> bytes:
            return pcm[: len(pcm) // 2]

        def close(self) -> None:
            self.closed = True

    h = Halve()
    phone = ExotelAudioInput(h)  # type: ignore[arg-type]
    phone.push(bytes(320))
    frame = await phone.__anext__()
    assert frame.samples_per_channel == 80
    phone.close()
    assert h.closed
