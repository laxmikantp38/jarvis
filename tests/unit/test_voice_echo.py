"""Echo cancellation and interruption on generated speech: no devices, nothing written."""

from __future__ import annotations

import math
import time
from typing import Any

import numpy as np
import pytest

from aos.voice_app.barge import Interrupter
from aos.voice_app.echo import Cleaned, EchoStage
from aos.voice_app.echo_test import report

pytest.importorskip("pywebrtc_audio")

RATE = 16_000
LEVEL = 700.0


def talker(seconds: float, pitch: float, syllables: float, seed: int) -> np.ndarray:
    """Speech-like: a moving pitch with formants, in syllables."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(RATE * seconds)) / RATE
    f0 = pitch * (1 + 0.15 * np.sin(2 * math.pi * 0.9 * t + seed) + 0.02 * rng.normal(size=len(t)))
    angle = 2 * math.pi * np.cumsum(f0) / RATE
    centre = 700 + 500 * np.sin(2 * math.pi * 1.7 * t + seed)
    wave = np.zeros(len(t))
    for k in range(1, 22):
        gain = np.exp(-(((k * f0 - centre) / 500.0) ** 2)) + 0.3 / k
        wave += gain * np.sin(k * angle)
    envelope = np.clip(np.sin(2 * math.pi * syllables * t + seed) + 0.7, 0.02, 1)
    wave *= envelope
    return wave * (9000 / np.abs(wave).max())


FAR = talker(10.0, 210, 3.1, 1)
HIM = talker(2.0, 115, 2.7, 5)


def run(
    delay_ms: int, *, him_at: float | None = None, cough_at: tuple[float, ...] = ()
) -> dict[str, Any]:
    rng = np.random.default_rng(3)
    stage = EchoStage()
    stage.start(delay_ms / 1000)
    lag = delay_ms * 16
    mic = rng.normal(0, 30, len(FAR))
    mic[lag:] += FAR[:-lag] * 0.3
    mic[lag + 400 :] += FAR[: -lag - 400] * 0.1  # a second reflection
    if him_at is not None:
        at = int(him_at * RATE)
        mic[at : at + len(HIM)] += HIM * 0.6
    for moment in cough_at:
        at, size = int(moment * RATE), int(0.25 * RATE)
        mic[at : at + size] += rng.normal(0, 9000, size) * np.exp(-np.arange(size) / 1500)
    mic = np.clip(mic, -32768, 32767).astype(np.int16)
    played = np.interp(np.arange(len(FAR) * 3 // 2) / 1.5, np.arange(len(FAR)), FAR)
    far = played.astype(np.int16)
    interrupter, hits, cleaned = Interrupter(LEVEL), [], []
    began = time.perf_counter()
    for i in range(0, len(mic) - 1023, 1024):
        stage.played(far[i * 3 // 2 : (i + 1024) * 3 // 2].tobytes())
        chunk = stage.capture(mic[i : i + 1024].tobytes())
        assert isinstance(chunk, Cleaned)
        cleaned.append(np.frombuffer(chunk, np.int16))
        if interrupter.feed(chunk.frames):
            hits.append((i + 1024) / RATE)
    took = time.perf_counter() - began
    out = np.concatenate(cleaned).astype(float)
    skip = 2 * RATE
    before = np.mean(mic[skip : len(out)].astype(float) ** 2)
    reduced = 10 * math.log10(before / max(np.mean(out[skip:] ** 2), 1.0))
    return {"reduced_db": reduced, "hits": hits, "ms_per_s": took / (len(out) / RATE) * 1000}


@pytest.mark.parametrize("delay_ms", [60, 120, 200])
def test_echo_is_removed_and_only_he_interrupts(delay_ms: int) -> None:
    alone = run(delay_ms)
    coughs = run(delay_ms, cough_at=(3.0, 5.0, 7.0))
    spoke = [run(delay_ms, him_at=at) for at in (3.0, 5.0, 7.0)]
    waits = [
        next((h - at for h in s["hits"] if h >= at), None)
        for at, s in zip((3, 5, 7), spoke, strict=True)
    ]
    print(
        f"\n  delay {delay_ms} ms: echo reduced {alone['reduced_db']:.1f} dB, false "
        f"interruptions {len(alone['hits'])} alone, {len(coughs['hits'])} with coughs, heard after "
        f"{waits} s, {alone['ms_per_s']:.0f} ms processing per second"
    )
    assert alone["reduced_db"] > 20
    assert alone["hits"] == []
    assert coughs["hits"] == []
    for at, result in zip((3.0, 5.0, 7.0), spoke, strict=True):
        assert result["hits"], f"not heard at {at}"
        assert at <= result["hits"][0] <= at + 1.0  # none before he spoke


def test_untouched_when_no_talk_is_on() -> None:
    stage = EchoStage()
    assert stage.capture(b"\x01\x00" * 1024) == b"\x01\x00" * 1024
    stage.start(0.1)
    assert isinstance(stage.capture(b"\x01\x00" * 1024), Cleaned)
    stage.stop()
    assert not isinstance(stage.capture(b"\x01\x00" * 1024), Cleaned)


def test_a_missing_or_failing_canceller_leaves_the_mic_alone() -> None:
    def missing(_delay: int) -> Any:
        raise ImportError("No module named pywebrtc_audio")

    stage = EchoStage(missing)
    assert not stage.available
    assert "No echo cancellation" in stage.problem
    stage.start(0.1)
    assert stage.capture(b"\x01\x00" * 160) == b"\x01\x00" * 160

    class Broken:
        def process(self, _near: Any, _far: Any) -> Any:
            raise RuntimeError("boom")

    told: list[str] = []
    stage = EchoStage(lambda _delay: Broken())
    stage.on_fail = told.append
    stage.start(0.1)
    assert stage.capture(b"\x01\x00" * 160) == b"\x01\x00" * 160
    assert not stage.available and told


def test_the_echo_report_finds_the_delay_and_the_reduction() -> None:
    sent = np.interp(np.arange(72_000) / 1.5, np.arange(48_000), FAR[:48_000]).astype(np.int16)
    start, lag = RATE, int(0.15 * RATE)
    near = np.zeros(start + 48_000 + RATE, np.int16)
    near[start + lag : start + lag + 48_000] = (FAR[:48_000] * 0.3).astype(np.int16)
    found = report(near.tobytes(), (near // 100).tobytes(), sent.tobytes(), start)
    assert found["delay_ms"] == pytest.approx(150, abs=3)
    assert found["echo_db"] - found["left_db"] > 30
