"""A double clap calls the assistant: local maths only, and never a single clap, noise or speech."""
# ruff: noqa: S311 - seeded noise for synthetic audio, not security

from __future__ import annotations

import asyncio
import math
import random
from array import array

import pytest

from aos.adapters.system.settings import VoiceAppSettings
from aos.voice_app.clap import SAMPLE_RATE, ClapDetector
from aos.voice_app.look import State
from aos.voice_app.persona import greeting_turn
from aos.voice_app.wake import BLOCK_SAMPLES
from tests.unit.test_voice_engine import NAME, feed, make, running, until

STEP = BLOCK_SAMPLES * 2


def quiet(seconds: float, level: int = 60, seed: int = 1) -> bytes:
    rng = random.Random(seed)
    count = int(SAMPLE_RATE * seconds)
    return array("h", (rng.randint(-level, level) for _ in range(count))).tobytes()


def clap(peak: int = 22_000, seed: int = 2) -> bytes:
    """About 80 ms: a few milliseconds of hard noise decaying fast, the way a clap rings off."""
    rng = random.Random(seed)
    count = int(SAMPLE_RATE * 0.08)
    wave = (
        int(peak * math.exp(-i / (SAMPLE_RATE * 0.004)) * rng.uniform(-1, 1)) for i in range(count)
    )
    return array("h", wave).tobytes()


def syllables(count: int = 8, amplitude: int = 12_000) -> bytes:
    """Speech-like energy: voiced bursts of 150-250 ms with harmonics, short gaps between."""
    rng = random.Random(3)
    out = bytearray()
    for _ in range(count):
        length = int(SAMPLE_RATE * rng.uniform(0.15, 0.25))
        pitch = rng.uniform(110, 220)
        burst = (
            int(
                amplitude
                * math.sin(math.pi * i / length)
                * (
                    0.6 * math.sin(2 * math.pi * pitch * i / SAMPLE_RATE)
                    + 0.3 * math.sin(4 * math.pi * pitch * i / SAMPLE_RATE)
                    + 0.1 * math.sin(6 * math.pi * pitch * i / SAMPLE_RATE)
                )
            )
            for i in range(length)
        )
        out += array("h", burst).tobytes() + quiet(rng.uniform(0.1, 0.2))
    return bytes(out)


def double_clap(gap: float = 0.4) -> bytes:
    first = clap()
    return (
        quiet(0.5) + first + quiet(gap - len(first) / 2 / SAMPLE_RATE) + clap(seed=5) + quiet(0.6)
    )


def wakes(audio: bytes, detector: ClapDetector | None = None) -> int:
    detector = detector or ClapDetector()
    return sum(detector.feed(audio[i : i + STEP]) for i in range(0, len(audio), STEP))


# --- the detector -------------------------------------------------------------------------------


@pytest.mark.parametrize("gap", [0.25, 0.4, 0.7])
def test_a_double_clap_wakes(gap: float) -> None:
    assert wakes(double_clap(gap)) == 1


def test_a_single_clap_does_not() -> None:
    assert wakes(quiet(0.5) + clap() + quiet(2.0)) == 0


def test_claps_too_far_apart_or_too_close_do_not() -> None:
    assert wakes(quiet(0.5) + clap() + quiet(1.5) + clap(seed=5) + quiet(1.0)) == 0
    assert wakes(quiet(0.5) + clap() + clap(seed=5) + quiet(1.0)) == 0


def test_steady_noise_does_not() -> None:
    assert wakes(quiet(0.5) + quiet(4.0, level=15_000, seed=7) + quiet(0.5)) == 0


def test_speech_like_energy_does_not() -> None:
    assert wakes(quiet(0.5) + syllables() + quiet(0.5)) == 0


def test_a_clap_below_the_threshold_does_not() -> None:
    assert wakes(double_clap(), ClapDetector(threshold=30_000)) == 0


def test_a_loud_room_raises_the_bar() -> None:
    room = quiet(3.0, level=2_500, seed=9)
    soft = room + clap(peak=9_000) + quiet(0.3, level=2_500) + clap(peak=9_000, seed=5) + room
    assert wakes(soft) == 0  # 9000 is under 6x a floor of about 2500
    assert (
        wakes(quiet(0.5) + clap(peak=9_000) + quiet(0.32) + clap(peak=9_000, seed=5) + quiet(0.5))
        == 1
    )


def test_the_settings() -> None:
    settings = VoiceAppSettings()
    assert settings.clap_wake is True and settings.clap_window_s == (0.2, 0.8)
    assert 500 <= settings.clap_threshold <= 32767
    with pytest.raises(ValueError, match="clap_window_s"):
        VoiceAppSettings(clap_window_s=(0.8, 0.2))


# --- in the engine ------------------------------------------------------------------------------


def test_a_double_clap_opens_a_conversation_with_the_ceo() -> None:
    engine, connector, _api, view, _speaker = make(heard="")

    async def script() -> None:
        feed(engine, double_clap())
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))

    asyncio.run(running(engine, script))
    assert connector.setups[0].voice == "Charon"
    assert connector.sessions[0].texts[0] == greeting_turn()
    assert (State.WAKE, NAME) in view.states
    assert any("👏 Double clap → " + NAME in line for line in engine.parts.activity.lines())


def test_claps_while_the_voice_plays_are_ignored() -> None:
    engine, connector, _api, _view, speaker = make(heard="")
    type(speaker).playing = property(lambda _self: True)  # type: ignore[method-assign,assignment]
    try:

        async def script() -> None:
            feed(engine, double_clap())
            await asyncio.sleep(0.3)

        asyncio.run(running(engine, script))
    finally:
        type(speaker).playing = property(lambda _self: False)  # type: ignore[method-assign,assignment]
    assert not connector.sessions


def test_claps_while_muted_are_ignored() -> None:
    engine, connector, _api, _view, _speaker = make(heard="")

    async def script() -> None:
        engine.mute(True)
        feed(engine, double_clap())
        await asyncio.sleep(0.3)

    asyncio.run(running(engine, script))
    assert not connector.sessions


def test_the_clap_wake_can_be_switched_off() -> None:
    engine, connector, _api, _view, _speaker = make(heard="", clap_wake=False)

    async def script() -> None:
        feed(engine, double_clap())
        await asyncio.sleep(0.3)

    asyncio.run(running(engine, script))
    assert not connector.sessions
