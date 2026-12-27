"""The voice does not break up when its speech arrives in uneven pieces."""

from __future__ import annotations

import pytest

from aos.voice_app import audio
from aos.voice_app.audio import OUTPUT_BLOCK, OUTPUT_LATENCY_S, OUTPUT_RATE, Speaker

BLOCK_S = OUTPUT_BLOCK / OUTPUT_RATE


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    clock = [100.0]
    monkeypatch.setattr(audio.time, "monotonic", lambda: clock[0])
    return clock


def pcm(seconds: float) -> bytes:
    return b"\x00\x10" * int(OUTPUT_RATE * seconds)


def heard(arrivals: dict[int, float], blocks: int, now: list[float]) -> tuple[Speaker, str]:
    """What each block played ('#' sound, '.' silence) when speech arrives before some blocks."""
    speaker, played = Speaker(), ""
    for index in range(blocks):
        if index in arrivals:
            speaker.play(pcm(arrivals[index]))
        out = bytearray(OUTPUT_BLOCK * 2)
        speaker._fill(memoryview(out), OUTPUT_BLOCK, None, None)
        played += "#" if any(out) else "."
        now[0] += BLOCK_S
    return speaker, played


def test_uneven_pieces_are_heard_as_one_unbroken_sentence(now: list[float]) -> None:
    # 130 ms of speech at a time, each up to 80 ms late: it used to have a hole after every piece
    speaker, played = heard({0: 0.13, 4: 0.13, 6: 0.13, 11: 0.13, 12: 0.13, 16: 0.13}, 40, now)
    assert "." not in played.strip("."), played
    assert speaker.gaps == 0


def test_a_short_answer_is_not_held_back_for_long(now: list[float]) -> None:
    _, played = heard({0: 0.1}, 20, now)
    assert "#" in played
    assert played.index("#") * BLOCK_S <= 0.35


def test_a_real_gap_is_one_wait_and_is_counted(now: list[float]) -> None:
    speaker, played = heard({0: 0.3, 10: 0.1, 12: 0.1, 14: 0.1}, 40, now)
    assert len(played.strip(".").replace("#", " ").split()) == 1, played
    assert speaker.gaps == 1


def test_stopping_the_voice_is_still_immediate(now: list[float]) -> None:
    speaker, _ = heard({0: 1.0}, 3, now)
    speaker.clear()
    out = bytearray(OUTPUT_BLOCK * 2)
    speaker._fill(memoryview(out), OUTPUT_BLOCK, None, None)
    assert not any(out)
    assert not speaker.playing


@pytest.mark.parametrize(("own", "used"), [(0.012, OUTPUT_LATENCY_S), (0.35, 0.35)])
def test_the_device_keeps_enough_ready(own: float, used: float) -> None:
    class Device:
        def query_devices(self, kind: str) -> dict[str, float]:
            assert kind == "output"
            return {"default_high_output_latency": own}

    assert audio._output_latency(Device()) == used
