"""The voice gate turns down voices far quieter than the caller, and never the caller."""

import numpy as np

from app.pipeline import voice_gate
from app.pipeline.voice_gate import VoiceGate

RATE = 8_000
CHUNK = 160  # 20 ms, as Exotel sends it


def voice(seconds: float, dbfs: float, hz: float = 220.0) -> np.ndarray:
    """A steady tone whose RMS level is `dbfs` (stands in for speech at that loudness)."""
    t = np.arange(int(RATE * seconds)) / RATE
    amp = 32768 * 10 ** (dbfs / 20) * np.sqrt(2)
    return (np.sin(2 * np.pi * hz * t) * amp).astype(np.int16)


def run(gate: VoiceGate, audio: np.ndarray) -> np.ndarray:
    out = b"".join(gate.push(audio[i : i + CHUNK].tobytes()) for i in range(0, len(audio), CHUNK))
    return np.frombuffer(out, dtype=np.int16).astype(np.float64)


def level(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(x * x)) / 32768 + 1e-9))


def test_nothing_changes_before_the_caller_speaks() -> None:
    background = voice(2, -45)
    assert np.array_equal(run(VoiceGate(RATE), background), background)


def test_the_background_is_turned_down() -> None:
    gate = VoiceGate(RATE)
    run(gate, voice(2, -15))  # the caller
    out = run(gate, voice(2, -38))  # someone talking in the room, 23 dB quieter
    after_hold = out[int(voice_gate.HOLD * RATE) + CHUNK :]
    assert level(after_hold) < -38 + voice_gate.CLOSED_DB + 3
    assert gate.turned_down > 0.3


def test_the_caller_speaking_more_softly_is_kept() -> None:
    gate = VoiceGate(RATE)
    run(gate, voice(2, -15))
    soft = voice(2, -25)  # 10 dB softer: within the margin
    assert np.allclose(run(gate, soft), soft, atol=2)


def test_the_end_of_a_word_is_kept() -> None:
    gate = VoiceGate(RATE)
    run(gate, voice(2, -15))
    tail = voice(0.2, -40)  # quiet, but right after the caller's words (within HOLD)
    assert np.allclose(run(gate, tail), tail, atol=2)


def test_a_loud_bang_does_not_silence_the_caller() -> None:
    gate = VoiceGate(RATE)
    run(gate, voice(2, -20))
    run(gate, voice(0.1, -2, hz=900))  # a door, a cough into the phone
    caller = voice(2, -20)
    assert np.allclose(run(gate, caller), caller, atol=2)


def test_the_background_does_not_lower_the_caller_level() -> None:
    gate = VoiceGate(RATE)
    run(gate, voice(2, -15))
    before = gate.level
    run(gate, voice(10, -38))  # a long stretch of only the background
    assert gate.level == before


def test_same_length_out_as_in() -> None:
    gate = VoiceGate(RATE)
    for n in (2, 80, 160, 333):
        pcm = voice(n / RATE, -20).tobytes()
        assert len(gate.push(pcm)) == len(pcm)
